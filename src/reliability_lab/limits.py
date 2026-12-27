"""Limits for a page that strangers can open, so nobody can use up the credit."""

import threading
from collections import Counter
from datetime import datetime, timezone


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
