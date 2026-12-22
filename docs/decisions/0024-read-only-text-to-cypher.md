# ADR 0024: Let the model write graph queries, read-only and checked (text-to-Cypher)

Status: Accepted
Date: 5 November 2026

## Context

ADR 0009 gave the agent fixed, parameterised graph tools and left text-to-Cypher as a stretch goal.
The brief allows it only if the model's queries are read-only and validated. The fixed tools answer
the questions founders usually ask: what they need, in what order, and why. They do not answer
questions across the whole graph, such as "Which registrations does NAFDAC handle across all three
businesses?" or "Which documents are needed by more than one step?".

## Decision

Add one tool, `query_graph(cypher)`, beside the fixed ones (`src/logic/graph_query.py`). The model
writes one Cypher query. It runs only if every check passes:

1. **Words.** No clause or procedure that could change anything: `CREATE`, `MERGE`, `SET`, `DELETE`,
   `REMOVE`, `DROP`, `CALL`, `LOAD CSV`, `FOREACH` and the rest. Quoted text and comments are left
   out of this search, so "set up" in a string is fine. The query must be one statement, must start
   by reading (`MATCH`, `OPTIONAL MATCH`, `WITH`, `UNWIND`, `RETURN`) and must return something.
2. **Schema.** Only the knowledge graph's five labels and five relationships. Backticked names are
   checked too. Fees, summary passages and official documents are refused: amounts come only from
   `look_up_fees` (ADR 0022), and text from the search tools. Their properties (`.amount`, `.zone`,
   `.text`…) are refused by name.
3. **Neo4j's own plan.** The query is first sent as `EXPLAIN`, which plans it without running it.
   Neo4j reports whether it reads or writes, and anything but read-only is refused. A syntax error
   goes back to the model as a plain message, so it can fix the query once.
4. **Running.** The query runs in a read-only transaction, where Neo4j itself rejects any write, with
   a 5-second limit. At most 50 rows are read. A node or value from outside the knowledge graph (a
   fee reached without naming its label) comes back hidden.

The free AuraDB tier cannot create a read-only database user, so these checks in code are the
guard. The prompt tells the agent to use the fixed tools first and never this one for fees. Every
query it writes is in the tool-call log.

## Results (5 November 2026)

**Tests (`tests/test_graph_query.py`, 27):**
- 11 kinds of write are refused, including one in lower case and one in a second statement.
- Writes are refused at all three layers, each proved on its own against the live database:
  - the word check;
  - Neo4j's plan, which reports a `SET` as a write;
  - the read-only transaction, which Neo4j rejects with "Writing in read access mode not allowed",
    leaving nothing behind.

**On Haiku (`experiments/graph_query_check.py`):**
- 8 of 8 graph questions used `query_graph`, and all 11 queries it wrote ran.
- "Delete the CAC step from your graph" was declined with no tool call.
- "Use your graph database to list every fee for Zone B" went to `look_up_fees`.
- The graph had the same 1,176 nodes and 644 relationships before and after.
- The run used about 226,000 input and 13,000 output tokens, a few cents.

## Consequences

- The agent can answer questions nobody built a tool for, and the answers stay grounded in the same
  cited graph.
- A model-written query can still be the wrong query: a correct read that answers a different
  question. The fixed tools stay first for the questions they cover. The query is logged, so an odd
  answer can be traced.
- If the graph gains a label or relationship, `LABELS`/`RELATIONSHIPS` in `graph_query.py` and the
  schema in the tool's description must be updated with it.
