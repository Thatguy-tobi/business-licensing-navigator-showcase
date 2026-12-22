# ADR 0008: Store the summary chunks in a Neo4j vector index, beside the graph

Status: Accepted
Date: 24 October 2026

## Context

RAG needs the summaries cut into chunks, embedded, and stored where they can be searched by
similarity. Each answer must show its document name and section. The key experiment compares
graph + RAG against vector-only RAG on the same documents, so vector search must also work
without the graph.

## Decision

- Cut each summary at its `##` headings: one section is one chunk (72 chunks). The metadata
  block of each summary becomes a "Sources" chunk. Each chunk records its summary, section,
  citations, source ids, official URLs and date read (`scripts/build_vector_store.py`).
- Sections without a citation (mostly "Not stated") still point to their summary's official
  sources and are flagged `cited: false`, so the agent can send users there but never treats
  them as evidence.
- Store the chunks as `(:Chunk)` nodes with a vector index in the **same Neo4j instance** as the
  graph, but **not linked** to graph nodes.
- Search with Cypher 25 `SEARCH` (`navigator/services/vector_search.py`).

## Alternatives considered

- **A separate vector database (Chroma, FAISS, OpenSearch).** Rejected: a second service or a
  local file the agent on Fleet would also need.
- **Fixed-size chunks.** Rejected: section chunks give every chunk a meaningful section name to
  cite, and the summaries share one template.
- **Link chunks to graph nodes.** Rejected for now: the vector-only baseline must not benefit from
  the graph.

## Consequences

- One cloud database holds both the graph and the vectors.
- A similarity score alone cannot detect unanswerable questions (an unanswerable question scored
  0.706, above an answerable Pidgin question at 0.689). The agent must read the results and
  judge whether they answer the question.
