"""Talk to a model running in Ollama on this computer."""

import json
import urllib.request

URL = "http://localhost:11434/api/chat"
MODEL = "qwen3.5:4b"


def chat(messages, tools=None, model=MODEL, seed=0, temperature=0.6, think=False, max_tokens=400):
    """Send the conversation and return the model's reply message."""
    body = {
        "model": model, "messages": messages, "stream": False, "think": think, "keep_alive": "30m",
        "options": {"seed": seed, "temperature": temperature, "num_ctx": 8192, "num_predict": max_tokens},
    }
    if tools:
        body["tools"] = tools
    request = urllib.request.Request(URL, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=300) as response:
        return json.load(response)["message"]
