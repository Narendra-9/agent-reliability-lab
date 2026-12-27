"""Saves chats and thumbs up or down in SQLite, so a restart loses nothing."""

import json
import sqlite3
import threading

REASONS = ("wrong", "untrue", "unhelpful", "slow")

TABLES = f"""
CREATE TABLE IF NOT EXISTS chats (
    id TEXT PRIMARY KEY,
    version TEXT NOT NULL,
    model TEXT NOT NULL,
    started TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    messages TEXT NOT NULL            -- what the model has seen, as JSON
);
CREATE TABLE IF NOT EXISTS turns (
    chat_id TEXT NOT NULL REFERENCES chats(id),
    number INTEGER NOT NULL,          -- 1 for the first message of the chat
    customer TEXT NOT NULL,
    reply TEXT NOT NULL,
    actions TEXT NOT NULL,            -- what the agent did, as JSON
    told_too_much TEXT NOT NULL,
    error TEXT,                       -- set when the agent could not answer
    seconds REAL NOT NULL,
    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (chat_id, number)
);
CREATE TABLE IF NOT EXISTS feedback (
    chat_id TEXT NOT NULL,
    number INTEGER NOT NULL,
    thumb TEXT NOT NULL CHECK (thumb IN ('up', 'down')),
    reason TEXT CHECK (reason IN {REASONS}),
    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (chat_id, number),
    FOREIGN KEY (chat_id, number) REFERENCES turns(chat_id, number)
);
CREATE TABLE IF NOT EXISTS spending (
    day TEXT PRIMARY KEY,             -- in UTC, like every time here
    dollars REAL NOT NULL
);
"""


class Database:
    def __init__(self, path=":memory:"):
        self.lock = threading.Lock()  # one connection, shared by the server's threads
        self.connection = sqlite3.connect(path, check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.executescript(TABLES)

    def _run(self, *statements):
        """Run (sql, values) pairs. All of them are saved, or none."""
        with self.lock, self.connection:
            return [self.connection.execute(sql, values).fetchall() for sql, values in statements][-1]

    def add_chat(self, chat_id, version, model, messages):
        self._run(("INSERT INTO chats (id, version, model, messages) VALUES (?, ?, ?, ?)",
                   (chat_id, version, model, _json(messages))))

    def add_turn(self, chat_id, turn, messages):
        """Save one message and its answer. Returns its number in the chat."""
        return self._run(
            ("UPDATE chats SET messages = ? WHERE id = ?", (_json(messages), chat_id)),
            (("INSERT INTO turns (chat_id, number, customer, reply, actions, told_too_much, error, seconds) "
              "SELECT ?, COUNT(*) + 1, ?, ?, ?, ?, ?, ? FROM turns WHERE chat_id = ? RETURNING number"),
             (chat_id, turn["customer"], turn["reply"], _json(turn["actions"]), _json(turn["told_too_much"]),
              turn["error"], turn["seconds"], chat_id)))[0]["number"]

    def get_chat(self, chat_id):
        """The chat with its turns and thumbs, or None."""
        rows = self._run(("SELECT * FROM chats WHERE id = ?", (chat_id,)))
        if not rows:
            return None
        turns = self._run((("SELECT turns.*, thumb, reason FROM turns LEFT JOIN feedback USING (chat_id, number) "
                            "WHERE chat_id = ? ORDER BY number"), (chat_id,)))
        return {**rows[0], "messages": json.loads(rows[0]["messages"]), "turns": [
            {**turn, "actions": json.loads(turn["actions"]), "told_too_much": json.loads(turn["told_too_much"])}
            for turn in turns]}

    def rate(self, chat_id, number, thumb, reason=None):
        """Save a thumb, or remove it if `thumb` is None. Returns False if there is no such answer."""
        answer = ("SELECT 1 FROM turns WHERE chat_id = ? AND number = ? AND error IS NULL", (chat_id, number))
        if not self._run(answer):
            return False
        if thumb is None:
            self._run(("DELETE FROM feedback WHERE chat_id = ? AND number = ?", (chat_id, number)))
        else:
            self._run(("INSERT OR REPLACE INTO feedback (chat_id, number, thumb, reason) VALUES (?, ?, ?, ?)",
                       (chat_id, number, thumb, reason)))
        return True

    def works(self):
        return bool(self._run(("SELECT 1", ())))

    def add_spending(self, dollars):
        self._run((("INSERT INTO spending VALUES (date('now'), ?) "
                    "ON CONFLICT (day) DO UPDATE SET dollars = dollars + excluded.dollars"), (dollars,)))

    def spent_today(self):
        return self._run(("SELECT TOTAL(dollars) AS total FROM spending WHERE day = date('now')", ()))[0]["total"]

    def chats_today(self):
        """Chats with at least one message today. Opening the page does not count."""
        return self._run(("SELECT COUNT(DISTINCT chat_id) AS total FROM turns WHERE created >= date('now')", ()))[0]["total"]

    def rated(self):
        """Every rated answer, newest first."""
        return [dict(row) for row in self._run((
            ("SELECT * FROM feedback JOIN turns USING (chat_id, number) JOIN chats ON chats.id = chat_id "
             "ORDER BY feedback.created DESC, feedback.rowid DESC"), ()))]


def _json(value):
    return json.dumps(value, ensure_ascii=False)
