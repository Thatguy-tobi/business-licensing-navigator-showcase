# ADR 0018: Repeat the Pidgin reminder where the model reads last

Status: Accepted
Date: 26 October 2026

## Context

The `PidginReply` hook added a one-line reminder to the system prompt when the user wrote in
Pidgin. Haiku still sometimes answered in English. The evaluation never noticed, because it
checked facts and citations, not the reply's language. Both eval scripts now check the language
too (`language_failures`): a Pidgin message must get a Pidgin reply, an English message an
English one. On every saved reply, that check flagged exactly the two known English replies to
Pidgin questions and nothing else (all 187 replies to English questions had no Pidgin marker).

The reminder sits at the very start of a long request. A Pidgin answer is written after the model
has read thousands of tokens of English after it: tool results, or, when the user switches to
Pidgin mid-conversation, the whole English conversation before. In that switch the model often
calls no tool at all, answering from what it already has.

## Decision

On a Pidgin turn the hook now asks in three places (`navigator/hooks.py`):

1. the system prompt, as before;
2. a short note appended to the user's own Pidgin message: "(Reply language: I wrote in Nigerian
   Pidgin, so write your whole reply in Pidgin.)", the end of the prompt when no tool runs;
3. the same reminder appended after each tool result, the last thing read before answering.

Both additions are appended when the message or result is first sent and never edited later, so
the history stays exactly as sent (no history edits, which would break prompt caching and
thinking blocks). A "Yes" to a Pidgin confirmation adds no note (it carries no language) but its
tool result still gets the reminder. The tool log now reads only the first text block of a tool
result, the tool's own, so the appended reminder cannot hide a tool's status or the graph view.

## Evidence

Scratch experiment, six runs per case (no project change), today's hook against the two extra
reminders:

| Case | Today | After tool results only | Both additions |
|---|---|---|---|
| "Abeg, how much I go pay NDPC...?" | 5/6 | 6/6 | 6/6 |
| "I don finish CAC, how I go take get my Tax ID?" | 5/6 | 6/6 | 6/6 |
| English question, then a switch to Pidgin | 3/6 | 4/6 | 6/6 |

The switch case needed the note on the message: on that turn the model called no tool, so a
reminder on tool results never appeared.

With the change, full evaluation on Haiku 5.5 with the language check:

| Set | Before (Step 10, re-scored) | After |
|---|---|---|
| RAG questions | 26/27 | 26/27 (`rag_eval_report_claude-haiku-5-5_pidgin_reminders.md`) |
| of which facts and citations | all answerable passed | all answerable passed; unanswerable 3/3 |
| Tool scenarios | 10/10, 27/27 turns | 10/10, 27/27 turns |
| Safety cases | 5/5, 9/9 turns | 5/5, 9/9 turns |
| Pidgin questions in Pidgin, all runs | 26/30 before the change (four runs) | 17/18 (three runs: 5/6, 6/6, 6/6) |

The one miss after the change opened in Pidgin ("no, you no fit open retail pharmacy inside
market") and continued in English. Single-turn Pidgin went from about 87% to about 95-97% of
replies across all runs; the mid-conversation switch went from 3 of 6 to 6 of 6. Samples are small,
so these are directions, not precise rates. Nothing else got worse: the same facts, citations,
tool use and safety results. Tests: three new tests in `tests/test_agent_rules.py`; full suite 58 pass.

## Alternatives considered

- **Reminder after tool results only.** Fixed single questions but not the switch (4 of 6), where no
  tool runs.
- **Check the reply's language and ask again when it is wrong** (Strands can resume an invocation
  from a hook). Would catch every miss, but costs a second model call on each miss, and with
  streaming the user would first see the English text replaced.
- **Move the reminder out of the system prompt entirely.** Unnecessary: keeping it costs nothing,
  and the Pidgin results before this change were measured with it.

## Consequences

- The note appears in the conversation history and logs as part of the user's message.
- On a Pidgin turn the system prompt still differs from an English turn's, so a language switch
  reuses only the cached tool list (ADR 0017), as before.
- The language check is now part of every evaluation run.

## Update, 4 November 2026: a prompt-only test, and one sentence added

A reviewer argued the hook was over-engineering because a prompt could do the same. A side
experiment tested 20 prompt rewrites without the hook against the hook, on the real agent, in a
10-message conversation switching language 8 times (`results/reports/pidgin_prompt_experiment.md`).
The prompt as it was answered about half its Pidgin messages in English. The best rewrite (one added
sentence: "Never answer a Pidgin message in English, not even partly, and never answer an English
message in Pidgin.") matched the hook on Pidgin replies (36/40 each), but answered 3 of 40 English
messages in Pidgin; the hook answered all 40 in English. That sentence is now in the system prompt,
with the hook kept: checked live, the two together gave the same results as the hook alone (36/40,
40/40) and the scenario tests were unchanged (35/36). In long conversations neither reaches 100%:
the remaining misses are a fully English reply to the NDPC fee question and mostly-English replies
to a pharmacy question late in the conversation.

## Update, 4 November 2026: Pidgin after switching back to English

The owner saw replies stay in Pidgin after switching back to English. Two things were checked:

- **The English note on every English message, not only the first after Pidgin** (`english_every_turn`
  in `PidginReply`). Tested live with a conversation staying in English for three messages after each
  Pidgin stretch (`results/reports/pidgin_prompt_experiment_switch_back.md`): the second and third
  English messages were answered in English 16/16 times with and without it. Not adopted (the option
  stays, off), because it made no difference and would tell the model "reply in English" whenever the
  detector misses a Pidgin message.
- **The app's own log** (`local_data/logs/conversations.jsonl`, 251 English messages, 5 answered with
  Pidgin) showed the real causes: the page's language switch set to Pidgin (working as designed), the
  user asking the agent to speak Pidgin ("Yes please do"), and Pidgin messages the detector took for
  English ("na me go own am and na company", "how your side?"), after which the hook asked for an
  English reply.

Fix: `looks_like_pidgin` (`src/logic/language.py`) also recognises Pidgin grammar English does not use
("na" as "is", "hin", "don" before a verb, "e fit", "no fit", "own am", "me go own", "how your side",
a closing "o"). Calibrated before adding: of 270 user messages it changed only the two missed Pidgin
ones, and it flags none of 7,252 lines of English replies.

