# Decisions at a glance

Every decision record in one table. The full reasoning is in each numbered file.

| ADR | What we did | What we could have done | Why ours |
|---|---|---|---|
| [0001](0001-scope-three-business-types-in-lagos.md) | Zobo drinks, an online store and a pharmacy, in Lagos | Oyo first; cosmetics or a restaurant | Three different regulators; most sources online |
| [0002](0002-official-sources-as-frozen-snapshots.md) | Official .gov.ng pages, saved with a date | Fetch pages live; use blogs | Every answer traces to a dated official page |
| [0003](0003-ai-drafted-summaries-verified-by-scripts.md) | AI drafts summaries; a script checks every number | Write by hand; trust the AI | Fast, and wrong numbers get caught |
| [0004](0004-claude-on-amazon-bedrock.md) | Claude on Amazon Bedrock | OpenAI or Gemini; raw API calls | Available on the account I had; typed replies |
| [0005](0005-hand-drawn-graph-then-llm-extraction.md) | Draw the graph by hand, then score the LLM's version | Trust the LLM's graph | Accuracy measured (F1 83%) |
| [0006](0006-neo4j-auradb-for-the-graph.md) | Neo4j AuraDB Free | NetworkX in Python | A real, shared database you can browse |
| [0007](0007-cohere-embed-v4-for-embeddings.md) | Cohere Embed v4 | Amazon Titan | Matches Pidgin questions with a wider margin |
| [0008](0008-vector-index-inside-neo4j.md) | Search chunks in Neo4j, beside the graph | A separate vector database | One database, and a fair experiment |
| [0009](0009-fixed-cypher-tools.md) | Fixed, tested graph queries | Let the model write queries | No wrong or harmful queries |
| [0010](0010-confirmation-enforced-in-code.md) | Ask before any change, in code; log every tool | A rule in the prompt | The model can't skip it |
| [0011](0011-graph-limited-to-what-summaries-state.md) | Graph holds only facts the summaries state | Extra facts from the PDFs | Every step citable; fair experiment |
| [0012](0012-agent-loop-with-rules-in-code.md) | Strands agent with interrupts and hooks | Keep the hand-written loop | Less code; no confirmation loops |
| [0013](0013-on-demand-state-research.md) | Proposed: research a new state when asked, once | Add all 37 states now | Effort only where users ask |
| [0014](0014-add-oyo-as-second-state.md) | Add Oyo by hand, with local OCR | Lagos only | The brief's demo is in Ibadan |
| [0015](0015-graph-view-built-from-tool-results.md) | Draw the answer's graph in code | Let the model draw it | Only real links, no token cost |
| [0016](0016-cache-graph-query-answers.md) | Reuse graph answers for 10 minutes | Rewrite the tools | 7 s to 2 s, answers unchanged |
| [0017](0017-prompt-caching-on-bedrock.md) | Prompt caching, 5-minute cache | No caching; a 1-hour cache | Input ~55–60% cheaper, same answers |
| [0018](0018-pidgin-reminder-where-the-model-reads-last.md) | Pidgin note where the model reads last | Re-ask when the reply is wrong | Right first time (3/6 to 6/6) |
| [0019](0019-robustness-before-the-demo.md) | Probe 30 tricky chats; fix 7 faults | Let the demo find them | No crashes in front of the class |
| [0020](0020-retry-when-bedrock-is-unavailable.md) | Retry the failed model call once when Bedrock is unavailable | Retry the whole message | The message is never added twice |
| [0021](0021-folders-named-for-a-newcomer.md) | Folders named by job in plain English; the demo merged in | Keep the layout, add a README | A newcomer finds things from the names alone |
| [0022](0022-official-documents-and-checked-amounts.md) | Summaries first, official documents for detail; amounts only from a checked fees table, checked again in every reply | Documents only, or much larger summaries | Detail questions answered without letting an unchecked fee reach the user |
| [0023](0023-automatic-failover-between-providers.md) | Retry Bedrock 3 times (or check the AWS login), then switch provider automatically | Switch by hand in .env | A Bedrock outage does not stop the Navigator |
| [0024](0024-read-only-text-to-cypher.md) | One extra tool where the model writes its own graph query, refused unless it only reads (word check, Neo4j's plan, read-only transaction) | Fixed tools only | Questions no tool was built for get answered; nothing can change the graph |
| [0025](0025-prepare-the-filing.md) | Prepare the CAC business name form from the official form's fields; the user approves every field and submits on the portal; the NIN is never stored | Only advise; let the model write the form; submit for the user | Less work for the founder without a wrong or unseen value, or the NIN, ever being held |
