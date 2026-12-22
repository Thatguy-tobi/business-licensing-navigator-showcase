# ADR 0012: A Strands agent whose rules are enforced in code

Status: Accepted
Date: 24 October 2026 (revised the same day: Strands-native, modular; 25 October 2026: Haiku 5.5 as the model)

## Context

The agent must hold a multi-turn conversation in English and Pidgin, ask clarifying questions,
choose and chain tools, cite sources, say when it does not know, ask for an explicit yes before
changing anything, keep users' data apart, hand over to a human, and log every tool call. How it
will be hosted on Fleet is not yet known.

## Decision

The agent is built on **Strands Agents**, and uses Strands' own features for each job rather than
hand-written machinery. The code is split by job, one file each, with the business logic in its own package:

| Package | Job |
|---|---|
| `navigator/services/` | Business logic with no Strands in it: graph queries, vector search, checklists, language detection |
| `navigator/tools.py` | Thin Strands `@tool` functions over the services |
| `navigator/hooks.py` | Strands hooks: logging, Pidgin replies, friendly tool errors |
| `navigator/agent.py` | The system prompt, building the Strands agent, and the conversation layer that handles interrupts |
| `navigator/models.py` | The Bedrock or Anthropic API model, chosen in `.env` (ADR 0004) |

- **Tools:** `@tool` builds each schema from type hints and docstrings. Business types and handoff
  reasons are `Literal` types, so the model sees the allowed values.
- **Identity:** the caller passes the user id in Strands' `invocation_state`; tools read it through
  `ToolContext`. `user_id` is not in any schema, so the model cannot choose whose data it touches.
- **Confirmation:** a data-changing tool first previews the change, then pauses the agent with a
  **Strands interrupt**. The conversation layer shows the user the exact change and asks for a yes
  or no; the user's next message is passed back as the interrupt's response, and the tool applies
  the change only if it is a clear yes (`is_clear_yes`, English and Pidgin: "no wahala" and
  "oya do am" count as yes; any "no" wins). The model never sees a `confirmed` flag and cannot
  answer an interrupt, and one yes approves only the change it was asked about.
- **Sessions:** `FileSessionManager` saves the conversation and `agent.state` (user id, pending
  interrupts, reply language) to `data/sessions/`. A pending confirmation survives a restart. A
  session belongs to one user: opening it as anyone else raises `PermissionError`.
- **Hooks:** `ToolCallLog` (`AfterToolCallEvent`) writes every tool call to
  `data/logs/tool_calls.jsonl`; `ConversationLog` (`Before/AfterInvocationEvent`) writes every
  invocation to `data/logs/conversations.jsonl`; `PidginReply` (`BeforeInvocationEvent`) adds a
  one-line reminder to reply in Pidgin when the user's message has strong Pidgin markers;
  `FriendlyToolErrors` (`AfterToolCallEvent`) replaces a crashed tool's raw error with an
  instruction to tell the user and offer a human adviser.
- **Loop limit:** at most 9 model calls per user message (Strands `limits`), then the agent
  apologises and offers a human adviser. A failed model call returns an apology, and the next
  message works normally.
- **Thinking** is set explicitly to adaptive. Claude 5.5 binds each thinking block to the history
  before it; when Strands trims a long conversation, the API rejects the stale blocks unless asked
  to drop them, and Strands' Bedrock and Anthropic models only retry with `drop_block` when the
  request names its thinking settings.
- **Graph extraction** (Step 5) also runs through Strands: one fresh agent per summary, with
  `structured_output_model` for typed output.
- **Model: Claude Haiku 5.5** (`us.anthropic.claude-haiku-5-5`) for the agent and for extraction,
  decided on 25 October 2026. On every test Haiku matched Sonnet 5.5 (see Alternatives), at about
  one fifteenth of the cost. From now on tests run on Haiku only. The judge that grades answers
  in the baseline experiment stays on Sonnet, because it grades the agent rather than being it.
