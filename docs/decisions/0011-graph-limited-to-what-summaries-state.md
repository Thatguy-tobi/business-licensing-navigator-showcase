# ADR 0011: The graph may only contain facts the summaries state

Status: Accepted
Date: 24 October 2026

## Context

Parts of the first graph were drawn from the original PDFs and not from the summaries. PCN
Forms F, F/2, C and D, and "the annual licence comes after full registration", were in the graph
but in no summary. That causes three problems:

1. The agent could say "you need Form D" but could not explain or cite it, because vector
   search only reads the summaries.
2. The key experiment compares graph + RAG against vector-only RAG on the same documents. If the
   graph knows facts the documents don't, the graph wins partly because it was given more
   information, which is unfair.
3. The LLM extraction was scored on facts it was never shown.

## Decision

- Every DEPENDS_ON and NEEDS_DOCUMENT relationship must be backed by its requirement's summary:
  the summary must cite the same source section (or its parent or child section). Every REQUIRES
  relationship must be cited somewhere in the summaries.
- `scripts/check_graph.py` fails if this is broken. It was tested with two planted violations;
  both were caught.
- Missing facts were added to the summaries, from the official source and cited, not removed
  from the graph.

## Alternatives considered

- **Let the graph hold extra facts from the PDFs.** Rejected: unfair experiment, uncitable
  answers.
- **Remove the facts from the graph.** Rejected: they are real requirements; the summaries were
  incomplete.

## Consequences

- The graph never knows more than the documents both systems read.
- Improving the summaries also raised the LLM extraction score from 72% to 83% F1 against the
  same answer key (ADR 0005).
- The check matches citations, not meaning; a person still reviews that each relationship says
  what its source says.
