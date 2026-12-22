# Key experiment: what the graph changed

Two iterations. Iteration 1 found three faults in how the graph version reported what the graph
knows. Iteration 2 fixed them and ran everything again; see "Iteration 2" at the end. Unless a
section says otherwise, it describes iteration 1.

Vector-only RAG against graph + RAG, 15 questions (5 lookups, 5 multi-step, 5 progress), 2 runs
per question, on Sonnet 5.5 and Haiku 5.5: 120 answers in total. Each answer was graded twice by
a judge (Sonnet 5.5) that did not know which version wrote it, against an answer key written from
the summaries. Full answers, keys and every judging:
`baseline_comparison_claude-sonnet-5-5.md` and `baseline_comparison_claude-haiku-5-5.md`.
Script: `scripts/run_baseline_comparison.py`. Questions and keys: `baseline_questions.json`.

## Setup

Both versions are the same Strands agent with the same model, prompt and documents. The only
difference is the tools: vector-only has `vector_search`; graph + RAG also has `get_requirements`,
`get_dependencies`, `plan_steps` and `explain_path`. Each question gives the business details
needed to answer in one reply, so clarifying questions are not part of this test.

## Headline numbers

| Model | Version | Correctness (0-2) | Fully correct | Citations (0-2) | Unsupported claims per answer | Tool calls | Input tokens |
|---|---|---|---|---|---|---|---|
| Sonnet 5.5 | vector-only | 1.72 | 21/30 | 1.93 | 0.47 | 3.5 | 19,610 |
| Sonnet 5.5 | graph + RAG | 1.75 | 22/30 | 1.67 | 1.22 | 2.4 | 12,986 |
| Haiku 5.5 | vector-only | 1.80 | 23/30 | 1.92 | 0.48 | 4.8 | 21,661 |
| Haiku 5.5 | graph + RAG | 1.70 | 20/30 | 1.78 | 1.07 | 4.0 | 19,502 |

On overall correctness there is no real difference: the gaps (+0.03 on Sonnet, -0.10 on Haiku) are
smaller than the run-to-run variation. Citation quality and unsupported claims are worse with the
graph. The totals hide two opposite effects, described below.

## Where the graph helped

**It never forgot a required step.** Vector-only answers left out a registration the user needed
in 12 of 60 answers (7 on Sonnet, 5 on Haiku); graph + RAG in 1 of 60. What was missed was always
a step from a *different* summary than the one the question was about:
- the Lagos business premises registration for a pharmacy (M2, P3), found in the LIRS summary;
- NDPC registration for a pharmacy that keeps patient records (M2, P3);
- the Lagos corporate Taxpayer ID for an online store company (M3, P5): vector-only answers
  called it "optional" or "check whether you need it".

Vector search returns the chunks closest to the question, so it finds what the question is about,
not everything else the business needs. `plan_steps` walks the REQUIRES and DEPENDS_ON edges and
returns every step for the profile, so the answer starts from a complete list.

**Order was never wrong in either version** (judge: 100% of answers with a required order). The
automatic check found vector-only answers mentioning steps out of order in 2 of 12 Sonnet and 2
of 12 Haiku answers; graph + RAG in 0 of 12 and 1 of 12.

**It used fewer tool calls and fewer tokens:** about a third fewer input tokens on Sonnet (12,986
against 19,610), because one `plan_steps` call replaces several searches. Answers came back a few
seconds faster on Sonnet; on Haiku the difference was small.

## Where it made no difference

**Lookups.** Both versions scored 2.00 on all five lookup questions on both models (fees, floor
size, timeline, an unknown fee). A fee or timeline lives in one chunk; one `vector_search` finds it,
and the graph has nothing to add. The graph version still used `vector_search` for these.

## Where the graph made answers worse

**1. "No stated prerequisite" became "can be done now, in parallel".** In 25 of 60 graph answers
(15 Sonnet, 10 Haiku), against 1 of 60 vector-only, the judge flagged a claim that a step has no
prerequisites or can run alongside the others. Almost all were the Lagos business premises
registration or NDPC registration. Their summaries say what must come first is "not stated". The
graph has no DEPENDS_ON edge for them, so `plan_steps` marks them ready at once, and the model
reads a missing edge as "no prerequisite". The graph cannot tell "the source says nothing comes
first" apart from "the source does not say".

