# ADR 0005: Draw the graph by hand first, then extract it with an LLM and review

Status: Accepted
Date: 24 October 2026

## Context

The brief says: build the knowledge graph with an LLM using structured output, then check it by
hand. It needs at least 30 nodes and 60 relationships, with node types BusinessType,
Requirement, Regulator, RequiredDocument and State. Without a reference, there is no way to
measure how good the LLM's graph is.

## Decision

1. Draw the graph by hand first (`data/graph/sketch.yaml`), with a citation on every
   relationship. This is the **answer key**.
2. Extract a graph from the six summaries with an LLM (`scripts/extract_graph.py`). The model
   gets the node types and the catalogue of known ids, and returns relationships in a fixed
   schema, each with a citation and a short quote. It may propose new nodes with a `new_` id.
3. Score the extraction against the answer key (`scripts/compare_graphs.py`): precision, recall,
   and whether every citation exists.
4. Review every difference by hand: accept real findings, reject errors, and fix summaries whose
   wording misled the model.

## Results

| Run | Precision | Recall | F1 | Invalid citations |
|---|---|---|---|---|
| Haiku 5.5, original summaries | 63% | 51% | 56% | 0 |
| Sonnet 5.5, original summaries | 77% | 74% | 76% | 0 |
| Sonnet 5.5, improved summaries (scored against the final graph) | 85% | 80% | 83% | 0 |

The models proposed genuine additions (NYSC completion, the premises licence's dependency on full
registration, ten documents), which were accepted. Both models misread the same sentence about
the pharmacist's internship, which led to rewriting it. Details: `data/graph/model_comparison.md`.

## Alternatives considered

- **LLM extraction only, then review.** Rejected: no way to measure the LLM's accuracy.
- **Haiku 5.5 as the extraction model.** Rejected: F1 56% against Sonnet's 76%, for a cost
  difference of about 20 cents.
- **Let the model name nodes freely.** Rejected: "CAC reg" and "CAC business name registration"
  could not be matched automatically. Schema-guided extraction makes the comparison fair.

## Consequences

- Final graph: 72 nodes and 145 relationships, all cited; validated by `scripts/check_graph.py`
  and loaded into Neo4j by `scripts/load_graph.py`.
- Each score comes from a single run; the final report should average several runs.
- Giving the model the catalogue of ids makes the task relationship extraction, not open entity
  discovery. The README must say so.
