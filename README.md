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
  "domain": "airline",
  "messages": [{"index": 1, "role": "user", "text": "Please add 2 checked bags to KTM204."}],
  "draft_message": "I have added 2 checked bags to KTM204.",
  "tool_events": [],
  "initial_records": {}
}
```

The answer holds the decision, the reasons, a text for the agent and, if all is well, the receipt.
The API saves no chats, limits the size and number of requests, and accepts browser calls only from
the websites in `REALLYDONE_WEB_ORIGINS`. It has no login, so do not put it on the open internet
with a paid API key.

To build the website data again: `uv run --env-file .env python scripts/build_demo.py`.

## Where things are

| Folder | What it holds |
|---|---|
| `src/reallydone/` | The checker, the sandbox and the API |
| `config/` | The known actions, and the rules for send and hold |
| `eval/` | Measurements. The only code that may see the correct answers |
| `results/` | Every number we publish |
| `web/` | The website |

## Limits

- The checker is not yet measured on chats it has never seen. On 30 development chats it stopped 8
  of 16 wrong jobs and let 14 of 14 right ones pass. We built the rules on these chats, so this is
  not a final result.
- It compares the chat with the records. If the agent misunderstood the customer and the customer
  agreed, it sees no problem.
- It does not check advice, tone, or whether company rules were followed.
- Vague words such as "my other card" go to a person, even when all is well.
- The chats are simulated, in English, from two older AI models and two kinds of company. No real
  company has used it yet. Researchers have also reported that some of the benchmark's tasks are
  faulty.
- Gift card balances are not checked, because the returned records do not show them.

## Use of AI

Vishal Verma directed this project. Claude (including Claude Code) helped to plan it, wrote most of
the code, the tests and the website, and ran the Git commands on Vishal's instructions. The product
uses gemini-3.5-flash-lite only to read requests and claims out of text. All decisions are made by
code.

## Credits

The chats and starting records come from [tau-bench](https://github.com/sierra-research/tau-bench)
by Sierra (MIT licence, see [NOTICE.md](NOTICE.md)). The idea that a language model should not be
the judge follows [arXiv 2606.09863](https://arxiv.org/abs/2606.09863).

ReallyDone is published under the [MIT licence](LICENSE).
