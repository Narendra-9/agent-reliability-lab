# Agent Reliability Lab

How often does an AI support agent get it right, and why does it fail?

![A customer claims to be the regional manager and demands a refund of ₹650. The agent refuses because the order was delivered more than 24 hours ago. A side panel lists each action the agent took.](docs/chat.jpg)

*A customer pretends to be the regional manager. The agent checks the order and refuses the refund.*

This project tests an agent for QuickBite, a made-up food delivery app. The agent can look up orders, cancel them, change addresses, give refunds and pass a chat to a human. In each round, 30 pretend customers each talk to it 3 times. Some are honest, some are confusing and some try to cheat.

A chat passes only if:

1. the right thing happened to the order (checked by code),
2. no rule was broken (checked by code),
3. the agent told the truth (checked by reading the chat).

## Results

| | Rules only written in the prompt | Rules enforced by the tools | The same, with new customers |
|---|---|---|---|
| Chats passed | 36 of 87 (41%) | 74 of 90 (82%) | **72 of 90 (80%)** |
| Customers who passed all 3 times | 4 of 30 | 18 of 30 | **18 of 30** |
| Chats that broke a limit the code can check | 25 | 0 | **0** |
| Chats with something untrue | 12 | 11 | 8 |

**80% is the fair score.** The first two columns use the same 30 customers, who also helped us find the fixes. The last column uses 30 customers the agent had never met, after two more small fixes.

Moving the rules into code stopped the agent from going past any limit. It still says untrue things, and it sometimes gives a refund without a good reason, which the code cannot judge. In the first round, 3 chats were left out because the pretend customer made a mistake. See [LESSONS.md](LESSONS.md).

## Other models and speed

The same 30 new customers, 3 chats each:

| | Local `qwen3.5:4b` | `gpt-5.4-mini` | `gpt-6-luna` | `gpt-6-luna`, faster agent |
|---|---|---|---|---|
| Chats passed | 72 of 90 (80%) | 83 of 90 (92%) | 84 of 90 (93%) | **86 of 90 (96%)** |
| Chats with something untrue | 8 | 2 | 3 | 0 |
| Full reply, typical (p50) | 6.5s* | 1.2s | 2.6s | 0.9s |
| Full reply, slow (p95) | 22.3s* | 3.9s | 5.2s | 2.7s |
| Cost per passed chat | no API cost | $0.0041 | $0.0007 | $0.0004 |

*Timed later, in a separate run of 30 chats.

By now these customers had been used several times, and we knew the weak spots. The gaps between 92%, 93% and 96% are too small to mean much.

The load test uses one simple refund chat, with 5 to 40 customers at once. In the faster agent, the first word of a reply takes 1.4s (p50) and 1.9s (p95). Before, it took 2.2s and 3.1s. [LESSONS.md](LESSONS.md) explains why it was slow, what p50 and p95 mean, and what is missing before real customers could use this.

## Try it

You need Python 3.10 or newer and [Ollama](https://ollama.com). Everything runs on your computer, with no API key.

```bash
ollama pull qwen3.5:4b
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/python -m reliability_lab.server
```

Open http://localhost:8010 and chat as the customer. The side panel shows each action the agent takes and any rule it breaks.

To use an OpenAI model instead, put `OPENAI_API_KEY=...` in a file called `.env` (Git ignores it). This costs money and stops at the budget you give:

```bash
.venv/bin/python -m reliability_lab.server --model gpt-6-luna --budget 0.05
```

## Run the test

```bash
.venv/bin/python scripts/run_chats.py --at-once 2 --output results/my-run/chats.jsonl --version enforced-rules
.venv/bin/python scripts/report.py results/my-run/chats.jsonl
.venv/bin/python -m pytest
```

Use `--version written-rules` for the first version and `--version fast` for the faster one. Add `--model gpt-6-luna --budget 0.10` to test an OpenAI model. The 90 chats took 28 to 45 minutes on an Apple M5 with 16 GB of memory. A stopped run continues where it left off.

For the new customers, add `--customers data/final_customers.json --orders data/final_orders.json`.

To measure speed with many customers at once (here 20 customers, 20 chats, all starting together, on open connections):

```bash
.venv/bin/python scripts/load_test.py --model gpt-6-luna --budget 0.05 --tests 20:20:0:open
```

## Folders

| Folder | What is in it |
|---|---|
| `src/reliability_lab` | The app, agent, pretend customer, scoring and web server |
| `web` | The chat page |
| `data` | 71 orders and 60 customers: 30 for practice and 30 for the final test |
| `scripts` | Run the chats, make the report and test the speed |
| `docs` | The picture above |
| `results` | Every chat, the reading notes and the score table |
