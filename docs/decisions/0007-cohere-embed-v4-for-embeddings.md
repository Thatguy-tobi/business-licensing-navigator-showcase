# ADR 0007: Use Cohere Embed v4 for embeddings

Status: Accepted
Date: 24 October 2026

## Context

Vector search needs an embedding model. Claude does not produce embeddings, so a second model is
needed. Users will write in English and in Nigerian Pidgin, while the knowledge base is in
English, so a Pidgin question must land near the English passage that answers it.

## Decision

Use **Cohere Embed v4** on Amazon Bedrock (`cohere.embed-v4:0`, 1024 dimensions), with
`search_document` for chunks and `search_query` for questions (`navigator/services/embeddings.py`).

The choice was made by test. Three Pidgin questions were matched against three English passages
by both candidates:

| Model | Pidgin questions matched | Smallest margin over the wrong passages |
|---|---|---|
| Amazon Titan Text Embeddings v2 | 3 of 3 | +0.034 |
| Cohere Embed v4 | 3 of 3 | +0.114 |

## Alternatives considered

- **Amazon Titan v2.** Rejected: it matched all three, but one by a margin small enough to flip
  with different wording.
- **Cohere multilingual v3.** Not tested; v4 is the newer model on the same platform.

## Fallback: Voyage AI

The Bedrock access may be withdrawn, and Anthropic offers no embedding model. `navigator/services/embeddings.py`
therefore reads the provider from `.env`: Cohere on Bedrock whenever `BEDROCK_EMBEDDING_MODEL` is
set; otherwise Voyage AI with `VOYAGE_API_KEY` (`voyage-4` by default: multilingual, 1,024 numbers
per text like Cohere, 200 million free tokens per account). Each chunk records the model that
embedded it (`embedding_model`), and `vector_search` refuses to search chunks embedded by another
model, because vectors from different models cannot be compared. Switching therefore needs one
rebuild of the store. The switch logic is tested with a stand-in client (`tests/test_embeddings.py`).

The Voyage models were also tested against the live Voyage API, offline (the live store was not
changed), on the same Pidgin test and 23-question retrieval check (`scripts/compare_embeddings.py`,
`data/eval/embedding_comparison.md`):

| Model | Pidgin test | Smallest Pidgin margin | Ranked first | In top 3 | MRR |
|---|---|---|---|---|---|
| Cohere Embed v4 (default) | 3/3 | +0.114 | 16/20 | 20/20 | 0.89 |
| voyage-4 (fallback) | 3/3 | +0.214 | 16/20 | 20/20 | 0.90 |
| voyage-3 | 3/3 | +0.027 | 16/20 | 20/20 | 0.89 |
| voyage-4-lite | 3/3 | +0.210 | 17/20 | 20/20 | 0.93 |

`voyage-4` is the fallback: as good as Cohere on retrieval, with almost twice the Pidgin margin, and
documented as multilingual. `voyage-3` is not recommended: its Pidgin margin is as thin as Titan's.
No model separates answerable from unanswerable questions by score alone (gaps between -0.034 and
+0.005), which confirms ADR 0008: the agent must judge the retrieved text.

## Consequences

- In the retrieval check, the right section is in the top 3 for all 20 answerable questions
  (5 in Pidgin) and first for 16 (`scripts/check_retrieval.py`).
- The Pidgin test had only three questions; the evaluation set should test more.
