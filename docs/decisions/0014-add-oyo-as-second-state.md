# ADR 0014: Add Oyo as a second state, by hand

Status: Accepted
Date: 25 October 2026
Extends: ADR 0001 (scope), which covered Lagos only

## Context

The brief's first demo scenario is "selling packaged zobo drinks in Ibadan", the capital of Oyo
State, and a second state is one of its stretch goals. ADR 0001 adapted the scenario to Lagos.
Adding Oyo by hand also gives the recipe and a test case for on-demand state research
(ADR 0013).

Most of a plan is national (CAC, the national Tax ID, NAFDAC, PCN, NDPC) and already applied in
every state. Only the state layer was missing for Oyo: business premises registration and the
state tax.

## Decision

- **Same pipeline as Lagos** (ADR 0002, 0003, 0005, 0011): official sources found and checked
  (`sources_oyo.md`), frozen as snapshots, written up as cited summaries, checked by script,
  reviewed by a person, and drawn into the graph by hand.
- **Sources:** S12, S13, S16 and S17 from the Oyo State Ministry of Trade, Industry, Investment and
  Cooperatives; S15, S18 and S19 from the Oyo State Internal Revenue Service (OYIRS); S20 (the
  2025 consolidated revenue schedule) is snapshotted but not used yet.
- **Scanned PDFs:** S13, S17 and S19 are scans. `fetch_sources.py` reads them with RapidOCR
  (local, free), opt-in per source. Each page is read twice at different detection sizes and the
  results merged, because one pass dropped whole lines; sideways pages are turned upright using
  the PDF's /Rotate. The output was checked line by line against the page images.
- **Two summaries:** `docs/07_oyo_business_premises.md` and `docs/08_oyo_state_tax_id.md`.
  Reviewed by the project owner on 25 October 2026.
- **Graph:** state `st_oyo`, regulators for the Ministry of Trade and OYIRS, and four
  requirements: Oyo business premises registration and its annual renewal, a 3-year tax
  clearance certificate, and the S-TIN. Every DEPENDS_ON edge carries the summary's reason. The
  graph is 83 nodes and 188 relationships.
- **No code change for plans:** plans already load only the requirements that apply in the
  chosen state, so an Oyo plan gets Oyo's state steps and no Lagos ones.
- **Agent:** the prompt covers Lagos and Oyo and says which towns are in Oyo (Ibadan, Oyo,
  Ogbomoso, Ibarapa, Oke-Ogun); the premises question and tool hints no longer assume Lagos.

## What Oyo does differently from Lagos

- Business premises registration is run by the **Ministry of Trade**, not the state tax service.
- It needs a **CAC certificate and 3 years' personal income tax clearance** from OYIRS, so both
  come first.
- Fees are set **by class of business and by zone** (Ibadan; Oyo and Ogbomoso; Ibarapa and
  Oke-Ogun); registration fees run from N1,000 to N2,000,000. The sources do not say which class a zobo producer,
  pharmacy or online store is, so the graph holds no fee and the agent quotes the table only as
  a guide.
- Premises registration applies to **all business owners in the State**, with no "operates from
  premises" condition, so online stores get it unconditionally.
- There is no Oyo equivalent of the Lagos corporate Taxpayer ID in the sources. The S-TIN is in
  the graph for questions, but no business type requires it, because the sources do not say who
  must register.

## Alternatives considered

- **Keep Lagos only and adapt the demo** (ADR 0001). Kept the project small, but the brief's demo
  scenario 1 names Ibadan.
- **Build on-demand research first** (ADR 0013). Rejected for now: doing one state by hand first
  shows what the automated job must handle (scans, non-.gov.ng domains, unstated fee classes).
- **Transcribe the scans by hand instead of OCR.** Accurate, but not repeatable by script, and
  the on-demand research will need OCR anyway.

## Evidence

- `check_summaries.py`: all eight summaries, 0 issues. `check_graph.py`: passes every rule.
- Tests: 39 pass, including one that an Oyo plan has Oyo's steps and none of Lagos's.
- Retrieval: 4 Oyo questions added; all four found in the top 3.
- Live Haiku run of zobo in Ibadan (now the `ibadan-zobo` scenario): Oyo's steps in the right
  order, no Lagos steps, both relevant fee rows from the Oyo table, and every citation correct
  but one (a caveat from our summary credited to S12 p.7).

## Consequences

- The agent covers two states; "not covered" now lists Lagos and Oyo.
- Open questions recorded in `data/graph/sketch.yaml`: which fee class applies, who must get an
  S-TIN, and how a new business meets the 3-year tax clearance requirement.
- The Oyo fee table comes from the older (December 2022) procedure; the newer process issues
  fees on a demand notice. Amounts may have changed.
- Oyo's tax service uses websites outside .gov.ng (oyostatebir.com, oyostateirs.com), vouched
  for by its own notices and by the Ministry of Trade. The summary warns users to check the
  site before paying.
