# ADR 0003: Draft summaries with AI, then verify them with scripts and a person

Status: Accepted (human review still to be completed)
Date: 23 October 2026

## Context

The brief asks for sources summarised in our own words. Writing six summaries by hand from long
government PDFs would take days, and hand-written summaries can still contain wrong numbers.
These summaries are the knowledge base for both the vector store and the graph, so errors in
them become errors in the agent.

## Decision

- Draft the summaries with AI assistance **from the saved snapshots**, never from memory.
- Use one template for every summary: what it is, who needs it, what must be done first,
  documents needed, steps, fees, timeline, where to apply, watch out.
- Put a citation on every fact, e.g. `[S7 p.2, 2.0]` (source, page, section). When a source is
  silent, write "Not stated" instead of guessing.
- Verify with `scripts/check_summaries.py`: every number in a summary must appear on the exact
  page it cites. The checker was tested by planting two wrong numbers; both were caught.
- A person reviews the facts the checker cannot verify (anything that is not a number).
- State openly in the README how the summaries were produced.

## Alternatives considered

- **Write all summaries by hand.** Rejected: too slow for the timeline, and still unchecked.
- **Use AI summaries without checks.** Rejected: an unnoticed wrong fee would break the brief's
  "no guessing" rule.

## Consequences

- Six summaries in `docs/`, 0 checker issues.
- The checker only verifies numbers. Statements such as "beverages are exempt from the small
  scale route" need the human review, which has not yet been done.
- When the LLM extraction (ADR 0005) exposed unclear wording, three summaries were improved;
  the checker was re-run each time.