- The agent is independent of hosting: `Agent(user_id).send(message)` returns the reply and the
  tools used. Fleet, a web API or a front end wrap this one interface.

The earlier hand-written version (schemas by hand, a `BeforeToolCallEvent` hook that rewrote
`user_id` and `confirmed`, a retry-loop guard) can be checked out from the git tag
`custom-agent-before-strands`.

## Alternatives considered

- **Confirmation and identity as prompt rules only.** Rejected: a model can be talked out of them.
- **A `confirmed` flag checked by a hook** (the earlier version). It worked, but needed extra code
  to stop the model retrying a refused call in a loop. An interrupt stops the agent outright, so
  that problem cannot happen.
- **Sonnet 5.5 as the agent model** (the default until 25 October 2026). Rejected: it did no
  better than Haiku and costs about fifteen times as much. Scenario suite: Sonnet 16/16, Haiku
  15/16 after iteration 2, where Haiku's one "fail" was a correct, cited answer given without a
  fresh tool call. Baseline experiment, iteration 2, graph + RAG correctness: Sonnet 1.75, Haiku
  1.83 out of 2. 24-turn conversation: no errors on either. Speed: about the same
  (`data/eval/agent_model_comparison.md`, `data/eval/baseline_findings.md`). Sonnet can be
  brought back by changing `BEDROCK_AGENT_MODEL` in `.env`.

## Evidence

- `tests/test_agent_rules.py` and `tests/test_agent_resilience.py` (18 tests) drive a real Strands
  agent with a scripted model (`tests/scripted_model.py`) that tries to break the rules: claiming
  the user already agreed, using one yes for a second change, reading another user's checklist,
  opening another user's session. Tools, interrupts, hooks and sessions all run for real; no
  Claude call is made. Breaking each rule on purpose (auto-approving, using the wrong user,
  removing each hook, not saving state, dropping the owner check) makes at least one test fail.
- The provider tests check the request each provider would send (Bedrock and the Anthropic API).
- `scripts/run_agent_scenarios.py` (7 conversations, 16 turns, demo scenarios 1 to 7 and two safety
  cases) on the Strands-native agent: 16 of 16 on Sonnet 5.5 and 16 of 16 on Haiku 5.5
  (`data/eval/agent_scenarios_report_*_strands.md`). The suite later grew to 10 tool scenarios
  and 5 safety cases (Step 10): 15 of 15 on Haiku 5.5 (`data/eval/step10_results.md`).
- `scripts/stress_long_conversation.py` holds a 24-turn conversation past the point where Strands
  trims the history: 0 errors on both models.
- Graph extraction through Strands structured output (Haiku 5.5) scored against the hand-made
  sketch: DEPENDS_ON precision and recall 73%, REQUIRES 87% / 57%, NEEDS_DOCUMENT 97% / 100%,
  no bad citations.
- An earlier audit found and fixed problems the first scenario runs did not show: long
  conversations failing once history was trimmed, a retry loop on refused changes, and Pidgin
  questions answered in English (4 of 7 runs before the reminder; 5 of 5 after). Reading the
  transcripts also found `get_requirements` returning discovery order; it now returns dependency
  order, with a test.

## Consequences

- Scenario results come from single runs of a non-deterministic model; repeat them for the report.
- `is_clear_yes` is a word list. Unusual phrasings of yes are treated as "not yet confirmed",
  which is the safe failure: nothing changes and the user can ask again.
- While a confirmation is pending, the user's next message is taken as the answer to it. A
  message that is not a yes (even an unrelated question) cancels the change; the tool result
  carries the user's words so the model can still respond to them.
- Strands keeps a sliding window of recent messages, so very long conversations lose their
  oldest turns. Saved checklists live in the database, not the history, so progress is kept.
- Session files in `data/sessions/` hold conversation text; they are runtime data and not
  committed to git.
- A full scenario run (15 scenarios, 36 turns) uses about 700,000 input tokens on Haiku, mostly
  the system prompt and tools resent each round. Prompt caching can cut this later.
