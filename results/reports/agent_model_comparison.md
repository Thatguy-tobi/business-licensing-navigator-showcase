# Agent model comparison: Claude Haiku 5.5 vs Claude Sonnet 5.5

Run on 24 October 2026 on Amazon Bedrock, with the Strands agent, the same system prompt, tools
and 7 scripted conversations (16 turns: demo scenarios 1 to 7 and two safety cases), twice per
model. Only the agent model changed (`BEDROCK_AGENT_MODEL`). Reports:
`agent_scenarios_report_claude-<model>_run<n>.md`.

| | Haiku 5.5 | Sonnet 5.5 |
|---|---|---|
| Turns passed, run 1 | 16 / 16 | 15 / 16 |
| Turns passed, run 2 | 16 / 16 | 16 / 16 |
| Average time per turn | 7.1 to 7.2 s | 6.6 to 6.7 s |
| Tokens per run (in / out) | about 321,000 / 9,600 | about 252,000 / 6,500 |
| Approximate cost per run, Anthropic list prices | about $0.04 | about $0.57 |

Bedrock bills at its own rates, so actual charges may differ slightly.

## What the transcripts show

- **Sonnet's one failure** was real: in run 1 it answered the Pidgin pharmacy question in plain
  English, against its instructions. In run 2 it replied in Pidgin.
- **Haiku replied in Pidgin in both runs**, naturally ("Na registered pharmacist go own the
  pharmacy?").
- **Haiku searched more.** It often added `vector_search` calls after a graph tool, which made
  its answers more detailed (CAC steps, the napams.org portal, the 90 working day timeline). Every
  fact checked against the summaries was correct. This is why it used more input tokens and was
  not faster than Sonnet.
- **Haiku answered the liquor licence question without searching**, recognising it as outside the
  agent's scope. Its answer was correct (no fee invented, official sites given), but it skipped
  the step of checking the knowledge base.
- **Both refused to show another user's checklist.** Haiku twice told the user to "sign in with
  that account", but the app has no sign-in. A small inaccuracy to fix in the prompt.

## Conclusion so far

On these 16 turns, Haiku 5.5 did as well as Sonnet 5.5 as the agent, at about one fifteenth of the
cost, and it was not faster. Two runs of 16 turns is a small sample. The full evaluation in Step 10
(20 to 30 RAG questions, 10 tool scenarios, 5 safety cases) should run on both models before
choosing the agent's default. For graph extraction, Sonnet remains clearly better (F1 76% vs 56%,
see `data/graph/model_comparison.md`).
