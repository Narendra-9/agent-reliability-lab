"""Send requests to OpenAI or OpenRouter and time each part: connecting, the first token, and the whole answer."""

import http.client
import io
import json
import threading
import time
import urllib.error
from urllib.parse import urlsplit

URL = "https://api.openai.com/v1/chat/completions"
KEEP_SECONDS = 60  # an open connection unused for longer than this may be dead


class Stream:
    """Use as OpenAI(send=...). With reuse=True, connections stay open for the next request."""

    def __init__(self, key, reuse=True, url=URL):
        self.key = key
        self.reuse = reuse
        self.url = urlsplit(url)
        self.idle = []
        self.lock = threading.Lock()

    def open(self):
        kind = http.client.HTTPSConnection if self.url.scheme == "https" else http.client.HTTPConnection
        connection = kind(self.url.netloc, timeout=60)
        connection.connect()
        return connection

    def warm(self, count):
        """Open connections before the customers arrive."""
        self.idle += [(self.open(), time.monotonic()) for _ in range(count)]

    def close(self):
        while self.idle:
            self.idle.pop()[0].close()

    def _take(self):
        """The connection used most recently, if it is still fresh."""
        with self.lock:
            connection, used = self.idle.pop() if self.idle else (None, 0)
        if connection and time.monotonic() - used > KEEP_SECONDS:
            connection.close()
            self.close()  # the others are older
            return None
        return connection

    def __call__(self, body, on_text=None):
        started = time.perf_counter()
        old = self._take()
        connection = old or self.open()
        connected = time.perf_counter()
        keep = False
        try:
            try:
                response = self._ask(connection, body)
            except ConnectionError:
                if not old:
                    raise
                # The other side had closed the old connection. Try once with a new one.
                connection.close()
                connection = self.open()
                connected = time.perf_counter()
                response = self._ask(connection, body)
            if response.status != 200:
                raise urllib.error.HTTPError(self.url.geturl(), response.status, response.reason, response.headers,
                                             io.BytesIO(response.read()))
            data, first, last = read_events(response, on_text=on_text)
            response.read()  # an answer must be read to the end before the connection is used again
            keep = self.reuse
        except http.client.HTTPException as error:
            raise ConnectionError(str(error)) from error
        finally:
            if keep:
                with self.lock:
                    self.idle.append((connection, time.monotonic()))
            else:
                connection.close()
        data["timing"] = {
            "connect": connected - started, "first": first - started, "total": last - started,
            "server_ms": response.headers.get("openai-processing-ms"),
            "requests_left": response.headers.get("x-ratelimit-remaining-requests"),
            "tokens_left": response.headers.get("x-ratelimit-remaining-tokens")}
        return data

    def _ask(self, connection, body):
        connection.request("POST", self.url.path, json.dumps(
            {**body, "stream": True, "stream_options": {"include_usage": True}}).encode(),
            {"Content-Type": "application/json", "Authorization": f"Bearer {self.key}"})
        return connection.getresponse()


def read_events(lines, clock=time.perf_counter, on_text=None):
    """Join the pieces into one normal answer. Also returns when the first and last pieces came."""
    text, calls, usage, first, last = "", {}, None, None, None
    for line in lines:
        line = line.decode().strip()
        if not line.startswith("data:"):
            continue
        if line == "data: [DONE]":
            break
        event = json.loads(line[5:])
        if event.get("error"):
            raise ConnectionError(event["error"].get("message", "The answer stopped."))
        usage = event.get("usage") or usage
        for choice in event.get("choices") or []:
            delta = choice.get("delta") or {}
            if delta.get("content") or delta.get("tool_calls"):
                last = clock()
                first = first or last
            text += delta.get("content") or ""
            if on_text and delta.get("content"):
                on_text(delta["content"])
            for piece in delta.get("tool_calls") or []:
                call = calls.setdefault(piece["index"], {"function": {"name": "", "arguments": ""}})
                for part in ("name", "arguments"):
                    call["function"][part] += (piece.get("function") or {}).get(part) or ""
    if usage is None:
        raise ConnectionError("The answer stopped before the end.")
    end = clock()
    return ({"choices": [{"message": {"content": text, "tool_calls": [calls[i] for i in sorted(calls)]}}],
             "usage": usage}, first or end, last or end)
