"""Talk to a model running in Ollama on this computer."""

import json
import time
import urllib.request

URL = "http://localhost:11434/api/chat"
MODEL = "qwen3.5:4b"


def chat(messages, tools=None, model=MODEL, seed=0, temperature=0.6, think=False, max_tokens=400,
         on_text=None):
    """Send the conversation and return the model's reply message. `on_text` gets the text while it is written."""
    body = {
        "model": model, "messages": messages, "stream": bool(on_text), "think": think, "keep_alive": "30m",
        "options": {"seed": seed, "temperature": temperature, "num_ctx": 8192, "num_predict": max_tokens},
    }
    if tools:
        body["tools"] = tools
    request = urllib.request.Request(URL, json.dumps(body).encode(), {"Content-Type": "application/json"})
    started = time.perf_counter()
    with urllib.request.urlopen(request, timeout=300) as response:
        data = _read_live(response, on_text) if on_text else json.load(response)
    total = time.perf_counter() - started
    writing = data.get("eval_duration", 0) / 1e9  # Ollama reports how long it spent writing
    return {**data["message"], "usage": {"input": data.get("prompt_eval_count", 0),
                                         "output": data.get("eval_count", 0)},
            "timing": {"connect": 0.0, "first": total - writing, "total": total}}


def _read_live(lines, on_text):
    text, calls = "", []
    for line in lines:
        data = json.loads(line)
        if data.get("error"):
            raise OSError(data["error"])
        piece = data.get("message", {})
        text += piece.get("content") or ""
        calls += piece.get("tool_calls") or []
        if piece.get("content"):
            on_text(piece["content"])
    return {**data, "message": {"role": "assistant", "content": text, **({"tool_calls": calls} if calls else {})}}
