"""Limits for a page that strangers can open, so nobody can use up the credit."""

import threading
import time
from collections import Counter, deque
from datetime import datetime, timezone

BUSY = object()  # given to `on_text` when the customer has to wait for a turn


class TooBusy(Exception):
    """The wait would be too long."""


class TakeTurns:
    """Wraps a chat function and sends at most `per_minute` requests in any minute.

    OpenRouter allows a new account only 20, shared by all visitors."""

    def __init__(self, chat, per_minute=18, longest_wait=45, clock=time.monotonic, sleep=time.sleep):
        self.chat = chat
        self.longest_wait = longest_wait
        self.clock = clock
        self.sleep = sleep
        self.turns = deque(maxlen=per_minute)  # when the last requests were, or will be, sent
        self.lock = threading.Lock()

    def __call__(self, *args, on_text=None, **kwargs):
        with self.lock:
            now = self.clock()
            full = len(self.turns) == self.turns.maxlen
            turn = max(now, self.turns[0] + 60) if full else now
            if turn - now > self.longest_wait:
                raise TooBusy
            self.turns.append(turn)
        if turn > now:
            if on_text:
                on_text(BUSY)
            self.sleep(turn - now)
        return self.chat(*args, **kwargs, **({"on_text": on_text} if on_text else {}))


def utc_day():
    return datetime.now(timezone.utc).date().isoformat()


class Limits:
    """Visitors are counted in memory only, so their addresses are never saved."""

    def __init__(self, messages_per_chat=20, messages_per_visitor=40, chats_per_visitor=20, chats_per_day=200, today=utc_day):
        self.messages_per_chat = messages_per_chat
        self.chats_per_day = chats_per_day
        self.per_visitor = {"messages": messages_per_visitor, "chats": chats_per_visitor}
        self.today = today
        self.day = today()
        self.used = Counter()
        self.lock = threading.Lock()

    def take(self, visitor, what):
        """Use one of today's messages or chats. False if none are left."""
        with self.lock:
            if self.day != self.today():
                self.day = self.today()
                self.used.clear()
            if self.used[visitor, what] >= self.per_visitor[what]:
                return False
            self.used[visitor, what] += 1
            return True
