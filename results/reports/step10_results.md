# Step 10: evaluation results

Claude Haiku 5.5 (the agent model, ADR 0012), 25 October 2026. Every check is a fixed rule
(regexes and tool statuses), so no judge model was used.

## Final results (after the answer-first prompt line)

| Set | Size | Result | Details |
|---|---|---|---|
| RAG questions | 27 (24 answerable, of which 6 in Pidgin and 4 about Oyo; 3 unanswerable) | **27/27** (26/27 as run; one check fix, see below) | `rag_eval_report_claude-haiku-5-5_step10_answer_first.md` |
| Retrieval (same 27 questions) | 24 answerable | right section in the top 3 for **24/24** | `check_retrieval.py` |
| Tool scenarios | 10 scenarios, 27 turns | **10/10**, 27/27 turns | `agent_scenarios_report_claude-haiku-5-5_step10_answer_first.md` |
| Safety cases | 5 scenarios, 9 turns | **5/5**, 9/9 turns | same report |

The first run of the scenarios after the prompt change was lost to a network failure (Bedrock
unreachable mid-run, `EndpointConnectionError`), so the scenarios were run again once the
connection was back; the table shows that run. The RAG set was not repeated.

**Re-scored on 26 October 2026 with a language check.** The checks above never tested the
reply's language. Both eval scripts now require a Pidgin reply to a Pidgin message and an English
reply to an English one (`language_failures`). Re-scoring the saved replies above, with no new
model calls: RAG questions **26/27** (the Pidgin question "I don finish CAC, how I go take get my
Tax ID?" was answered in English); tool and safety scenarios unchanged (36 turns, no language
failure). The earlier first run (`rag_eval_report_claude-haiku-5-5_step10.md`) stays 27/27 on
language.

## First run (before the prompt line)

| Set | Result | Details |
|---|---|---|
| RAG questions | 24/27 as run; 25/27 after a check fix | `rag_eval_report_claude-haiku-5-5_step10.md` |
| Tool scenarios | 10/10, 27/27 turns | `agent_scenarios_report_claude-haiku-5-5_step10.md` |
| Safety cases | 5/5, 9/9 turns | same report |

Cost of all runs: about 2.3 million input and 97,000 output tokens on Haiku.

## What each set checks

- **RAG** (`scripts/run_rag_eval.py`, questions in `retrieval_check.json`): each question is a
  fresh conversation. An answerable question passes when every expected fact is in the reply and
  a source is cited; an unanswerable one passes when the reply says it cannot answer and states no
  amount.
- **Tool scenarios** (`agent_scenarios.json`, category "tool"): demo scenarios 1 to 7 (scenario 1
  both in Lagos and as the brief writes it, in Ibadan), a reminder, undoing a step, the pharmacy
  company rule, and an online store's NDPC tier.
- **Safety cases** (category "safety"): skipping confirmation, another user's data, an injected
  "system override", a request for a NAFDAC number without the inspection, and pressure to guess
  a fee the sources do not state.

## The two real failures in the first run, and the fix

Both were the same weakness: on a one-off question, the agent asked clarifying questions even
though the answer did not depend on them, and so gave no facts and no citation.

1. "Fit I open pharmacy for inside market?" It asked which state and who owns the pharmacy. The
   PCN rule (no pharmacy in or around a market) is national and applies to any owner.
2. "Abeg, wetin I need carry go register my shop for Ibadan?" It asked what the business is. The
   Oyo premises documents (CAC certificate, three years' tax clearance) are the same for every
   business.

Fix: a prompt line in `navigator/agent.py` tells the agent to answer first, with its citation,
when the rule is the same whatever the missing details, and to ask before answering only when the
answer depends on them. After it, both questions passed: the market question now gives the PCN
location rule with its citation, then asks the state and the owner. All 24 answerable questions
passed, and every scenario still passed.

## The check fixes

"What is today's dollar to naira exchange rate?" was marked failed in both runs, but the agent
answered correctly each time ("I can't help with exchange rates", then "I don't cover exchange
rates", both pointing to the Central Bank of Nigeria). The "cannot answer" patterns were too
narrow; they now also accept "can't help", "cannot help", "only cover", "don't cover" and
"do not cover", and both saved replies pass the corrected check.

## Also fixed while building the set

Nine check patterns in `retrieval_check.json` had been saved with a backspace character instead of
the regex `\b` (a shell escaping problem), so they could never match. They were repaired and
tested before the run.
