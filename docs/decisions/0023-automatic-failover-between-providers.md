# ADR 0023: Switch providers automatically when one is down

Status: Accepted
Date: 4 November 2026

## Context

The Navigator calls two kinds of model, each from one place in the code:

- **Claude** (the agent, graph extraction), in `src/connections/claude.py`: Amazon Bedrock, or the
  Anthropic API.
- **Embeddings** (search), in `src/connections/embeddings.py`: Cohere Embed v4 on Bedrock, or Voyage AI.

Nothing else calls a provider, so changing provider never meant editing code: `.env` chose one. But
the choice was fixed at start-up. If Bedrock went down, the agent retried a model call once
(ADR 0020) and then apologised, and search stopped. Switching meant editing `.env` and restarting,
and for embeddings, rebuilding the store.

## Decision

Every provider configured in `.env` is used, in order of preference, and the next one takes over
automatically when one cannot serve a call.

**Claude.** `strands_model()` returns a `FallbackModel` (`src/connections/fallback.py`) wrapping a
Bedrock model and an Anthropic API model when both are configured. A call goes to Bedrock, and
Bedrock is not given up at its first error (changed on 4 November, at the owner's request: Bedrock
access is not going away, the fallback is a safety net):

- **A temporary problem** (service unavailable, throttling, internal or overloaded errors, no
  network, timeouts): Bedrock is tried **3 times**, waiting 2 and then 4 seconds between tries. Only
  then does the call go to the Anthropic API.
- **An access problem** (missing or expired credentials, access denied): the AWS login is checked
  with STS GetCallerIdentity ("who am I", free, no permissions needed; `src/connections/aws.py`). If
  the login is broken, retrying cannot help, so the call goes to the Anthropic API at once. If the
  login works, the error is retried like a temporary one.
- A Bedrock given up is skipped for 5 minutes, then tried first again.
- A request rejected as wrong (bad input, too long) is not retried or switched: the next provider
  would reject it too.
- A call that breaks after it has started streaming is not switched, because the user has already
  seen part of the answer; the error is raised and ADR 0020's retry and apology apply.
- The usage log records the provider that answered each message (`last_used`), so costs are charged
  to the right one.

**Embeddings.** Vectors from different models cannot be compared, so failover has to be prepared
before it is needed. The build scripts embed every chunk with every configured model and store each
set in its own slot: Cohere's in `embedding` (index `chunk_embedding`), Voyage's in
`embedding_backup` (index `chunk_embedding_backup`). At search time the question is embedded by the
first model that answers, by the same rules as Claude (3 tries for a temporary problem, the AWS login
check for an access problem), and only that model's index is searched. Each slot records its model,
and search refuses a slot filled by another model.

**Where the vectors live.** In the same Neo4j AuraDB database as the graph: the second embedding is
a second property on the existing `Chunk` nodes, with its own vector index beside the first.

## Results

- 24 new tests with fake providers (`tests/test_failover.py`, `tests/test_embeddings.py`): an outage
  is tried 3 times, 2 then 4 seconds apart, then goes to the next provider; a short outage is ridden
  out on Bedrock without switching; a broken AWS login switches at once, a working one retries; a
  failed provider is skipped for the cooldown and then tried first again; a bad request and a
  mid-answer failure are not switched; every kind of unavailability is recognised, also when wrapped
  in another error; the agent answers through the fallback and the usage log names it; search tries
  Cohere 3 times, then uses Voyage's index, and says so plainly when no embedding service answers.
  177 tests pass.
- A cost of the retries: when Bedrock is truly down, the first message after the outage waits about
  6 seconds (plus three failed calls) before the switch. Later messages go straight to the fallback
  during the 5-minute cooldown.
- Behaviour with today's `.env` (Bedrock models and a Voyage key, no Anthropic key): unchanged for
  Claude, which has nothing to fail over to yet.

## What is not covered, and why (bottlenecks)

1. **No Anthropic API key yet.** Claude failover only works once `ANTHROPIC_API_KEY` is set in `.env`
   with credit on that account. That account is billed separately from AWS.
2. **The summary store needs rebuilding once** (`python build_knowledge/step7_build_search_index.py`)
   so every chunk also has its Voyage vectors. Until then a Cohere outage still stops search (with
   a plain message), exactly as before. The rebuild embeds 95 chunks with each model: under one cent.
3. **Mid-answer failures** cannot be switched (see above). Bedrock usually fails at the start of a
   call, where switching works.
4. **Thinking blocks across providers, not tested against the real services.** Claude 5.5 binds
   each thinking block to the conversation before it. Bedrock and the Anthropic API serve the same
   models, but whether a conversation started on one can continue on the other with its thinking
   blocks has not been tried live. Strands retries with stale blocks dropped when the API asks for
   it, which should cover a refusal; a live test is needed before relying on it.
5. **Prompt cache does not carry over.** The first calls after a switch read the whole prompt at
   full price and a little slower, until the new provider's cache fills.
6. **The same models are assumed on both sides** (Haiku 5.5 on Bedrock and on the Anthropic API), so
   answers stay the same in kind. Choosing a different fallback model would change answers and costs.
7. **Voyage's free limits.** The Voyage account has no payment method, so it allows 3 requests and
   10,000 tokens a minute (found on 4 November when the first rebuild was refused). Building the
   store is paced for it (small batches, a one-minute wait when refused). As a live fallback it
   would serve about 3 searches a minute: enough for a demo, not for real users. Adding a payment
   method lifts the limits, and the free allowance of tokens still applies.
8. **The graph database has no fallback.** If Neo4j AuraDB is down, the graph and both search
   indexes are down; the server says so plainly (the 503 message), but nothing takes over.

## Alternatives considered

- **Keep switching by hand in `.env`.** Simple, but the demo or a user would see failures until
  someone edited a file and restarted.
- **Fail over the whole user message** instead of one model call. Strands keeps what a failed message
  already added to the conversation, so the user's message would be added twice (as in ADR 0020).
- **Embed the question with the backup model and search the main index.** Fast to build, but it
  returns confident nonsense: two models' vectors do not live in the same space.
