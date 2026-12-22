# Decisions, errors and lessons

This is the record of why the Business Licensing Navigator is built the way it is, what went wrong
while building it, and what I learned. The Navigator tells Nigerian entrepreneurs which
registrations and licences their business needs, in what order and why, in English or Pidgin. It is
a knowledge graph plus RAG, run by a Strands agent on Claude Haiku 5.5. Every entry below happened;
dates are the commit or event dates. The full reasoning for each design choice is in
`docs/decisions/` (the numbered ADRs).

## Architecture

### 2026-10-24 · Decision · Three business types in one state
- **What:** Zobo drinks, an online store and a retail pharmacy, in Lagos (ADR 0001).
- **Why:** The three businesses involve three different regulators, and most of their sources are online.
- **Led to:** Oyo was added later as a second state (see 2026-10-25).

### 2026-10-24 · Decision · Official pages saved as dated snapshots
- **What:** Only official .gov.ng pages, saved with the date they were fetched (ADR 0002).
- **Why:** Every answer has to trace back to a dated official page, not to a blog or a live page that might change.
- **Led to:** A fetch script that also takes hand-saved pages for sites that block scripts.

### 2026-10-24 · Decision · AI drafts the summaries, a script checks every number
- **What:** Claude drafted the summaries of the official pages; a script checks each number against the cited page (ADR 0003).
- **Why:** It is fast, and a wrong number gets caught before it reaches the agent.

### 2026-10-24 · Decision · Draw the graph by hand first, then score the LLM's version
- **What:** I drew the knowledge graph by hand as an answer key, then had Claude extract it from the summaries and scored the result (ADR 0005).
- **Why:** Without a key, there is no way to know how accurate the extracted graph is.
- **Led to:** Clearer summaries raised the extraction score from F1 72% to 83%, measured against the same key.

### 2026-10-24 · Decision · Graph and vector search in one Neo4j database
- **What:** Neo4j AuraDB holds both the graph and the search chunks, with a vector index (ADRs 0006, 0008).
- **Why:** One database, and a fair experiment: the vector-only baseline uses the same chunks.

### 2026-10-24 · Decision · Cohere Embed v4, with Voyage as the backup
- **What:** Cohere Embed v4 on Bedrock was chosen over Amazon Titan; voyage-4 is the backup (ADR 0007).
- **Why:** Cohere matched Pidgin questions with a wider margin. In an offline test, voyage-4 matched Cohere on retrieval.

### 2026-10-24 · Decision · Confirmation and identity enforced in code
- **What:** Any change to saved data pauses for the user's yes, and the user id never passes through the model (ADR 0010).
- **Why:** A rule in the prompt can be skipped by the model; a rule in code cannot.

### 2026-10-24 · Decision · Fixed graph queries first
- **What:** Four fixed, tested Cypher tools: `get_requirements`, `get_dependencies`, `plan_steps` and `explain_path` (ADR 0009).
- **Why:** The model cannot write a wrong or harmful query.
- **Led to:** Read-only text-to-Cypher was added later (see 2026-11-05).

### 2026-10-24 · Decision · Build the agent loop by hand, then rebuild it on Strands
- **What:** The first agent ran on a tool loop I wrote myself. The same day I rebuilt it on Strands Agents, with interrupts for confirmation and hooks for logging and Pidgin (ADR 0012). The hand-written version is kept under a git tag.
- **Why:** I wanted to learn Strands. Building the loop by hand first showed me how an agent framework works inside.
- **Led to:** Less code of my own, and no more confirmation loops.

### 2026-10-25 · Decision · Haiku 5.5 as the only model
- **What:** Haiku 5.5 became the agent and extraction model, and every test now runs on Haiku only.
- **Why:** Haiku matched Sonnet 5.5 on every test (scenarios, the baseline experiment, long conversations) at about one fifteenth of the cost.

### 2026-10-25 · Decision · Oyo as the second state, added by hand
- **What:** Oyo's sources, summaries and graph layer were added with the Lagos pipeline, using local OCR for scanned PDFs (ADR 0014).
- **Why:** The brief's demo scenario is set in Ibadan.
- **Led to:** The graph grew to 83 nodes and 188 relationships. Oyo plans get Oyo's steps and none of Lagos's.

### 2026-10-26 · Decision · The answer's graph is drawn in code, not by the model
- **What:** The picture of the graph behind an answer is built from that turn's tool results (ADR 0015).
- **Why:** It shows only real links, and it costs no tokens.

