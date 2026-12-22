# ADR 0016: Reuse graph query answers instead of asking the database again

Status: Accepted
Date: 26 October 2026

## Context

A reply on the test page took 16.8 seconds. Timing each part showed the graph tools were slow
for a reason in our own code: every query is a round trip to AuraDB (hosted on Google Cloud,
apparently in Belgium), costing 0.4-0.6 s from Nigeria, and the tools repeat queries. One
`get_requirements` made 13 round trips (it builds the plan twice and re-reads the list of states
each time), so it took 7-10 s. The project owner's condition: the graph tools must not change
in any way that affects quality.

## Decision

- `navigator/services/graph.py` keeps each query's answer for `CACHE_SECONDS` (600) and reuses it
  when the same fixed query runs with the same parameters. Nothing else changes: the same Cypher,
  the same tool logic, the same results.
- This is safe because every query is read-only and the graph changes only when
  `scripts/load_graph.py` reloads it. After a reload, a running agent may use answers up to 10
  minutes old; restarting it or calling `graph.clear_cache()` shows the new graph at once.
- `vector_search` is not cached: its query is a new embedding of each question.

## Evidence

- Before the change, 439 tool outputs were recorded over every business type and combination,
  Lagos, Oyo and an uncovered state, five profiles, completed steps, every requirement's
  dependencies, links and chain, and every real chain both ways. After the change all 439 were
  identical, on a cold run and on a warm one.
- `get_requirements` (pharmacy, Lagos): 7.0 s before; 2.1 s on a first call, 5 ms on a repeat.
  `get_dependencies`: 2.4 s first, under 1 ms repeated.
- `tests/test_graph_cache.py`: one database call per distinct query, separate entries for
  different parameters, expiry and clearing. Full suite: 55 pass (37 s, down from over 90 s).

## Alternatives considered

- **Rewrite the tools to make fewer queries** (one query for the whole plan). Faster on a first
  call, but it changes the tools' code paths, and with them the risk of a different answer. The
  cache leaves every line of tool logic as it was.
- **Load the whole graph into memory at start-up.** Fastest, but it replaces the fixed Cypher of
  ADR 0009 with Python lookups, a much bigger change to prove equal.
- **Do nothing and rely on hosting near the database.** On AgentCore in an AWS region, AuraDB on
  Google Cloud is still another cloud and possibly another continent away, so repeated round
  trips would still add up.

## Consequences

- Each running agent process warms its own cache; the first graph call of a fresh process still
  pays the round trips (about 2 s for `get_requirements` from Nigeria, less from a data centre).
- Prompt caching on Bedrock and the hosting region are separate decisions, not covered here.
