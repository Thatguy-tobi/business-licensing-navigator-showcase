# Embedding model comparison

Offline test: the live vector store in Neo4j was not changed. Same 72 chunks and questions for every model.

| Model | Pidgin test | Smallest Pidgin margin | hit@1 | hit@3 | MRR | Pidgin in top 3 | Answerable vs unanswerable gap |
|---|---|---|---|---|---|---|---|
| cohere.embed-v4:0 | 3/3 | +0.114 | 16/20 | 20/20 | 0.89 | 5/5 | -0.034 |
| voyage-4 | 3/3 | +0.214 | 16/20 | 20/20 | 0.90 | 5/5 | +0.001 |
| voyage-3 | 3/3 | +0.027 | 16/20 | 20/20 | 0.89 | 5/5 | -0.013 |
| voyage-4-lite | 3/3 | +0.210 | 17/20 | 20/20 | 0.93 | 5/5 | +0.005 |

A positive gap would mean a score threshold could separate answerable from unanswerable questions.

## Questions where the right section was not ranked first

### cohere.embed-v4:0

- #2: How do I get my company's Tax ID?
- #2: How much is the Lagos business premises registration fee?
- #2: Wetin I go write for the label of my zobo bottle?
- #3: I don finish CAC, how I go take get my Tax ID?

### voyage-4

- #2: How do I get my company's Tax ID?
- #2: How much is the Lagos business premises registration fee?
- #2: What are the steps to register a business name with CAC?
- #2: I don finish CAC, how I go take get my Tax ID?

### voyage-3

- #3: How long does NAFDAC registration take for a kitchen-scale producer?
- #2: How do I get my company's Tax ID?
- #2: What are the steps to register a business name with CAC?
- #2: I don finish CAC, how I go take get my Tax ID?

### voyage-4-lite

- #2: How do I get my company's Tax ID?
- #2: How much is the Lagos business premises registration fee?
- #2: What are the steps to register a business name with CAC?
