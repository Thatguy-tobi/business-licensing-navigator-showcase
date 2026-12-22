# Diagrams

Four views of the system. GitHub draws them from the Mermaid source below; the PNGs beside this
file are the same diagrams, rendered for slides.

## 1. System architecture

What runs when a founder asks a question.

```mermaid
flowchart LR
  user(["Founder<br/>English or Pidgin"])
  subgraph web["Web app (React)"]
    ui["Chat · Path · Reminders · Usage"]
  end
  subgraph server["Agent server (FastAPI)"]
    api["AG-UI stream<br/>/api/agent"]
    agent["Strands agent<br/>rules in code"]
    hooks["Hooks<br/>Pidgin · logs · usage"]
  end
  subgraph bedrock["Amazon Bedrock"]
    haiku["Claude Haiku 5.5"]
    cohere["Cohere Embed v4"]
  end
  subgraph data["Data"]
    neo[("Neo4j AuraDB<br/>graph + vector index")]
    sql[("SQLite<br/>checklists · reminders")]
    logs[("Sessions · logs")]
  end
  user --> ui --> api --> agent
  agent <--> haiku
  agent -- "graph tools" --> neo
  agent -- "search" --> cohere --> neo
  agent -- "after a yes" --> sql
  hooks --> logs
```

## 2. How the knowledge was built

Done once, before any question is asked.

```mermaid
flowchart LR
  gov["Official .gov.ng<br/>pages"] --> snap["Snapshots<br/>dated, fingerprinted"]
  snap --> sum["Cited summaries<br/>numbers checked by script"]
  sum --> ext["Graph extraction<br/>Sonnet, scored vs hand sketch"]
  ext --> chk["Check: every link<br/>backed by a citation"]
  chk --> neo[("Neo4j graph<br/>83 nodes")]
  sum --> chunk["Section chunks"] --> emb["Cohere embeddings"] --> vec[("Neo4j<br/>vector index")]
```

## 3. One message, step by step

```mermaid
flowchart LR
  a["Message<br/>arrives"] --> c["Add today's date<br/>+ language note"]
  c --> d["Haiku picks<br/>the tools"]
  d --> e["Graph tools<br/>what, in what order"]
  d --> f["Search<br/>fees, forms, sources"]
  e --> g{"Changes<br/>saved data?"}
  f --> g
  g -- "no" --> h["Reply with citations<br/>streamed"]
  g -- "yes" --> i["Yes / no<br/>card"]
  i -- "yes" --> k["Save"] --> h
  i -- "no" --> l["Nothing<br/>changes"] --> h
  h --> m["Log tools,<br/>tokens, cost"]
```

A blank message is answered at once, with no model call.

## 4. Sequence: plan, then save with a yes

```mermaid
sequenceDiagram
  participant U as Founder
  participant W as Web app
  participant S as Agent server
  participant M as Haiku 5.5
  participant G as Neo4j
  participant D as SQLite
  U->>W: Sell zobo in Ibadan. What do I need?
  W->>S: POST /api/agent
  S->>M: message + tools
  M->>S: call plan_steps
  S->>G: fixed graph query
  G-->>S: steps in order + citations
  S->>M: tool result
  M-->>W: the plan, streamed
  U->>W: Save it as my checklist
  W->>S: POST /api/agent
  S->>M: message
  M->>S: call save_checklist
  S-->>W: pause: Shall I save 7 steps?
  U->>W: Yes
  W->>S: POST /api/agent
  S->>D: save the checklist
  S->>M: result: saved
  M-->>W: Saved. Next step: Tax ID
```
