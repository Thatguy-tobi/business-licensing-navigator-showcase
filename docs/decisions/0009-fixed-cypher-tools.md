# ADR 0009: Query the graph with fixed, parameterised tools, not text-to-Cypher

Status: Accepted
Date: 24 October 2026

## Context

The agent needs to ask the graph what a business needs, in what order, and why. The brief says
to start with fixed, parameterised graph queries, and that if the model writes its own queries
(text-to-Cypher), they must be read-only and validated.

## Decision

Build fixed tools in `navigator/services/graph.py`, each running fixed Cypher with parameters:

| Tool | Answers |
|---|---|
| `get_requirements` | What does this business need in this state? |
| `get_dependencies` | What must be done before this step, and which documents? |
| `plan_steps` | The ordered checklist, leaving out completed steps |
| `explain_path` | Why does X come before Y? (cited chain of links) |

Conditional steps carry a `when` key in the graph (`is_company`, `collects_personal_data`,
`has_premises`, `pharmacist_owned`). When the answer is unknown, `plan_steps` keeps the step as
"only if", and returns the question for the agent to ask. One plan can cover several business
types (zobo plus an online store). Caveats travel with their step as cited notes, such as the
NAFDAC beverage exemption.

## Alternatives considered

- **Text-to-Cypher.** Rejected for now: the model could write a wrong or harmful query. It stays a
  stretch goal, with a read-only check and fallback to these tools. Added on 5 November 2026 as a
  tool beside these ones, read-only and checked (ADR 0024).
- **Planning inside the prompt.** Rejected: ordering a dependency graph is exact work that code
  does reliably.

## Consequences

- Nothing a user types can change what the database does.
- The tools refuse to guess: an uncovered state, an unknown step id or a backwards "why"
  question returns an explanation, not an invented answer.
- Covered by 14 tool-level tests (`tests/test_tools.py`).
