# ADR 0006: Store the graph in Neo4j AuraDB Free

Status: Accepted
Date: 24 October 2026

## Context

The graph must be stored somewhere the agent's tools can query, and the brief asks that it can
be shown and queried. The agent will run on Fleet, not only on a laptop.

## Decision

Use **Neo4j AuraDB Free**, a hosted graph database queried with Cypher. Connection details live
in `.env` (ignored by git). `scripts/load_graph.py` loads `data/graph/graph.json` repeatably:
it merges on ids, removes anything no longer in the file, and checks every count.

## Alternatives considered

- **NetworkX in Python.** Rejected: no built-in visual browser, and the graph would live in one
  process instead of a shared database.
- **A paid or self-hosted Neo4j.** Rejected: unnecessary for 72 nodes.

## Consequences

- The graph can be shown visually in the Aura console during the demo.
- On this Windows machine, Neo4j's default certificate check fails because Windows lacks the
  root certificate AuraDB's chain uses. `navigator/services/neo4j_client.py` checks against certifi's
  trusted roots instead; the connection stays encrypted and verified.
- AuraDB Free pauses when unused. Check that the instance is running before any demo.
