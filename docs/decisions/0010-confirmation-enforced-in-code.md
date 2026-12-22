# ADR 0010: Enforce confirmation and logging in code

Status: Accepted
Date: 24 October 2026

## Context

The brief requires an explicit yes from the user before anything changes a record, and a log of
every tool call (name, inputs, result). A rule that exists only in the prompt can be skipped by
the model.

## Decision

- The tools that change data (`save_checklist`, `update_progress`, `set_reminder`) refuse to run
  unless `confirmed=true`. Without it they change nothing and return what they *would* do, so
  the agent can ask the user (`navigator/services/checklists.py`).
- Every tool call is logged by a Strands hook that records time, session, tool, inputs,
  result or error and duration as one JSON line in `data/logs/tool_calls.jsonl`
  (`navigator/hooks.py`).
- Checklists, reminders and handoff tickets use mock storage (SQLite) with synthetic users only.

## Alternatives considered

- **Confirmation as a prompt rule only.** Rejected: the model could skip it.
## Consequences

- Tested by switching confirmation off on purpose: exactly the three tests that guard it failed.
- Logs and the mock database are runtime data and are not committed to git.
- On its own, this rule still lets the model decide when to pass `confirmed=true`. The agent
  (ADR 0012) closes that gap: the model never sees `confirmed`. The Strands tool previews the
  change, pauses the agent with an interrupt, and applies the change only if the user's own
  answer is a clear yes.
