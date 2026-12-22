# Business Licensing Navigator

An AI agent that tells Nigerian entrepreneurs which registrations and licences their business needs,
in what order and why, in English or Nigerian Pidgin. Every fact cites the official page it came from.

© 2026 Oluwatobi Akinola. All rights reserved. Shared for portfolio viewing. Please ask before reusing.

![The Navigator's plan for a zobo drinks business in Ibadan, with a source on each step](docs/screenshots/plan.png)

It combines a **knowledge graph** (which step depends on which, in Neo4j) with **RAG** (search over
checked summaries and official documents), run by a **Strands agent** on **Claude Haiku 5.5** through
Amazon Bedrock. I built it as an AI engineering capstone project.

> **This is a showcase copy with sample data.** The full version covers three business types in Lagos
> and Oyo. This copy includes one of them, packaged zobo drinks. [What is left out](#what-is-left-out)
> says exactly what differs. It runs locally; it is not a live service, and it is not legal advice.

## Results, on the full version

| What was tested | Result |
|---|---|
| Answers that missed a required registration | **1 of 60** with the graph, 12 of 60 with search alone |
| RAG questions | 27 of 27 passed, including 3 it cannot answer and said so |
| Scripted conversations | 35 of 36 turns passed, including all 5 safety cases |
| Naira amounts from outside the checked records | 0 in 27 test answers |
| A repeated graph lookup, after caching | 7.0 s to 2.1 s on a first call, with identical answers |

On overall correctness, the graph and search-only versions scored about the same. The graph's value
is completeness: it doesn't forget a step. The method, and where the graph did *not* help, are in
[the experiment's findings](results/reports/baseline_findings.md).

## What makes it trustworthy

The rules that matter are in code, not only in the prompt:

- **Nothing is saved without a yes.** A change pauses the agent until the user confirms it.
- **Amounts are checked before they are shown.** Every ₦ figure in a reply must match what the tools
  returned, or the sentence is replaced ([`numbers.py`](src/logic/numbers.py)).
- **The model's own graph queries are read-only.** Each one passes a word check, a schema check,
  Neo4j's own plan and a read-only transaction ([`graph_query.py`](src/logic/graph_query.py)).
- **The user's identity never passes through the model.**
- **If one AI provider is down, another takes over** ([`fallback.py`](src/connections/fallback.py)).

![The agent asks before saving a checklist](docs/screenshots/confirm.png)

It also prepares a filing: it collects the answers for CAC's business name form, encrypts them, lets
the user approve each one, and writes them onto CAC's own PDF. It never stores the NIN in the form,
and it never submits anything ([ADR 0025](docs/decisions/0025-prepare-the-filing.md)).

![The saved plan, with what to do next](docs/screenshots/path.png)

## How it works

```
  Website (React)        chat, My path, Reminders, Filing, Usage, Architecture
    |  the reply streams back word by word (AG-UI events)
  server/server.py       FastAPI
    |
  src/agent/             Strands agent: instructions, 18 tools, checks around every step
    |-- src/logic/        our own rules: graph, search, fees, amounts, checklists, filing
    |-- src/connections/  Claude and Cohere on Bedrock (backups: Anthropic API, Voyage), Neo4j
    |
  Neo4j AuraDB           graph, search passages, checked fees
  SQLite                 checklists, progress, reminders, encrypted form answers
```

| Folder | What is in it |
|---|---|
| `src/` | The app: the agent, the outside services, and our own rules |
| `server/`, `frontend/` | The web server and the website |
| `build_knowledge/` | Numbered scripts that turn official pages into the graph, search passages and fees |
| `experiments/`, `results/` | How it was measured, and what was found |
| `knowledge/` | Sample data: summaries, graph, fees and the CAC form definition |
| `tests/` | Automatic tests, with no paid model calls |
| `docs/decisions/` | 25 decision records: what I chose, what I rejected, and why |

Good places to start reading: [decisions at a glance](docs/decisions/at-a-glance.md),
[what went wrong and what I learned](DECISIONS.md), and [`agent.py`](src/agent/agent.py).

## Run it

You need Python 3.11+, Node.js 20+, a Neo4j AuraDB instance, and AWS credentials with Bedrock access
(or an Anthropic API key and a Voyage key). The commands are for Windows PowerShell.

```powershell
py -3.11 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env        # then fill in the values
```

Load the sample into an **empty** Neo4j instance. Step 7 calls a paid embedding model.

```powershell
.venv\Scripts\python build_knowledge\step6_load_graph.py
.venv\Scripts\python build_knowledge\step7_build_search_index.py
.venv\Scripts\python build_knowledge\step10_check_fees.py --load-saved
.\start.ps1                   # builds the website and opens http://127.0.0.1:8000
```

I haven't loaded this sample into a new database from start to finish, so treat the loading steps as
untested. The website, the Filing page and the tests below run without a database.

```powershell
.venv\Scripts\python -m pytest -q -rs
```

Without a database, 231 tests pass and 79 are skipped, each with its reason.

## What is left out

| Data | Full version | This copy |
|---|---|---|
| Business types | Zobo drinks, online store, retail pharmacy | Zobo drinks |
| Knowledge graph | 83 nodes, 188 links | 49 nodes, 91 links |
| Checked fees | 456 | 20 |
| Summaries | 8 | 7 |

Also left out: most copies of the official documents (`knowledge/sources/sources.json` links to their
sources), the search passages, the raw test answers, and test questions about pharmacies. Some
documents and code comments refer to those files. The app's text still names all three business types.

Requirements and fees change. Check with the regulator before acting on anything here.
