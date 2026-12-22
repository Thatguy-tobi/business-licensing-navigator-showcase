# ADR 0022: Search the official documents, but take amounts only from checked records

Status: Accepted
Date: 4 November 2026

## Context

The agent answered from 8 short summaries (95 chunks) written from 20 official sources and checked
against their pages (step 2), plus the dependency graph built from them. The summaries leave detail
out: what a PCN inspection involves, the staff health rules, how to replace a lost e-TCC. And they
held only a few amounts: the Oyo fee table has about 60 business classes across 3 zones, and the
summary quoted two of them.

The Navigator is precision-critical. A fee read as 10,000 instead of 100,000 breaks someone's
budget, and similarity search is weakest exactly there: the Zone A, B and C rows of a fee table
embed almost identically.

Options considered:

1. **Official documents only.** No layer is checked by a person, so an amount is only as good as the
   passage search happened to rank first. The graph (what comes first, and why) is built from the
   summaries and would go too. Conflicts between documents (S4 and S5 list different staff tests)
   reach the model on every question instead of being recorded once.
2. **Much larger summaries.** Every summary fact is checked against its page and reviewed by a
   person, so 5 times the size is 5 times the checking for each source change. A summary as long
   as its document is still a paraphrase, with the risk that brings. Long, many-topic chunks also
   rank worse for short questions ("how much", "which form").
3. **Layers (chosen).** The summaries and graph first. The full official documents for detail,
   reached by following a summary's citation. Amounts only from checked records, enforced in code.

## Decision

- **Documents.** The 20 sources are read into Markdown (pdfplumber, RapidOCR for scans, tables
  joined across pages), checked for completeness against the originals, and cut into 447 section
  chunks. They are stored as `(:SourceChunk)` nodes with both embeddings. Two tools reach them:
  - `read_official_source(source, page or section)` follows a summary citation such as
    `[S7 p.8, 3.2]`, by exact lookup.
  - `search_official_documents` is the last resort.

  Every passage carries `checked: false`.
- **A checked fees table.**
  - `knowledge/fees/fees.csv` holds one row per amount, copied from table cells or source text
    and never typed.
  - Step 10 checks each row: its amount and quote must be on the cited page, read by a second
    library. Sense rules flag:
    - a renewal above its registration;
    - one zone more than 10 times another;
    - an amount that changed since the last run.
  - Checked rows become `(:Fee)` nodes linked to their `(:Requirement)`. `look_up_fees` returns
    them by exact lookup.
  - Flagged rows are never loaded until a person accepts them in `knowledge/fees/reviewed.csv`.
- **The answer check.** Every currency amount in a reply must appear, as the same value, in the
  conversation's tool results or the user's own message. While the reply streams, a sentence with
  an amount is held back until it passes. A failing sentence is replaced with "I couldn't confirm
  this amount…" and logged as `amount_check`. It is a text comparison in code: no model call.
- **The prompt.**
  - For amounts, use `look_up_fees` first, then the summaries.
  - Never state an amount from an official passage as fact.
  - When no fee row names the user's business, do not pick the closest class: give the rows that
    could apply and say the regulator decides.

## Results (4 November 2026, Haiku 5.5)

**Fees table:** 458 rows, 456 checked and loaded. The 2 flagged rows are a renewal above its
registration (S12 rows 37 and 59), which look like typos in the source. On 4 November the owner
compared them with the signed scan of the same December 2022 procedure ("Updated procedures for
registration of business premises", 13 scanned pages). It prints the same values, and the rest of
its fee table matches S12 row for row. Decision: **keep both rows out**. For those two businesses,
the agent says the amount is not in the checked records and points the user to the Ministry.

**Search:**

| Check | Result |
|---|---|
| Summary search, existing 24 answerable questions | hit@3 24/24, unchanged |
| Document search, 22 detail questions | hit@1 22/22 |

The questions were written after reading the section titles, so 22/22 overstates real-world recall.

**Detail answers:** 15 of 22 detail questions reached the official documents. The other 7 were
answered from the summaries.

**Fee questions:** look_up_fees was used for 5/5, and 5/5 replies had the expected amounts.
Before the fees table, the agent said S12 had no supermarket row. Now it gives the Zone B row,
₦50,000.

**Amount audit:** 18 amounts appeared across 27 replies. Every one is in the checked fees or the
summaries, and the answer check replaced no sentence in that run. One reply quoted ₦1,000 for
replacing a lost e-TCC from the LIRS FAQ, flagged as unchecked as the prompt asks. That value
happens to match a checked Lagos fee, so the audit counted it as sourced. The audit compares
values, not meaning.

**Answer set:** 27/27, including 6/6 in Pidgin.

**Scenarios:**
- Step 5: 34/36.
- After step 6: 35/36. The failure was the Ibadan zobo fee turn, where the agent picked
  "small-scale manufacturing" (₦250,000) as the closest class instead of also giving the
  artisans row (₦2,000).
- That rule is now in the prompt and in the tool's result. In 6 reruns, 4 passed. One of the
  failures exposed a bug, now fixed: amounts looked up in an earlier turn were treated as
  unconfirmed.
- Final run with all fixes: 35/36. The one failure is the long-standing turn where the agent
  explains the Tax ID-before-inspection order without calling `explain_path`.

**Cost:** about 4.5 million input and 0.15 million output tokens across all runs, under 55 cents at
list prices (most input was cached, so the real cost is lower).

## Consequences

- **More tool calls on detail questions.** The food-handler question took 4 calls instead of 1.
- **Two vector indexes to rebuild** when the embedding model changes (steps 7 and 9).
- **Stale fees.** The Oyo fees are from the December 2022 procedure. Every reply says to confirm
  with the Ministry, and S13 says fees now come on a demand notice.
- **The model can still choose badly.** It can stop at the cited page, or call one class the
  closest. The code guards stop wrong *numbers*, not a wrong *choice* of row. So "which class am I"
  stays the regulator's call, and the agent says so.
- **At larger scale:** read every number twice with different methods, and send any amount that
  changes between document versions to a person before release. The fees table is the first part
  of this.
