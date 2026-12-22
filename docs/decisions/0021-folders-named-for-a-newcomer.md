# ADR 0021: Folders named so a newcomer can find things

Status: Accepted
Date: 1 November 2026

## Context

A reviewer found the repository hard to understand. There was no README at the root; `docs/`
held the knowledge summaries rather than documentation; `data/` mixed inputs, built files,
experiment results and files created at run time; and `scripts/` mixed building the knowledge,
experiments and developer tools. The web front end and its server lived in a separate copy
(`navigator-demo`) with its own copy of the agent code, which could drift from this one.

The course's `platform-starter` template was the model: a README with a folder map, one package
for the app, outside services kept apart from the app's own logic.

## Decision

Reorganise by job, with plain-English names (`docs/file-structure.md` has the full map):

| Folder | Holds | Was |
|---|---|---|
| `src/agent/`, `src/connections/`, `src/logic/` | The app: the agent; code that talks to Claude, the embedding model and Neo4j; our own rules | `navigator/`, `navigator/services/` |
| `src/config.py` | Every folder path, in one place | paths spread over 15 files |
| `server/`, `frontend/` | The web server and website | `navigator-demo/` |
| `build_knowledge/step1_...` to `step7_...` | Building the knowledge, numbered in run order | half of `scripts/` |
| `experiments/` | Measuring quality, named after the question each answers | half of `scripts/` |
| `knowledge/` | Official pages, summaries, graph, search chunks | `docs/`, most of `data/` |
| `results/` | Test questions, current reports, graph scores, old runs | `data/eval/`, `data/graph/` |
| `docs/decisions/`, `docs/diagrams/`, `docs/screen_designs/` | Explanations for people | `adr/`, `diagrams/`, `design/` |
| `local_data/` | Sessions, logs, the checklist database (git-ignored) | `data/sessions`, `logs`, `app` |

- Files were moved with `git mv`, so each keeps its history.
- The demo's additions (`UsageLog`, the page's language choice, `list_reminders`, `usage.py`) are now
  in `src/`; with the language choice on "auto", the agent behaves exactly as before.

Records 0001 to 0020 keep the paths they were written with; the table above maps them.

## Alternatives considered

- **Keep the layout and add a README.** Cheapest, but `docs/` holding summaries and `data/` holding
  four kinds of thing would still confuse.
- **A named package inside `src/` (`src/navigator/`).** The packaging convention for libraries; one
  more level for a reader, and this project is not published as a library.
- **Keep the demo separate.** Two copies of the agent code to keep in step by hand.

## Consequences

- Proof nothing changed: rebuilding the chunk list gives the same 95 chunks, identical field by
  field; rebuilding the graph file gives an identical `graph.json`; every script imports. Tests:
  101 in total (the demo's server tests joined). With Neo4j reachable they all ran before; on
  1 November the AuraDB host did not resolve, and the same 33 database tests also failed on the
  pre-move code, so those failures are the database, not the move.
- Imports change: `from navigator.services.graph import ...` is now `from src.logic.graph import ...`.
- `navigator-demo/` is no longer needed once this is confirmed working.
