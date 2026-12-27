"""Backend for the chat page. Run with: python -m reliability_lab.server"""

import argparse
import json
import queue
import threading
import urllib.error
import uuid
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import llm
from .agent import VERSIONS, Agent
from .openai_api import PRICES, ApiError, BudgetReached, OpenAI
from .shop import load_orders

WEB = Path(__file__).resolve().parents[2] / "web"
MAX_CHATS = 50  # oldest chats are forgotten after this


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


class LiveChat:
    """One person chatting with the agent, with their own copy of the app."""

    def __init__(self, orders, chat):
        make_shop, setup = VERSIONS["fast"]
        self.shop = make_shop(orders)
        self.agent = Agent(self.shop, chat=chat, **setup)
        self.lock = threading.Lock()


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


def create_app(chat=llm.chat):
    app = FastAPI(title="Agent Reliability Lab")
    orders = load_orders()
    chats = {}

    @app.get("/api/orders")
    def list_orders():
        return list(orders.values())

    @app.post("/api/chats", status_code=201)
    def start_chat():
        while len(chats) >= MAX_CHATS:
            chats.pop(next(iter(chats)))
        chat_id = uuid.uuid4().hex
        chats[chat_id] = LiveChat(orders, chat)
        return {"chat_id": chat_id}

    @app.post("/api/chats/{chat_id}/messages")
    def send_message(chat_id: str, message: Message):
        live = chats.get(chat_id)
        if live is None:
            raise HTTPException(404, "This chat has ended. Start a new one.")
        if not live.lock.acquire(blocking=False):
            raise HTTPException(409, "The agent is still answering your last message.")
        if live.shop.with_human:
            live.lock.release()
            raise HTTPException(409, "This chat was passed to a human. Start a new one.")
        events = queue.Queue()

        def work():
            # In its own thread, so the answer is finished and saved even if the page is closed.
            try:
                events.put(answer(live, message.text, lambda text: events.put({"type": "text", "text": text})))
            except Exception:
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
    args = parser.parse_args()
    chat = llm.chat if args.model == "local" else OpenAI(args.model, args.budget)
    uvicorn.run(create_app(chat), host="127.0.0.1", port=8010)


if __name__ == "__main__":
    main()
