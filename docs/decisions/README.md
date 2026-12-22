# Architecture Decision Records

Each file records one decision: its context, the decision, the alternatives considered and the
consequences. They are numbered in the order the decisions were made. When a decision changes,
add a new record that supersedes the old one instead of editing history.

For a one-minute read, see [Decisions at a glance](at-a-glance.md).

Records 0001 to 0020 use the folder names from before the reorganisation (ADR 0021): `navigator/` is
now `src/`, `scripts/` is split into `build_knowledge/`, `experiments/` and `dev_tools/`, `docs/` is
`knowledge/summaries/`, and `data/eval/` is `results/`. ADR 0021 has the full map.

| # | Decision | Status |
|---|---|---|
| [0001](0001-scope-three-business-types-in-lagos.md) | Cover zobo drinks, an online store and a retail pharmacy, in Lagos | Accepted (state scope extended by 0014) |
| [0002](0002-official-sources-as-frozen-snapshots.md) | Use only official sources, saved as frozen snapshots | Accepted |
| [0003](0003-ai-drafted-summaries-verified-by-scripts.md) | Draft summaries with AI, then verify with scripts and a person | Accepted (human review pending) |
| [0004](0004-claude-on-amazon-bedrock.md) | Use Claude on Amazon Bedrock as the language model | Accepted |
| [0005](0005-hand-drawn-graph-then-llm-extraction.md) | Draw the graph by hand first, then extract with an LLM and review | Accepted |
| [0006](0006-neo4j-auradb-for-the-graph.md) | Store the graph in Neo4j AuraDB Free | Accepted |
| [0007](0007-cohere-embed-v4-for-embeddings.md) | Use Cohere Embed v4 for embeddings | Accepted |
| [0008](0008-vector-index-inside-neo4j.md) | Store summary chunks in a Neo4j vector index, beside the graph | Accepted |
| [0009](0009-fixed-cypher-tools.md) | Query the graph with fixed, parameterised tools | Accepted |
| [0010](0010-confirmation-enforced-in-code.md) | Enforce confirmation and logging in code | Accepted |
| [0011](0011-graph-limited-to-what-summaries-state.md) | The graph may only contain facts the summaries state | Accepted |
| [0012](0012-agent-loop-with-rules-in-code.md) | A Strands agent whose rules are enforced in code | Accepted |
| [0013](0013-on-demand-state-research.md) | Research a new state on demand, once, and share it | Proposed |
| [0014](0014-add-oyo-as-second-state.md) | Add Oyo as a second state, by hand | Accepted |
| [0015](0015-graph-view-built-from-tool-results.md) | Draw the graph behind an answer from the tool results, in code | Accepted |
| [0016](0016-cache-graph-query-answers.md) | Reuse graph query answers instead of asking the database again | Accepted |
| [0017](0017-prompt-caching-on-bedrock.md) | Prompt caching for the agent's model calls | Accepted |
| [0018](0018-pidgin-reminder-where-the-model-reads-last.md) | Repeat the Pidgin reminder where the model reads last | Accepted |
| [0019](0019-robustness-before-the-demo.md) | Robustness fixes before the demo | Accepted |
| [0020](0020-retry-when-bedrock-is-unavailable.md) | Retry a model call once when Bedrock is unavailable | Accepted |
| [0021](0021-folders-named-for-a-newcomer.md) | Folders named so a newcomer can find things | Accepted |
| [0022](0022-official-documents-and-checked-amounts.md) | Search the official documents, but take amounts only from checked records | Accepted |
| [0023](0023-automatic-failover-between-providers.md) | Switch providers automatically when one is down | Accepted |
| [0024](0024-read-only-text-to-cypher.md) | Let the model write graph queries, read-only and checked (text-to-Cypher) | Accepted |
| [0025](0025-prepare-the-filing.md) | Prepare the CAC business name filing, with the user approving every field | Accepted (v2 branch) |

These records come from the full, private version. Some cite reports and data files that this public
copy leaves out; the main README says which.

Still to decide: how the agent is packaged and hosted.
