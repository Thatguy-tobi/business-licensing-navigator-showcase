# ADR 0013: Research a new state on demand, once, and share it

Status: Proposed (to build after Oyo is added by hand)
Date: 25 October 2026

## Context

The navigator covers Lagos, and Oyo is being added by hand (`sources_oyo.md`). Nigeria has 36
states and the FCT. A user whose state is not covered today gets "not covered" and a pointer to
the regulator.

Most of a plan is national (CAC, the national Tax ID, NAFDAC, PCN, NDPC) and already applies in
every state. Only a thin state layer differs: business premises registration and the state tax
ID. Adding Oyo by hand showed what that layer takes: find official sources, snapshot them (with
OCR for scanned PDFs), write a cited summary, check it, and add state nodes to the graph.

Two models measured on this project suit two different jobs:
- extracting a graph from summaries: Sonnet 5.5 scored F1 76%, Haiku 5.5 56%
  (`data/graph/model_comparison.md`);
- answering users: Haiku matched Sonnet at about one fifteenth of the cost (ADR 0012).

## Decision (proposed)

1. **State picker.** After sign-in, the front end shows all 37 states, each marked "ready" or
   "not yet available". The user picks from the list; there is no free-text box, so typos and
   instructions typed into the box cannot start a job. The last state used is remembered, and a
   business can choose more than one.
2. **One research job per state.** Picking a state that is not ready starts a research job, unless
   one is already running or waiting for review; then the user joins it ("Kano is being
   prepared"). Every user who asked is notified when it is ready.
3. **Research uses Sonnet, conversations use Haiku.** A new `research` purpose in
   `navigator/models.py` (its own `BEDROCK_RESEARCH_MODEL` line in `.env`, set to Sonnet) runs the
   one-off job. Chat stays on Haiku. Each state is researched at most once, then shared by all.
4. **The job repeats the manual Oyo steps, limited to the state layer:**
   find sources on an allowlist of official domains, snapshot them with `fetch_sources.py`
   (including OCR), draft the cited summary, run `check_summaries.py`, extract the state's graph
   nodes and edges with citations, run `check_graph.py`. Fetched pages are data, never
   instructions.
5. **Nothing reaches users unchecked.** Results are stored with `reviewed: false` on the summary,
   its chunks and its graph nodes. How users see them before review is open question 1.
6. **Honest failure.** If no official source states the rules, the job ends with that result:
   users are told the state's rules could not be found online and are offered a human adviser.
7. **Refresh.** States are re-checked on a schedule (the maintenance idea): Haiku compares the
   live pages with the saved snapshots, and only a changed source triggers a Sonnet re-run and a
   new review.

## Alternatives considered

- **Research on every question, live.** Rejected: slow, costly, and every answer would rest on an
  unreviewed page.
- **Haiku for research too.** Rejected for extraction quality (F1 56% against 76%); research runs
  only once per state, so Sonnet's cost is small.
- **Free-text state box.** Rejected: typos, duplicate jobs, and a path for injected instructions.
- **Add all 37 states by hand now.** Not rejected outright, but slow; on demand spends effort only
  where users ask.

## Open questions

1. **Show before review, or wait?** Option A: answers appear only after a person approves the new
   summary (safest, matches "no guessing", but users may wait a day or more). Option B: answers
   appear at once, labelled "from official websites read today, not yet reviewed", and the label
   goes when a reviewer approves (faster, still honest). Leaning towards B.
2. **Who reviews, and how?** A review screen in the front end, an email to an admin, or a pull
   request with the new summary? Who is allowed to approve?
3. **Domain allowlist.** `*.gov.ng` alone is not enough: the Oyo tax service also uses
   oyostateirs.com and oyostatebir.com, vouched for only by its own notices. How is a non-.gov.ng
   domain approved: per state by a reviewer, or only when an official .gov.ng page links to it?
4. **Search provider.** Which web search API (or a model provider's web search tool), and is it
   available through Bedrock?
5. **Where the job runs.** A background worker on AWS (for example a queue and a container task),
   since a job takes minutes. How are notifications sent: email, in app, or both?
6. **Limits.** Research jobs per account per day, a monthly spending cap, and what happens when
   it is reached.
7. **Refresh interval** for the maintenance check: monthly, quarterly?
8. **Local government permits.** Out of scope as for Lagos and Oyo, or attempted where a state
   publishes them?
9. **Summaries written by a model.** The Lagos and Oyo summaries are written by Claude from the
   snapshots and checked by scripts and a person (ADR 0003). On-demand research drafts them
   automatically; the review step is what keeps that within ADR 0003.

## Consequences

- Cost: one Sonnet research run per state (well under a dollar each, at most 37), plus Haiku for
  all chat and refresh checks.
- New parts to build: the research tool and job queue, the `reviewed` flag through summaries,
  chunks and graph, the review screen, notifications, and accounts.
- Code already in place: provider selection by purpose (`navigator/models.py`), snapshots with OCR
  (`scripts/fetch_sources.py`), summary and graph checks, state-aware plans (plans already load
  only requirements that apply in the chosen state).
- Doing Oyo by hand first gives the recipe and a test case: an automated Oyo run can be compared
  with the hand-made one.
