# ADR 0001: Cover three business types in Lagos

Status: Accepted. The state scope was extended to Oyo by ADR 0014.
Date: 23 October 2026

## Context

The brief asks for 2 to 3 business types and their requirements in a state. Its first demo
scenario is packaged zobo drinks in Ibadan (Oyo State), but it allows the wording to be adapted.
The business types should exercise different parts of the system, so that the comparison
between the graph and vector-only retrieval has something to show.

## Decision

Cover three business types in **Lagos State**:

| Business type | What it tests |
|---|---|
| Packaged food and drinks (zobo) | Product regulation (NAFDAC); brief's demo scenario 1 |
| Online store | Data protection (NDPC); brief's demo scenario 5 |
| Retail (community) pharmacy | Professional licensing (PCN): the longest chain of steps |

## Alternatives considered

- **Oyo State (Ibadan), as in the brief's example.** Rejected: Lagos State agencies publish more
  information online, and most online sellers and small food brands are in Lagos. Oyo remains
  the stretch goal "cover a second state".
- **Cosmetics instead of pharmacy.** Rejected: cosmetics are also NAFDAC-regulated, so they would
  add few new regulators.
- **Restaurant instead of pharmacy.** Rejected: mostly local government permits, which have little
  official information online.

## Consequences

- The pharmacy chain is seven steps deep (provisional registration to premises licence), where
  a graph should beat vector search most clearly.
- Demo scenario 1 is reworded from Ibadan to Lagos.
- Lagos local government permits (trade licence, health permit) have no official online source;
  they are left out and the agent says so (demo scenario 6).
