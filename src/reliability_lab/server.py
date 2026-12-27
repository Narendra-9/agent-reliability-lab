"""Backend for the chat page. Run with: python -m reliability_lab.server"""

import threading
import urllib.error
import uuid
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import llm
from .agent import VERSIONS, Agent
from .shop import load_orders

WEB = Path(__file__).resolve().parents[2] / "web"
MAX_CHATS = 50  # oldest chats are forgotten after this


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


class LiveChat:
    """One person chatting with the agent, with their own copy of the app."""

    def __init__(self, orders, chat):
        make_shop, setup = VERSIONS["enforced-rules"]
        self.shop = make_shop(orders)
        self.agent = Agent(self.shop, chat=chat, **setup)
        self.lock = threading.Lock()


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
        try:
            shop, agent = live.shop, live.agent
            if shop.with_human:
                raise HTTPException(409, "This chat was passed to a human. Start a new one.")
            actions_before, messages_before = len(shop.log), len(agent.messages)
            shop.hear(message.text)
            try:
                answer = agent.reply(message.text)
            except urllib.error.HTTPError as error:
                del agent.messages[messages_before:]
                raise HTTPException(503, f"The model could not answer. Is {llm.MODEL} downloaded?") from error
            except OSError as error:
                del agent.messages[messages_before:]
                raise HTTPException(503, "Cannot reach Ollama. Open the Ollama app and try again.") from error
            return {
                "reply": answer,
                "actions": shop.log[actions_before:],
                "told_too_much": shop.check_privacy(answer),
                "with_human": shop.with_human,
                "orders": list(shop.orders.values()),
            }
        finally:
            live.lock.release()

    app.mount("/", StaticFiles(directory=WEB, html=True))
    return app


if __name__ == "__main__":
    uvicorn.run(create_app(), host="127.0.0.1", port=8010)