### 2026-10-26 · Decision · Caching, proven not to change the answers
- **What:** Graph answers are reused for ten minutes (ADR 0016), and prompt caching is on (ADR 0017).
- **Why:** One `get_requirements` call made 13 database round trips. It went from 7.0 s to 2.1 s, and all 439 recorded tool outputs were identical after the change. Prompt caching cut the input cost by about 55–60%, with the same answers.

### 2026-10-26 · Decision · The Pidgin reminder goes where the model reads last
- **What:** On a Pidgin turn, a short note is added after the user's message and after each tool result, not only in the system prompt (ADR 0018).
- **Why:** When a user switched to Pidgin after an English answer, Pidgin replies went from 3 of 6 to 6 of 6.

### 2026-11-01 · Decision · Folders named for a newcomer
- **What:** The repo was reorganised so each folder is named for its job in plain English (`src/agent`, `build_knowledge/step1...`, `experiments/`), with every path in one config file (ADR 0021).
- **Why:** The old structure was thin and hard to follow.

### 2026-11-03 · Decision · Read the official documents into Markdown before chunking
- **What:** Each official PDF and page is converted once into Markdown, checked line by line and number by number against the original. The chunker then cuts the Markdown, not the PDF.
- **Why:** A person can review the Markdown, and git shows what changed when a regulator updates a document.

### 2026-11-04 · Decision · Official documents for detail; amounts only from a checked fees table
- **What:** The summaries stay first. The agent follows a summary's citation to the page of the official document. Every ₦ amount must come from a fees table of 456 checked rows, and every reply is checked again before it is shown (ADR 0022).
- **Why:** If you keep adding detail to a summary, it eventually becomes the official document, so the agent should read the document itself. Amounts need more care than anything else: people budget and plan with them. A wrong fee could make someone think the agency is cheating them, when the mistake was mine.

### 2026-11-04 · Decision · Automatic failover between providers
- **What:** A failing call is retried, then moved to the next provider: Bedrock to the Anthropic API for Claude, Cohere to Voyage for embeddings (ADR 0023).
- **Why:** A Bedrock outage should not stop the Navigator.

### 2026-11-04 · Decision · Haiku restores OCR spacing, and may change nothing else
- **What:** Haiku puts the missing spaces back into OCR'd lines. A line is kept only if it has exactly the same characters and numbers as the original.
- **Why:** The model's help is limited to spacing, so it cannot quietly change a number.
- **Led to:** 1,768 lines respaced and 62 refused, mostly rows where the model dropped a serial number.

### 2026-11-05 · Decision · Read-only text-to-Cypher
- **What:** A `query_graph` tool lets the model write its own graph query, for questions the fixed tools don't cover. Before it runs, the query must pass four checks: a word check, the graph's own labels only, Neo4j's EXPLAIN reporting read-only, and a read-only transaction with a time limit (ADR 0024).
- **Why:** It answers questions no tool was built for, without anything being able to change the graph.
- **Led to:** 7 of 7 demo graph questions answered correctly. Requests to delete or add to the graph changed nothing.

## Errors and how they were fixed

### 2026-10-24 · Error · A saved page was read with the wrong text encoding
- **What went wrong:** Hand-saved .mhtml pages without a declared charset were decoded as ASCII, which garbled the dashes and apostrophes in one source.
- **Fix:** Each page is now decoded with its own charset.

### 2026-10-24 · Error · Long conversations failed for good
- **What went wrong:** After about 12 exchanges, Strands trimmed the history, and Claude rejected the old thinking blocks that were left.
- **Fix:** Thinking is now set explicitly, so Strands retries correctly. A stress test passed 24 of 24 turns.

### 2026-10-24 · Error · The agent kept retrying a refused change
- **What went wrong:** When the model asked for a yes in plain text without a preview, it retried the refused write until it hit the loop limit.
- **Fix:** Repeated identical writes in one reply are now cancelled with "ask the user".

### 2026-10-24 · Error · The graph made the answers claim things it didn't know
- **What went wrong:** In the first round of the key experiment, graph answers presented steps as doable in parallel when the sources never said so: 25 such claims.
- **Fix:** Steps whose order the sources don't state are flagged. Every link carries its reason and a citation. The claims fell to 0.

### 2026-10-25 · Error · Backslashes silently broke the test patterns
- **What went wrong:** Writing Python through a shell heredoc turned `\b` into a backspace character, which broke 9 regexes in the evaluation file.
- **Fix:** Anything with backslashes is now written as a file, then checked.

