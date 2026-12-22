# ADR 0004: Use Claude on Amazon Bedrock as the language model

Status: Accepted
Date: 24 October 2026

## Context

The project needs a language model for two jobs: extracting the knowledge graph from the
summaries (Step 5) and running the agent (Step 8). The available credentials are an AWS account
with Amazon Bedrock access; there are no API keys for other providers.

## Decision

- Use Claude models on Amazon Bedrock (region `us-east-1`), with credentials from the normal AWS
  login (no keys in code or `.env`). The agent reaches Claude through Strands' `BedrockModel`
  (ADR 0012); the graph extraction script uses the Anthropic Python SDK's Bedrock client.
- **Claude Sonnet 5.5** (`us.anthropic.claude-sonnet-5-5`) for the agent and for the final graph
  extraction. **Claude Haiku 5.5** is kept as a cheaper option to compare against.
- Use structured output (`messages.parse` with a Pydantic schema) wherever the model must return
  data, so replies always match the schema.

## Alternatives considered

- **OpenAI or Gemini.** Rejected: no access or keys.
- **Raw boto3 `converse` calls.** Rejected: the Anthropic SDK gives typed responses and the
  structured-output helper.
- **Bedrock's newer Mantle endpoint.** Tried first; it did not serve Haiku 5.5 to this account,
  so the standard Bedrock endpoint is used.

## Fallback: the Anthropic API

The Bedrock access may be withdrawn. `navigator/models.py` therefore reads the provider from
`.env`: Bedrock is used whenever `BEDROCK_AGENT_MODEL` / `BEDROCK_EXTRACTION_MODEL` is set;
commenting those out and setting `ANTHROPIC_API_KEY` (with `ANTHROPIC_*_MODEL`, e.g.
`claude-sonnet-5-5`) switches the agent (Strands `AnthropicModel`) and the extraction script
(Anthropic SDK) to the Anthropic API, with no code changes. Embeddings are not covered by this
switch: Cohere Embed v4 runs only on Bedrock (ADR 0007).

## Consequences

- One provider for extraction and the agent; model names live in `.env`
  (`BEDROCK_EXTRACTION_MODEL`, `BEDROCK_AGENT_MODEL`).
- Costs are low: a full extraction of six summaries cost about $0.01 on Haiku and $0.21 on
  Sonnet at Anthropic list prices (Bedrock bills at its own rates).
- Embeddings come from a different model on the same platform (ADR 0007).
