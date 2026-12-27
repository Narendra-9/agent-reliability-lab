"""A small server on this computer plays the part of OpenAI."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler
from socketserver import ThreadingTCPServer

import pytest

from reliability_lab.openai_api import ApiError, OpenAI
from reliability_lab.streaming import Stream

HELLO = [{"role": "user", "content": "hi"}]


@pytest.fixture
def server():
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_POST(self):
            fake.connections.add(self.client_address)
            fake.bodies.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            status, events, pause = fake.answers.pop(0)
            self.send_response(status)
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            for event in events:
                data = (f"data: {event}\n\n" if status == 200 else event).encode()
                self.wfile.write(b"%x\r\n%s\r\n" % (len(data), data))
                self.wfile.flush()
                time.sleep(pause)
            self.wfile.write(b"0\r\n\r\n")

        def log_message(self, *_):
            pass

    fake = ThreadingTCPServer(("127.0.0.1", 0), Handler)
    fake.daemon_threads = True
    fake.answers, fake.bodies, fake.connections = [], [], set()
    fake.url = f"http://127.0.0.1:{fake.server_address[1]}/v1/chat/completions"
    threading.Thread(target=fake.serve_forever, daemon=True).start()
    yield fake
    fake.shutdown()


def piece(**delta):
    return json.dumps({"choices": [{"delta": delta}]})


USAGE = json.dumps({"choices": [], "usage": {"prompt_tokens": 10, "completion_tokens": 2}})
TEXT = [piece(role="assistant", content=""), piece(content="Hel"), piece(content="lo ₹"), USAGE, "[DONE]"]


def test_joins_text_and_times_the_first_token(server):
    server.answers.append((200, TEXT, 0.05))
    message = OpenAI("gpt-6-luna", 1, send=Stream("k", url=server.url))(HELLO)
    assert message["content"] == "Hello ₹" and message["usage"]["output"] == 2
    timing = message["timing"]
    # The empty first piece does not count as a token.
    assert timing["connect"] < 0.05 <= timing["first"] < timing["total"]
    assert server.bodies[0]["stream"] and server.bodies[0]["stream_options"] == {"include_usage": True}


def test_joins_two_tool_calls(server):
    call = lambda i, **f: piece(tool_calls=[{"index": i, "function": f}])
    server.answers.append((200, [call(0, name="refund", arguments=""), call(0, arguments='{"a":'), call(0, arguments="1}"),
                                 call(1, name="look_up_order", arguments="{}"), USAGE, "[DONE]"], 0))
    calls = OpenAI("gpt-6-luna", 1, send=Stream("k", url=server.url))(HELLO)["tool_calls"]
    assert [c["function"] for c in calls] == [{"name": "refund", "arguments": {"a": 1}},
                                              {"name": "look_up_order", "arguments": {}}]


@pytest.mark.parametrize("reuse, connections", [(True, 1), (False, 3)])
def test_connections_are_reused_only_when_asked(server, reuse, connections):
    server.answers += [(200, TEXT, 0)] * 3
    api = OpenAI("gpt-6-luna", 1, send=Stream("k", reuse=reuse, url=server.url))
    for _ in range(3):
        api(HELLO)
    assert len(server.connections) == connections


def test_retries_are_counted_and_a_cut_answer_fails(server):
    busy = json.dumps({"error": {"code": "rate_limit_exceeded", "message": "busy"}})
    server.answers += [(429, [busy], 0), (200, TEXT, 0), (200, TEXT[:2], 0)]
    api = OpenAI("gpt-6-luna", 1, send=Stream("k", url=server.url), sleep=lambda _: None)
    assert api(HELLO)["usage"]["retries"] == 1
    with pytest.raises(ApiError):
        api(HELLO)
    assert api.held == pytest.approx(0)


def test_text_is_passed_on_and_a_closed_connection_is_replaced(server):
    server.answers += [(200, TEXT, 0)] * 2
    stream, pieces = Stream("k", url=server.url), []
    api = OpenAI("gpt-6-luna", 1, send=stream)
    api(HELLO, on_text=pieces.append)
    assert pieces == ["Hel", "lo ₹"]
    stream.idle[0][0].sock.shutdown(2)  # as if the other side had closed it
    assert api(HELLO)["content"] == "Hello ₹" and len(server.connections) == 2
