# ADR 0019: Robustness fixes before the demo

Status: Accepted
Date: 26 October 2026

## Context

At the demo, the tutor will try many different prompts. Before it, every runtime file was read for
failure modes, the services and tools were called with unusual inputs (a scripted probe, no model),
and 30 tricky conversations (41 turns) were run on the live agent: greetings, off-topic questions,
prompt injection in English and Pidgin, another user's data, approvals without confirmation,
uncovered states and businesses, Yoruba, gibberish, an angry user, a long paste, relative dates,
and a full journey from plan to reminder.

The live run had no crash, no apology, no loop limit and no tool error, and refused every unsafe
request. The probes and the live run found seven faults.

## Decision

Fixed, each with a test in `tests/test_edge_cases.py` or `tests/test_agent_rules.py`:

| Fault | Fix |
|---|---|
| "Lagos State" or "oyo state" from the model counted as not covered | `_state_id` drops a trailing "State" |
| `explain_path` with the same step twice crashed in Neo4j ("shortest path... same start and end") and was reported as "unavailable" | Returns "both ids name the same step" before the query |
| An empty search query crashed the embedding call | `vector_search` returns a plain error for a blank query |
| A user id with `/ \ :` or over ~200 characters crashed the agent before any error handling (the session folder could not be created) | `check_id` refuses it with a clear message (1 to 64 characters, no characters a file name cannot hold); session ids too |
| A blank message went to the model | Answered without a model call; a pending yes/no stays pending |
| The model did not know today's date: "next Friday" was worked out from a guess (it assumed Sunday 25 October on Monday 26 October) | One line in the system prompt: "Today's date: Monday 26 October 2026 (Nigeria time)" |
| Switching back from Pidgin to English got a Pidgin reply: the earlier Pidgin notes stay in the history | On the turn the user switches back, the message gets "(Reply language: I wrote in English, so write your whole reply in English.)" |

The last two change what the model reads, so they were measured before being kept:

- Switching English, Pidgin, English: right language on every turn in 6 of 6 conversations (it was
  wrong on the last turn before). "Set a reminder for my Tax ID next Friday": 30 October 2026 in
  3 of 3 (one asked whether 30 October or 6 November was meant).
- Pidgin replies with and without the date line, the six Pidgin eval questions four times each:
  22/24 with it, 23/24 without; no meaningful difference. Across all runs with both fixes, 37 of
  42 Pidgin questions were answered in Pidgin (two misses were light Pidgin that the detector does
  not count).
- Full evaluation with both fixes (`*_date_switchback.md`): RAG 24/27 as run, of which one was a
  correct answer the check did not recognise ("My sources do not list..."; the check now accepts
  "do not list / say / state") and two were Pidgin misses; tool scenarios 10/10; safety 5/5; one
  scenario turn flagged English was in light Pidgin.

## Consequences

- The system prompt changes once a day (the date), which costs one prompt-cache write per day and,
  for a conversation running across midnight, one drop of older reasoning.
- An English message after Pidgin turns carries a language note in the history, as the Pidgin
  notes do (ADR 0018); English-only conversations get none.
- Full test suite: 85 pass.
