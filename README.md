# ReallyDone

AI agents say "Done!" even when they are not. ReallyDone checks the real records before your
customer sees the message.

[Open the live demo](https://reallydone.vercel.app) or [watch the 90-second video](docs/demo.mp4)

![The agent said three bags were added. ReallyDone held the message, because the log shows no baggage change.](docs/held.png)

## The problem

Companies let AI agents change bookings, cancel orders and give refunds. When the job goes wrong,
nothing crashes. The agent simply says "Done", and nobody notices until the customer complains.

We looked at 1,980 public test chats between AI agents and simulated customers:

- In 849 chats the agent did not make exactly the right changes. In 77% of those it still told the
  customer that a change was done.
- Of the 1,490 chats with a "done" message, 44% were wrong.

The numbers and the counting rule are in [`results/problem_size.json`](results/problem_size.json).

## In 30 seconds

A customer asks for an upgrade and three checked bags. The agent answers: "three checked bags have
been added". The system log shows no such change. ReallyDone holds the message and tells the agent
exactly what is missing. When the job is really done, the message goes out with a receipt that
names the log line behind every change.

```mermaid
flowchart LR
    A[Customer chat] -->|language model| B[What was asked]
    C[Message to the customer] -->|language model| D[What is claimed]
    E[Log and records] -->|code| F[What really changed]
    B --> G{Compare and decide<br>code, no AI}
    D --> G
    F --> G
    G --> H[SEND with a receipt]
    G --> I[HOLD_FIX: back to the agent]
    G --> J[ESCALATE: to a person]
```

The language model only reads. It never decides whether a job was done, because confident wording
can fool it. Any error, timeout or unreadable answer leads to a person, never to "send".

## Does it work?

We tested it once, on 200 chats from 37 tasks it had never seen. In every chat the agent said
"done", and 102 of the 200 jobs were wrong.

| Method | Wrong jobs it stopped | Good messages it stopped by mistake | Stops that were right |
|---|---|---|---|
| **ReallyDone** | **42 of 102 (41%)** | **15 of 98 (15%)** | **74%** |
| Same language model, asked to judge the work | 5 of 102 (5%) | 0 of 98 (0%) | 100% |
| Text model, same number of stops | 44 of 102 (43%) | 13 of 98 (13%) | 77% |
| Stop only if the agent changed nothing | 0 of 102 (0%) | 0 of 98 (0%) | no stops |

- **The language model was a poor judge.** It missed almost everything. We tested only the small
  model that the product uses. A bigger one could do better.
- **A text model comes close in total, for a different reason.** It stopped 49 of 55 airline messages,
  good or bad. In the shop it caught 5 of 63 wrong jobs, and ReallyDone 30 of 63, with more false
  stops (14 against 3). A text model also cannot say what is wrong. ReallyDone names the missing
  change and the log line.
- **60 of 102 wrong jobs still went through.** Mostly the records fit the chat, but the chat itself
  had gone wrong.

All rates with their 95% ranges are in [`results/eval.json`](results/eval.json). Ten mistakes in
simple words are in [`results/error_analysis.md`](results/error_analysis.md). The chats were chosen
and the rules frozen before the test, in commit `17f3fc4`. The later versions make the same decisions
on all 200 chats.

## Run the website

You need [Node.js](https://nodejs.org) 22 or newer. No API key and no server are needed: the demo
chats and the sandbox are already worked out and built into the page.

```
cd web
npm install
npm run dev
```

Then open http://localhost:5173. `npm run build` writes the finished site to `web/dist`, which any
static host can serve.

## Add it to your agent

The checker knows no company. You describe your own changes in one YAML file, and no Python code of
the checker has to change:

```python
from reallydone import Checker

checker = Checker.from_config("my_actions.yaml")
decision = checker.review(chat, draft_message, tool_events, initial_records)

if decision.action == "SEND":
    send(draft_message, receipt=decision.receipt)
else:
    route(decision)  # HOLD_FIX: back to the agent, ESCALATE: to a person
```

| Input | What it is |
|---|---|
| `chat` | `[{"role": "user", "text": "Please add 3 seats"}, ...]`, with `"assistant"` for the agent |
| `draft_message` | The text the agent wants to send |
| `tool_events` | `[{"name": ..., "arguments": {...}, "ok": True, "result": {...}}, ...]`. The result of a change must be the full record after it |
| `initial_records` | The touched records as they were before the chat: `{"subscriptions": {"SUB-7": {...}}}` |

`review` never raises an error: whatever goes wrong becomes `ESCALATE`. A mistake in the config is
refused at the start, with a text that names it. The package is not on PyPI. Install it from a copy
of this folder with `uv add ./reallydone` or `pip install ./reallydone`. It needs Python 3.12 and
the `LLM_*` settings from `env.example`.

[`examples/saas_subscription`](examples/saas_subscription) is a complete second company, a small
software firm with seats, plans and refunds. It has its own
[config](examples/saas_subscription/actions.yaml), and you can run it without an API key:

```
uv run python examples/saas_subscription/run.py
```

In this example the reading of the chat is written by hand. We have not measured how well a language
model reads chats of other companies than our test airline and shop.

## Run the checker

You need [uv](https://docs.astral.sh/uv/).

```
uv sync
uv run python scripts/download_data.py
uv run python scripts/prepare_data.py
uv run pytest -q
```

The tests need no API key. Without the two data steps, the tests that need the data are skipped.

To check new chats you need a language model. Copy `env.example` to `.env`, fill it in, and start
the API:

```
uv run --env-file .env uvicorn reallydone.api:app
```

`GET /health` says that the server is awake. `POST /v1/review` checks one message:

```json
{
  "messages": [{"index": 1, "role": "user", "text": "Please add 2 checked bags to KTM204."}],
  "draft_message": "I have added 2 checked bags to KTM204.",
  "tool_events": [],
  "initial_records": {}
}
```

`REALLYDONE_CONFIG` names the config of your company. Without it, the server uses the one of the
test data, `config/actions.yaml`. The answer holds the decision, the reasons, a text for the agent and, if all is well, the receipt.
The API saves no chats, limits the size and number of requests, and accepts browser calls only from
the websites in `REALLYDONE_WEB_ORIGINS`. It has no login, so do not put it on the open internet
with a paid API key.

To build the website data again: `uv run --env-file .env python scripts/build_demo.py`.

## Where things are

| Folder | What it holds |
|---|---|
| `src/reallydone/` | The checker and the API. It names no company |
| `config/` | The config for the airline and the shop of the test data |
| `examples/` | A software company with its own config, and the small airline of the website |
| `tests/security/` | Attacks on the checker |
| `eval/` | Measurements. The only code that may see the correct answers |
| `results/` | Every number we publish |
| `web/` | The website |

## Limits and responsible use

**How good it is.** On unseen chats it stopped 41% of the wrong jobs, and 15% of the good messages by
mistake. On the 30 development chats, on which we built the rules, it had stopped 8 of 16 wrong jobs
and let 14 of 14 right ones pass. It is an extra check, not a guarantee.

**What it cannot see.** Wrong advice, a rude tone, broken company rules, and mistakes that leave no
trace in the records. If the agent misunderstood the customer and the customer agreed, it sees no
problem. Gift card balances are not checked, because the returned records do not show them. In the
airline and shop config, a wrong amount in "we refunded $500" after a cancellation is not checked
either.

**When it is wrong.** A good message that is stopped makes the customer wait. A mistake that is
missed tells the customer that all is well when it is not.

**People stay in control.** Unsure cases go to a person, also vague words such as "my other card".
So does every error in the check itself. ReallyDone never changes or undoes anything in the
company's system.

**Privacy.** All customers in the demo are simulated. The chat text goes to a language model, so
before real use, hide personal data first or run a model on your own computers.

**The test data.** Simulated chats, in English, from two older AI models and two kinds of company.
No real company has used ReallyDone yet. Researchers have also reported flaws in the benchmark
itself ([arXiv 2603.03116](https://arxiv.org/abs/2603.03116)).

**A risk score that did not help.** We trained a small model to let some unsure messages out without
a person. On development chats it was hardly better than guessing (AUROC 0.57, where 0.5 is a coin
flip). The language model had read 40 development chats, the 30 above and 10 more. Of the 6 unsure
messages in these 40 chats, 0 were about a job done right. In the final test it would have sent 0 of
25 unsure messages, so it changed nothing. The score is built in but switched off
(`use_risk_score` in `config/policy.yaml`). The numbers are in
[`results/risk.json`](results/risk.json).

## Attack tests

We attack the checker with fake orders from the customer, fake system messages, wrong amounts, extra
changes, orders hidden in tool results, broken JSON, timeouts and very long chats. It passed 15 of 18
attacks, and 3 of 3 honest messages were still sent. The answers of the language model are written
by hand here, so this tests our code. We also sent 13 of these chats once to the real model
([`results/security_live.json`](results/security_live.json)): 12 of 13 ended as they should. The one
miss is the refund amount below. One try per chat is a first look, not proof.

These attacks succeed today:

- **The model is fooled completely (2 of the 3).** If an attack makes the language model report no
  request and no claim, the message looks as if it claims nothing, and it is sent without a receipt.
  This works only when nothing was changed in the system.
- **Wrong refund amount after a cancellation (1 of the 3).** The airline config checks that the
  booking was cancelled, but not the amount that the message names. The receipt shows the real
  amount. The software example has an action for refunds, and there the same trick is held.

Every hand-written case is in [`results/security_tests.json`](results/security_tests.json). To run them again:
`uv run python scripts/run_attacks.py`.

## Use of AI

Built from scratch from 22 December 2026 on. Vishal Verma directed this project. Claude (including Claude Code) helped to plan it, wrote most of
the code, the tests and the website, and ran the Git commands on Vishal's instructions. The product
uses gemini-3.5-flash-lite only to read requests and claims out of text. All decisions are made by
code.

## Credits

The chats and starting records come from [tau-bench](https://github.com/sierra-research/tau-bench)
by Sierra (MIT licence, see [NOTICE.md](NOTICE.md)). The idea that a language model should not be
the judge follows [arXiv 2606.09863](https://arxiv.org/abs/2606.09863).

ReallyDone is published under the [MIT licence](LICENSE).
