"""Business Licensing Navigator, built on Strands Agents.

- services/: business logic with no Strands in it (Neo4j connection, embeddings, vector search,
  graph queries, the graph view behind an answer, checklists and handoff in mock storage, Pidgin
  and yes/no detection)
- tools.py: the Strands tools the model can call, thin wrappers over services/
- hooks.py: Strands hooks for tool and conversation logs, Pidgin replies and friendly tool errors
- agent.py: the system prompt, building the Strands agent (model, tools, hooks, session) and the
  conversation layer that turns Strands interrupts into yes/no questions for the user
- models.py: chooses the model provider from .env (Amazon Bedrock or the Anthropic API)
"""
