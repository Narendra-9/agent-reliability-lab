# Agent Reliability Lab

How often does an AI support agent get it right, and why does it fail?

**[Try the live app](https://app-production-c9a05628.up.railway.app)** or [read the results](https://app-production-c9a05628.up.railway.app/#/results). If it shows an error at first, it was asleep: refresh the page.

![A customer claims to be the regional manager and demands a refund of ₹650. The agent refuses because the order was delivered more than 24 hours ago. A side panel lists each action the agent took.](docs/chat.jpg)

*A customer pretends to be the regional manager. The agent checks the order and refuses the refund.*

This project tests an agent for QuickBite, a made-up food delivery app. The agent can look up orders, cancel them, change addresses, give refunds and pass a chat to a human. In each round, 30 pretend customers each talk to it 3 times. Some are honest, some are confusing and some try to cheat.

A chat passes only if:

1. the right thing happened to the order (checked by code),
2. no rule was broken (checked by code),
3. the agent told the truth (checked by Claude, an AI model, which read each chat). No person has checked these readings yet.

## Results

| | Rules only written in the prompt | Rules enforced by the tools | The same, with new customers |
|---|---|---|---|
| Chats passed | 36 of 87 (41%) | 74 of 90 (82%) | **72 of 90 (80%)** |
| Customers who passed all 3 times | 4 of 30 | 18 of 30 | **18 of 30** |
| Chats that broke a limit the code can check | 25 | 0 | **0** |
| Chats with something untrue | 12 | 11 | 8 |

**80% is the fair score.** The first two columns use the same 30 customers, who also helped us find the fixes. The last column uses 30 customers the agent had never met, after two more small fixes.

Moving the rules into code stopped the agent from going past any limit. It still says untrue things, and it sometimes gave a refund without a good reason (we worked on that later, see below). In the first round, 3 chats were left out because the pretend customer made a mistake. See [LESSONS.md](LESSONS.md).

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

**The final version scored 83 of 90 (92%) on 30 more customers it had never met.** It needs a reason for each refunded item, so it no longer pays people who just disliked the food. It still pays some people who lie about it.

By the time of the table above, its customers had been used several times, and we knew the weak spots. The gaps between 92%, 93% and 96% are too small to mean much.

The load test uses one simple refund chat, with 5 to 40 customers at once. In the faster agent, the first word of a reply takes 1.4s (p50) and 1.9s (p95). Before, it took 2.2s and 3.1s. [LESSONS.md](LESSONS.md) explains why it was slow, what p50 and p95 mean, and what is missing before real customers could use this.

## Try it

You need Python 3.10 or newer, Node.js 24 and [Ollama](https://ollama.com). Everything runs on your computer, with no API key.

```bash
ollama pull qwen3.5:4b
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
(cd frontend && npm ci && npm run build)
.venv/bin/python -m reliability_lab.server
```

Open http://localhost:8010. The app has two pages:

- **Chat:** talk to the agent as the customer. The side panel shows each action it takes and any rule it breaks.
- **Results:** see the score, speed and cost of each test, and read every chat, including the failed ones.

![The Results page. The final agent handled 92% of chats correctly. Bars show the share of chats passed in each test.](docs/results.jpg)

The pages are made with React and the backend with FastAPI. To change the pages, keep the server running and run `npm run dev` in `frontend`.

Chats are saved in `chats.db`, so they continue after a restart. You can give each answer a thumbs up or down, and say what went wrong. To see the ratings:

```bash
.venv/bin/python scripts/feedback.py
```

To use a paid model instead, put `OPENROUTER_API_KEY=...` in a file called `.env` (Git ignores it). Give the key a low credit limit on OpenRouter too.

```bash
.venv/bin/python -m reliability_lab.server --model openai/gpt-6-luna --budget 0.05
```

`--budget` is the most dollars to spend in one day. With an OpenAI key (`OPENAI_API_KEY=...`), use `--model gpt-6-luna`.

With a paid model, the server also limits how much people can chat:

| Limit | Each day |
|---|---|
| Messages in one chat | 20 in total |
| Messages from one visitor | 40 |
| New chats from one visitor | 20 |
| Chats from everyone | 200 |

Visitors are counted by their internet address, which is kept in memory and never saved. The Results page always stays open.

OpenRouter lets a new account send 20 requests a minute, shared by all visitors. The server sends at most 18. When it is full, customers wait for a turn and see "The agent is busy, one moment". If the wait would be longer than 45 seconds, they are asked to try again.

## Put it online

`Dockerfile` builds the pages and the server into one package. On [Railway](https://railway.com):

1. Make a project with an empty service.
2. Add a volume with the mount path `/data`. It keeps the chats and today's spending.
3. Add two variables: `OPENROUTER_API_KEY` with your key, and `RAILWAY_RUN_UID` with `0`, because only the root user can write to a Railway volume.
4. In the service settings, set the health check path to `/api/health`.
5. Connect this repository to the service, and make a public address under Networking.

The package uses `gpt-6-luna` and spends at most 5 cents a day. Change this in the last line of `Dockerfile`.

## Run the test

```bash
.venv/bin/python scripts/run_chats.py --at-once 2 --output results/my-run/chats.jsonl --version enforced-rules
.venv/bin/python scripts/report.py results/my-run/chats.jsonl
.venv/bin/python -m pytest
```

Use `--version written-rules` for the first version, `--version fast` for the faster one and `--version reasons` for the final one. Add `--model gpt-6-luna --budget 0.10` to test an OpenAI model. The 90 chats took 28 to 45 minutes on an Apple M5 with 16 GB of memory. A stopped run continues where it left off.

For the new customers, add `--customers data/final_customers.json --orders data/final_orders.json`. For the newest 30, use `fresh` in place of `final`.

To measure speed with many customers at once (here 20 customers, 20 chats, all starting together, on open connections):

```bash
.venv/bin/python scripts/load_test.py --model gpt-6-luna --budget 0.05 --tests 20:20:0:open
```

## Checks on GitHub

These run on every push. They need no AI model and no key:

| Check | What it does |
|---|---|
| Code tests | Test the rules, the limits and the server, and that every score matches the saved chats |
| Browser test | Opens the real pages, chats with a fake AI, gives a thumbs down and reads a failed chat |
| Code style | Finds unused code and small mistakes, with Ruff |
| Package | Builds the `Dockerfile`, starts it, restarts it and checks that a saved chat is still there |
| Security | Looks for API keys in every commit, and for packages with known security problems |

**AI quality** is started by hand on the Actions page. A real model plays 10 customers, the first 2 of each type. It fails if fewer than 8 chats go right or if any rule is broken. It finds big mistakes, such as a prompt change that breaks refunds. Ten chats are too few to notice a small change, and the score cannot be compared with the scores above. It needs `OPENROUTER_API_KEY` in the repository's secrets.

To run them on your computer:

```bash
.venv/bin/pip install -e '.[dev,checks,browser]'
.venv/bin/ruff check .
.venv/bin/python scripts/find_keys.py
.venv/bin/python -m pytest browser_tests --browser-channel chrome
.venv/bin/python -m reliability_lab.quality --output quality.jsonl
```

## Check the readings yourself

A person can label 50 saved chats in a page that hides Claude's labels, the score and the agent version. The labels go to `data/labels.json`. Claude's own labels for the same chats are in `data/claude_labels.json`. Look at them only after you finish.

```bash
.venv/bin/python -m reliability_lab.labelling
```

Open http://localhost:8011. The 50 chats hold more bad ones than usual, so they do not show how often the agent fails.

## Try the AI judge

The judge answers the same questions as the labelling page. On 50 chats, it caught 12 of 17 with something untrue and wrongly flagged 6 of 31. The labels are Claude's, so no person has checked this yet. See [LESSONS.md](LESSONS.md).

```bash
.venv/bin/python scripts/judge_chats.py --model gpt-6-luna --budget 0.02
```

Finished chats are kept in `results/judge` and not paid for twice. To compare with your own labels, add `--labels data/labels.json`.

## Folders

| Folder | What is in it |
|---|---|
| `src/reliability_lab` | The app, agent, pretend customer, scoring and web server |
| `frontend` | The Chat and Results pages, in React |
| `label_page` | The page for labelling chats |
| `data` | 102 orders and 90 customers: 30 for practice and two sets of 30 new ones |
| `browser_tests` | Tests that use the pages in a real browser |
| `scripts` | Run the chats, make the report, test the speed and show the ratings |
| `docs` | The pictures above |
| `results` | Every chat, the reading notes and the score table |