**2. The plan answered "what" and the model stopped there.** In 14 of 60 graph answers, against 7
of 60 vector-only, a fee, document list or reason the key asked for was missing. Examples: the
premises fee in M1, the NDPC fee in M3 and P5 (twice the answer even said the fee was not in the
sources), and the reason in M5, "why must the Tax ID come first?". The DEPENDS_ON edge carries a
citation but not the reason itself, so `explain_path` returns "S4 p.2" without the sentence about
the NAFDAC portal. Some answers then said the sources give no reason, when they do.

**3. "The graph" or "the plan" was cited as a source.** 16 of 60 graph answers mention "the graph",
"the plan" or "the checklist" in the text, and 9 had it flagged as a citation fault. The user has no
way to check a graph. Tool results carry S-codes (S4 p.2) without the summary and section, and a
few answers attached a correct fact to the wrong summary.

## What this means

- The graph does what it was built for: complete and ordered lists of steps. That shows up in
  completeness (12 missed steps against 1), not in the overall correctness score, because the
  graph version gives back those points through the three faults above.
- The three faults are fixable without touching the question set:
  1. mark requirements whose summary says prerequisites are "not stated", and make the tools say
     "the sources do not say what must come first" instead of "ready now";
  2. store the reason (the summary's sentence) on each DEPENDS_ON edge, so `explain_path` can give
     it, and tell the model to use `vector_search` for fees and documents after `plan_steps`;
  3. return the summary name and section with every graph citation, and tell the model never to
     cite "the graph" or "the plan".
  Any re-run after these fixes must be reported as a second iteration, because the questions
  have now been seen.
- The document set is small (six summaries, about 4,600 words). With so little text, vector search
  can reach most of it in a few searches. A larger corpus with more regulators would likely widen
  the completeness gap.

## Limits of this experiment

- One graph gap was found while writing the answer key and fixed before the run: the Lagos
  corporate Taxpayer ID applied only to pharmacy companies, though the Tax ID summary says every
  Lagos company creates one (S9). Online stores and drinks producers registered as companies now
  get it too.
- The answer keys were written with Claude's help from the summaries and should be checked by a
  person.
- The judge is a Claude model and so is the agent; the judge was blind to the version, but may
  share the agent's blind spots. The two judgings gave the same correctness score for 58 of 60
  Sonnet answers and 56 of 60 Haiku answers.
- Two runs per question per model; small differences in the averages are within noise.

## Iteration 2: after fixing the three faults

The questions had been seen when these fixes were made, so this is a second iteration, not a
fresh test. The fixes are general; none of them mentions a question:

1. **Unstated prerequisites.** Requirements whose summary says what comes first is "not stated"
   (Lagos business premises, NDPC, the director's Lagos Taxpayer ID, NYSC) carry
   `prerequisites_stated: false`. `plan_steps` marks them `order_not_stated` instead of `ready`,
   with a note telling the agent not to say they can be done now or in parallel. Starting points
   (CAC, provisional registration) carry `prerequisites_stated: true`. `scripts/check_graph.py`
   now fails if a requirement without DEPENDS_ON edges has neither.
2. **Reasons on DEPENDS_ON edges.** All 22 DEPENDS_ON edges carry the summary's reason, e.g. "The
   NAFDAC portal asks you to validate your Tax ID before the application for the facility
   inspection can be saved." `plan_steps` lists what must come first and why for every step;
   `explain_path` and `get_dependencies` return the reason. The graph check fails on an edge with no reason.
3. **Citations.** Every graph result carries a `cite` field with the summary's title and the
   official source, e.g. "NAFDAC registration for packaged food and drinks (summary); S4 p.2:
   NAFDAC, Guidelines for production inspection...". The prompt's graph bullet says to cite that
   and never "the graph" or "the plan", and to use `vector_search` for fees, documents and
   timelines after the graph gives the steps. The vector-only prompt is unchanged, character for
   character.

Both versions were run again: same questions, same judge, 2 runs per model. Results:
`baseline_comparison_claude-*-5-5_it2.md`. Failure counts: `scripts/count_baseline_failures.py`.

| Model | Version | Iteration | Correctness (0-2) | Fully correct | Citations (0-2) | Unsupported claims per answer | Input tokens |
|---|---|---|---|---|---|---|---|
| Sonnet 5.5 | vector-only | 1 | 1.72 | 21/30 | 1.93 | 0.47 | 19,610 |
| Sonnet 5.5 | vector-only | 2 | 1.70 | 20/30 | 1.97 | 0.32 | 18,031 |
| Sonnet 5.5 | graph + RAG | 1 | 1.75 | 22/30 | 1.67 | 1.22 | 12,986 |
| Sonnet 5.5 | graph + RAG | 2 | 1.75 | 22/30 | **1.85** | **0.42** | 13,483 |
| Haiku 5.5 | vector-only | 1 | 1.80 | 23/30 | 1.92 | 0.48 | 21,661 |
| Haiku 5.5 | vector-only | 2 | 1.87 | 26/30 | 1.90 | 0.50 | 21,082 |
| Haiku 5.5 | graph + RAG | 1 | 1.70 | 20/30 | 1.78 | 1.07 | 19,502 |
| Haiku 5.5 | graph + RAG | 2 | 1.83 | 24/30 | **1.95** | **0.52** | 21,924 |

The vector-only rows show how much the scores move between iterations with nothing changed: up to
0.07 in correctness and 3 fully correct answers.

Failure patterns, answers out of 60 (Sonnet and Haiku together):

| Pattern | Vector-only, it. 1 | Graph, it. 1 | Vector-only, it. 2 | Graph, it. 2 |
|---|---|---|---|---|
| Missed a required step | 12 | 1 | 11 | 0 |
| Claimed steps can run in parallel / have no prerequisites | 1 | 25 | 1 | 0 |
| Named "the graph" or "the plan" in the answer | 0 | 16 | 0 | 2 |
| Cited the graph / plan as a source (judge) | 0 | 9 | 0 | 2 |
| Said a fact was not in the sources when it was | 1 | 5 | 0 | 2 |
| Left out a fee, document list or reason the key asks for | 7 | 14 | 7 | 11 |

What changed:
- **Fault 1 is gone:** parallel / no-prerequisite claims fell from 25 to 0.
- **Fault 3 is mostly gone:** "the graph" or "the plan" now appears in 2 answers, down from 16. The
  graph version's citation score rose from 1.67 to 1.85 on Sonnet and from 1.78 to 1.95 on Haiku,
  level with vector-only (1.97 and 1.90).
- **Unsupported claims are now the same for both versions:** 0.42 against 0.32 per answer on
  Sonnet, 0.52 against 0.50 on Haiku.
- **The graph still never missed a required step** (0 of 60, against 11 of 60 for vector-only).
  The two graph answers the counter flags left out a detail (how the director's Lagos Taxpayer ID
  is created), not a step.
- **Correctness is still level:** 1.75 against 1.70 on Sonnet, 1.83 against 1.87 on Haiku, both
  within the run-to-run variation.

What still costs the graph version points:
- **Fault 2 is only partly fixed.** Missing fees, documents or reasons fell from 14 to 11 answers,
  but are still more than vector-only's 7. The reasons now reach the answers: no graph answer to
  M5 ("why the Tax ID first?") missed the portal rule on Sonnet. But Sonnet often stops after one
  `plan_steps` call (M1 and P2, both runs) without looking up the premises fee, the NAFDAC
  documents or how product registration ends, despite the instruction in the plan.
- **A graph gap that iteration 2 exposed.** One pharmacy document was linked to the wrong step, so
  plans placed it late. This lost points in two questions on both models. The fix is not applied
  here, so as not to tune further against these questions.
- **One misread note:** a Haiku answer to M5 applied "order not stated" for the director's Lagos
  Taxpayer ID to its link with the corporate Taxpayer ID, which the graph does state.

## Conclusion

On these six summaries, the graph's value is **completeness and order**, not overall correctness:
graph answers almost never left out a required registration (1 of 120 across both iterations, against
23 of 120 for vector-only), and vector-only answers missed steps whenever a step lived in a
different summary from the one the question was about. On single-fact lookups the graph adds
nothing. Iteration 1 showed that a graph can mislead as well as help: a missing edge was read as
"no prerequisite", and citations pointed at the graph instead of the sources. Once the graph
recorded what the sources leave unsaid, carried the reasons for its edges, and cited the
summaries, those faults disappeared. Its remaining weakness is behavioural: with a complete plan
in hand, the model is tempted to stop before looking up the details.
