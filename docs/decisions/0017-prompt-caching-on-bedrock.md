# ADR 0017: Prompt caching for the agent's model calls

Status: Accepted
Date: 26 October 2026

## Context

Every user message needs at least two model calls (one to choose a tool, one to answer), and
each call re-sends the same start: the tool list and the system prompt, about 5,000 tokens,
followed by the conversation so far. The second call re-sends everything the first call read.
Claude Haiku 5.5 can cache any prompt prefix of 512 tokens or more, on Bedrock as on the
Anthropic API. The project owner's conditions: no change in answer quality, the English/Pidgin
switching must keep working, and thinking effort must not be lowered.

## Decision

- `navigator/models.py` passes `cache_config=CacheConfig(strategy="auto", tools_ttl=True)` to both
  the Bedrock and the Anthropic API model. Strands then marks three cache points: after the tool
  list, after the system prompt, and after the latest message. Entries last 5 minutes.
- Thinking (adaptive) and effort (medium for the agent) are unchanged; a test checks both.
- `Agent.usage` adds cached tokens back into `input_tokens`, so it still means the whole prompt the
  model read (comparable with earlier reports), and reports `cache_read_tokens` and
  `cache_write_tokens` separately. The test page shows how much came from the cache.

## Why it cannot change answers

The model reads exactly the same text whether a part is cached or not; caching only lets Bedrock
reuse work it has already done on an identical beginning. A cache entry matches only identical
text. When the user switches to Pidgin, the Pidgin hook adds its reminder to the system prompt,
the system prompt no longer matches the cached English one, and that part is read in full,
exactly as without caching. The tool list (which comes first) is still reused.

## Evidence

- The same four-message conversation (English, Pidgin, English, Pidgin), before and after:

  | | Prompt tokens | From cache | Written to cache | Uncached | Replies in the right language |
  |---|---|---|---|---|---|
  | Before | 110,268 | 0 | 0 | 110,268 | 3 of 4 |
  | After | about 101,000 | 68,548 | 32,451 | 24 | 4 of 4 |

  At about 0.1 times the input price for a cache read and 1.25 times for a write, the input cost
  of that conversation fell by roughly 55-60%. One run each is not enough to measure a speed
  change: the "before" run lost 40 s to a DNS failure on this machine, and per-message times
  otherwise varied with answer length in both runs.
- The six Pidgin questions of the evaluation set, with caching: 6 of 6 pass the facts and citation
  checks (`rag_eval_report_claude-haiku-5-5_prompt_caching_pidgin.md`).
- `tests/test_agent_resilience.py` checks the cache points in both providers' requests and that
  thinking and effort are unchanged. Full suite: 55 pass.

## Found along the way (not caused by caching)

Haiku sometimes answers a Pidgin question in English even with the Pidgin reminder: 1 of 6 in
this run, 1 of 6 in the second Step 10 run, and once in the "before" conversation, all without
or regardless of caching. The evaluation checks facts and citations but not the reply's language,
so it never flagged this. Fixing it is a separate decision.

## Alternatives considered

- **Mark cache points by hand.** The same effect with more code; Strands' automatic placement is
  maintained with the library.
- **A 1-hour cache.** Writes cost twice the input price instead of 1.25 times; worth it only when
  messages in a conversation are more than 5 minutes apart, which is not the usual chat pattern.
- **Move the Pidgin reminder out of the system prompt** so a language switch keeps the system
  cache. Rejected: it would change how the reminder reaches the model, and the Pidgin results were
  measured with it where it is.
