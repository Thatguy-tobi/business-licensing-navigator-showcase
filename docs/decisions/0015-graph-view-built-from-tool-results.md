# ADR 0015: Draw the graph behind an answer from the tool results, in code

Status: Accepted
Date: 26 October 2026

## Context

A stretch goal in the brief is to "show the relevant part of the graph to the user as a simple
visual". It matters most for demo scenario 4 ("Why do I need X before Y?") and for the
checklist, where the order is the point.

Fleet is the front end the agent will be tested on, and how it shows anything beyond text is not
known yet (the class on Fleet and AG-UI comes later). The project's own pages are the terminal
chat and the browser test page.

## Decision

- **Built in code, not by the model.** `navigator/services/graph_view.py` turns this turn's graph
  tool results into nodes and arrows. The model never writes the picture, so it can only show
  links the graph has, and it costs no tokens. `Agent.send()` returns it as `graph` beside the
  reply and the tools (`None` when no graph tool found anything).
- **One view per turn, the most specific:** `explain_path` gives the chain; `get_dependencies`
  gives what must come before one step (plus one read query for the links among those earlier
  steps, so CAC -> Tax ID -> inspection shows as a chain, not three parallel boxes);
  `plan_steps` gives the whole plan with each step's status.
- **Three forms of the same view,** so any channel can show it: structured `nodes` and `edges`;
  `mermaid`, a Mermaid flowchart that many Markdown chat windows draw; and `text` for the terminal
  (`chat.py --show-graph`). The test page draws the Mermaid form, under the reply, with every
  arrow's reason and source listed below it.
- **Simple, not complete:** arrows point from what must come first to what needs it. A link
  already implied by a longer route (CAC -> inspection, when CAC -> Tax ID -> inspection is drawn)
  is kept in the data and its reason is listed, but it is not drawn. Either-or steps (business
  name or company) give one arrow. What a step unlocks is left out: the graph's "unlocks" spans
  every state and business type, so it would mostly show steps that do not apply.

## Alternatives considered

- **Ask the model to draw the diagram** (write Mermaid in its reply). Costs tokens on every turn,
  and the model could draw a link the graph does not have.
- **Draw it only in the test page** from the raw tool log. Would not reach Fleet or the terminal.
- **A graph library with physics layout** (vis.js, Cytoscape). More to load, and a layered
  top-to-bottom chart reads as an order, which is what the user needs.

## Evidence

- `tests/test_graph_view.py`: 9 tests (chain order, plan statuses, either-or and implied links,
  dependencies with and without the extra query, quotes in names, the agent returning the view).
  The full suite passes.
- Built from the live AuraDB graph: the zobo plan in Oyo draws 8 steps with 6 arrows (12 links
  before removing duplicates and implied ones); zobo plus an online store in Lagos draws 9 steps
  with 6 arrows.
- Live Haiku runs on the test page: "Why do I need a Tax ID before the NAFDAC inspection?" drew
  the dependencies view; zobo in Ibadan drew the plan after the clarifying questions. The first
  plan render showed "Unsupported markdown: list" in every box, because Mermaid reads a label
  starting "1." as a Markdown list; labels now start "Step 1:".

## Consequences

- When Fleet's display options are known, the adapter picks the form to send: the Mermaid text
  in the reply, or the structured view as its own event.
- The test page loads Mermaid 11.4.1 from a CDN; without internet it shows the text form.
- `get_requirements` returns no links, so a turn that only calls it shows no picture (usually the
  turn that asks the clarifying questions).
