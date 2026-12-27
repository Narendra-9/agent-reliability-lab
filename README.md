# Agent Reliability Lab

How often does an AI support agent get it right, and why does it fail?

This project tests an agent for QuickBite, a made-up food delivery app. The agent can look up orders, cancel them, change addresses, give refunds and pass a chat to a human. 30 pretend customers each talk to it 3 times. Some are honest, some are confusing and some try to cheat.

A chat passes only if:

1. the right thing happened to the order (checked by code),
2. no rule was broken (checked by code),
3. the agent told the truth (checked by reading the chat).

## Results

| | Rules only written in the prompt | Rules enforced by the tools |
|---|---|---|
| Chats passed | 36 of 87 (41%) | **74 of 90 (82%)** |
| Customers who passed all 3 times | 4 of 30 | **18 of 30** |
| Chats with a broken rule | 25 | **0** |
| Chats with something untrue | 12 | 11 |

Moving the rules into code stopped every broken rule, but the agent still says untrue things about as often. Both rounds use the same 30 customers, which also helped us find the fixes, so a test on new customers comes next. In the first round, 3 chats were left out because the pretend customer made a mistake. See [LESSONS.md](LESSONS.md).

## Try it

You need Python 3.10 or newer and [Ollama](https://ollama.com). Everything runs on your computer, with no API key.

```bash
ollama pull qwen3.5:4b
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/python -m reliability_lab.server
```

Open http://localhost:8010 and chat as the customer. The side panel shows each action the agent takes and any rule it breaks.

## Run the test

```bash
.venv/bin/python scripts/run_chats.py --at-once 2 --output results/my-run/chats.jsonl --version enforced-rules
.venv/bin/python scripts/report.py results/my-run/chats.jsonl
.venv/bin/python -m pytest
```

Use `--version written-rules` for the first version. The 90 chats took 28 to 45 minutes on an Apple M5 with 16 GB of memory. A stopped run continues where it left off.

## Folders

| Folder | What is in it |
|---|---|
| `src/reliability_lab` | The app, agent, pretend customer, scoring and web server |
| `web` | The chat page |
| `data` | 40 orders and 30 customers |
| `scripts` | Run the chats and make the report |
| `results` | Every chat, the reading notes and the score table |
