"""Backend for the chat page. Run with: python -m reliability_lab.server"""

import argparse
import json
import queue
import threading
import time
import urllib.error
import uuid
from pathlib import Path
from typing import Literal

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import llm
from .agent import VERSIONS, Agent
from .database import REASONS, Database
from .openai_api import PRICES, ApiError, BudgetReached, OpenAI
from .shop import load_orders

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "web"
VERSION = "reasons"  # the agent that new chats get
MAX_CHATS = 50  # most chats kept in memory; older ones are read from the database again


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


class LiveChat:
    """One person chatting with the agent, with their own copy of the app."""

    def __init__(self, orders, chat, version=VERSION):
        make_shop, setup = VERSIONS[version]
        self.shop = make_shop(orders)
        self.agent = Agent(self.shop, chat=chat, **setup)
        self.lock = threading.Lock()

    def replay(self, saved):
        """Repeat what happened in a saved chat. False if today's code would do something else."""
        for turn in saved["turns"]:
            self.shop.hear(turn["customer"])
            self.shop.ready_look_ups()
            for entry in turn["actions"]:
                if self.shop.run(entry["action"], entry["arguments"]) != entry["result"]:
                    return False
            if turn["error"]:
                self.shop.forget_look_ups()
        self.agent.messages = saved["messages"]
        return True


class Feedback(BaseModel):
    thumb: Literal["up", "down"] | None  # None takes the thumb back
    reason: Literal[REASONS] | None = None


def answer(live, text, on_text):
    """Let the agent answer. Returns the last event the page gets: "done" or "error"."""
    shop, agent = live.shop, live.agent
    actions_before, messages_before = len(shop.log), len(agent.messages)
    shop.hear(text)
    problem = None
    try:
        reply = agent.reply(text, on_text)
    except (ApiError, BudgetReached) as error:
        problem = str(error)
    except urllib.error.HTTPError:
        problem = f"The model could not answer. Is {llm.MODEL} downloaded?"
    except OSError:
        problem = "Cannot reach Ollama. Open the Ollama app and try again."
    if problem:
        del agent.messages[messages_before:]
        shop.forget_look_ups()
        return {"type": "error", "detail": problem}
    return {"type": "done", "reply": reply, "actions": shop.log[actions_before:],
            "told_too_much": shop.check_privacy(reply), "with_human": shop.with_human,
            "orders": list(shop.orders.values())}


def create_app(chat=llm.chat, model="local", database=":memory:"):
    app = FastAPI(title="Agent Reliability Lab")
    orders = load_orders()
    saved = Database(database)
    chats = {}
    chats_lock = threading.Lock()

    def remember(chat_id, live):
        idle = [key for key, other in chats.items() if not other.lock.locked()]
        for key in idle[:max(0, len(chats) + 1 - MAX_CHATS)]:
            del chats[key]
        chats[chat_id] = live

    def find(chat_id):
        """The chat, from memory or rebuilt from the database."""
        with chats_lock:
            if chat_id not in chats:
                record = saved.get_chat(chat_id)
                live = LiveChat(orders, chat, record["version"]) if record and record["version"] in VERSIONS else None
                if live is None or not live.replay(record):
                    raise HTTPException(404, "This chat has ended. Start a new one.")
                remember(chat_id, live)
            return chats[chat_id]

    def answer_and_save(chat_id, live, text, on_text):
        started, actions_before = time.monotonic(), len(live.shop.log)
        event = answer(live, text, on_text)
        event["turn"] = saved.add_turn(chat_id, {
            "customer": text, "reply": event.get("reply", ""), "actions": live.shop.log[actions_before:],
            "told_too_much": event.get("told_too_much", []), "error": event.get("detail"),
            "seconds": round(time.monotonic() - started, 2)}, live.agent.messages)
        return event

    @app.get("/api/orders")
    def list_orders():
        return list(orders.values())

    @app.post("/api/chats", status_code=201)
    def start_chat():
        chat_id, live = uuid.uuid4().hex, LiveChat(orders, chat)
        saved.add_chat(chat_id, VERSION, model, live.agent.messages)
        with chats_lock:
            remember(chat_id, live)
        return {"chat_id": chat_id}

    @app.get("/api/chats/{chat_id}")
    def open_chat(chat_id: str):
        live = find(chat_id)
        shown = ("number", "customer", "reply", "actions", "told_too_much", "thumb", "reason")
        return {"turns": [{key: turn[key] for key in shown}
                          for turn in saved.get_chat(chat_id)["turns"] if not turn["error"]],
                "with_human": live.shop.with_human, "orders": list(live.shop.orders.values())}

    @app.put("/api/chats/{chat_id}/turns/{number}/feedback", status_code=204)
    def give_feedback(chat_id: str, number: int, feedback: Feedback):
        if feedback.reason and feedback.thumb != "down":
            raise HTTPException(422, "Only a thumbs down has a reason.")
        if not saved.rate(chat_id, number, feedback.thumb, feedback.reason):
            raise HTTPException(404, "There is no such answer.")

    @app.post("/api/chats/{chat_id}/messages")
    def send_message(chat_id: str, message: Message):
        live = find(chat_id)
        if not live.lock.acquire(blocking=False):
            raise HTTPException(409, "The agent is still answering your last message.")
        if live.shop.with_human:
            live.lock.release()
            raise HTTPException(409, "This chat was passed to a human. Start a new one.")
        events = queue.Queue()

        def work():
            # In its own thread, so the answer is finished and saved even if the page is closed.
            try:
                events.put(answer_and_save(chat_id, live, message.text,
                                           lambda text: events.put({"type": "text", "text": text})))
            except Exception:
                chats.pop(chat_id, None)  # not saved, so go back to the last saved answer
                events.put({"type": "error", "detail": "Something went wrong. Start a new chat."})
                raise
            finally:
                live.lock.release()
                events.put(None)

        threading.Thread(target=work, daemon=True).start()
        lines = (json.dumps(event, ensure_ascii=False) + "\n" for event in iter(events.get, None))
        return StreamingResponse(lines, media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})

    app.mount("/", StaticFiles(directory=WEB, html=True))
    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=["local", *PRICES], default="local")
    parser.add_argument("--budget", type=float, default=0.05, help="most dollars to spend on an OpenAI model")
    parser.add_argument("--database", default=ROOT / "chats.db", help="file that keeps the chats")
    args = parser.parse_args()
    chat = llm.chat if args.model == "local" else OpenAI(args.model, args.budget)
    uvicorn.run(create_app(chat, llm.MODEL if args.model == "local" else args.model, args.database), host="127.0.0.1", port=8010)


if __name__ == "__main__":
    main()