### 2026-10-26 · Error · The token count was a running total
- **What went wrong:** The count shown per message was the total for the whole conversation.
- **Fix:** It is labelled as a conversation total, and the log records each message's own tokens.

### 2026-10-26 · Error · Seven faults found before the demo
- **What went wrong:** Thirty tricky conversations turned up seven faults. Three examples: "Lagos State" counted as a state not covered, a blank message went to the model, and the model didn't know today's date, so "next Friday" was a guess.
- **Fix:** All seven were fixed and tested (ADR 0019).

### 2026-10-27 · Error · A brief Bedrock outage ended a message
- **What went wrong:** During demo testing, Bedrock was briefly unavailable on one model call, and the user got the apology. Strands' own retry covers throttling only.
- **Fix:** The failed model call is retried once without adding the user's message twice (ADR 0020). This later grew into full failover (ADR 0023).

### 2026-11-04 · Error · OCR spacing cost four times the estimate
- **What went wrong:** The estimate assumed that low effort meant little thinking, but the model still thinks at low effort.
- **Fix:** The results are cached, so the step is paid for only once.

### 2026-11-04 · Error · Replies stayed in Pidgin after switching back to English
- **What went wrong:** The detector took some Pidgin messages for English, such as "how your side?"
- **Fix:** It now recognises Pidgin grammar that English doesn't use. That changed only the two missed messages out of 270, and it flags none of 7,252 lines of English replies.

### 2026-11-05 · Error · Zone B returned Zone A fees, and "₦10k" was read as ₦10
- **What went wrong:** The zone letter "b" was found inside "Ibadan", and the amount check didn't understand "k".
- **Fix:** A zone letter now matches only that zone, and "₦10k" is read as 10,000.

### 2026-11-05 · Error · Chats vanished in another browser
- **What went wrong:** Messages lived only in the browser's storage. A different browser or a private window started empty, while the checklist came back from the server.
- **Fix:** Every turn is now kept on the server, and the page fetches it when the browser has none.

### 2026-11-05 · Error · Backticks slipped past the query check
- **What went wrong:** In testing, a label written in backticks got past the text-to-Cypher label check.
- **Fix:** Backticked names are unquoted and checked like any other name. This was caught before the commit.

### 2026-11-05 · Error · The video's title cards came after their scenes
- **What went wrong:** In the product video, each title appeared after its scene had already started.
- **Fix:** A colour flash at the start lines the cuts up with the recording, and a script checks the frames around every title.

## Lessons

### 2026-10-24 · Lesson · You can build the agent yourself
- I assumed everyone uses a framework these days. Building the loop by hand showed me you can create it yourself, and then I understood what Strands was doing for me.

### 2026-10-24 · Lesson · The graph's value is completeness
- Overall correctness was about the same with or without the graph. But vector-only answers left out a required registration in 12 of 60 answers, against 1 of 60 with the graph. Search finds what the question is about; the graph finds everything else the business needs.

### 2026-10-24 · Lesson · A similarity score can't tell you "I don't know"
- Three unanswerable questions showed that a score threshold alone can't detect when the answer isn't in the documents.

### 2026-10-25 · Lesson · Stop paying for a comparison once it's settled
- Tests kept running on both Sonnet and Haiku long after the evidence showed they scored the same, which doubled the cost for no new information. Now one model runs, and every paid run is stated before it starts.

### 2026-10-26 · Lesson · Prove that a speed change leaves the answers unchanged
- Answer quality matters more than speed, so I never lower the thinking effort to go faster. Every caching change was checked by comparing the outputs before and after.

### 2026-11-01 · Lesson · File structure matters
- My first structure was thin and messy. Fixing it made the project easier for anyone to follow, including me.

### 2026-11-03 · Lesson · PDF straight to chunks, or Markdown first?
- The question that confused me most was what would happen if I chunked the PDFs directly instead of converting them to Markdown first. Converting first, and checking the result in code, found two real losses on web pages that I would otherwise have missed.

### 2026-11-04 · Lesson · Don't put the solution inside the problem statement
- I had just learned about hooks, so I reached for a hook to keep replies in the user's language. When the approach was challenged, I tested 20 prompt rewrites, which cost about $1.14 on Haiku. The best prompt came close: 36 of 40 Pidgin replies, the same as the hook. The hook still did better on English replies and whole conversations, so it stayed. I had framed the problem around a tool I already wanted to use. Now I reason through every factor before choosing a solution.

### 2026-11-06 · Lesson · What I would do differently
- I would design the agent from the start to do more of the steps it tells you to do, for you, instead of only advising.
