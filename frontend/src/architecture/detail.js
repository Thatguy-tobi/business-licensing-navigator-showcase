// The engineering-detail map: every part of the system as a box, every connection as a wire.
// Coordinates are hand-placed on a grid (lanes left to right, rows top to bottom), so the drawing
// is the same every time. The request flows light up parts of this same map.

const LANES = {
  browser: { x: 20, w: 180, title: "Website", sub: "React 18.3 · Vite 5.4" },
  server: { x: 250, w: 190, title: "Server", sub: "FastAPI 0.162 · AG-UI over SSE" },
  agent: { x: 490, w: 210, title: "Agent", sub: "Strands Agents 1.62" },
  logic: { x: 750, w: 200, title: "Our rules", sub: "Python, no AI" },
  connections: { x: 1000, w: 170, title: "Connections", sub: "boto3 · neo4j 6.4" },
  outside: { x: 1220, w: 160, title: "Outside services", sub: "in the cloud, encrypted" },
};

export const ROWS = [100, 178, 256, 334, 412, 490];
export const NODE_H = 58;
const mid = (row) => ROWS[row] + NODE_H / 2;

function node(id, lane, row, title, sub, extra = {}) {
  const l = LANES[lane];
  return { id, x: l.x, y: ROWS[row], w: l.w, h: NODE_H, title, sub, ...extra };
}

export const lanes = Object.entries(LANES).map(([id, l]) => ({ id, ...l }));

export const nodes = [
  node("chat", "browser", 0, "Chat page", "streams the reply; yes/no card"),
  node("usagepg", "browser", 4, "Usage page", "tokens, cache, cost"),
  node("pathpg", "browser", 5, "My path page", "checklist, graph, reminders"),

  node("api_agent", "server", 0, "POST /api/agent", "one message in, events out"),
  node("api_usage", "server", 4, "GET /api/admin/usage", "reads the usage log"),
  node("api_check", "server", 5, "GET /api/checklist", "reads the plan, no AI"),

  node("conv", "agent", 0, "Conversation layer", "session, yes/no pauses, graph view"),
  node("loop", "agent", 1, "Agent loop", "Claude decides; at most 9 calls"),
  node("tools", "agent", 2, "18 tools", "fees, search, documents, graph, checklist, filing, handoff"),
  node("hooks", "agent", 3, "6 hooks", "logs, Pidgin, retry, tool errors"),

  node("lang", "logic", 0, "language.py", "Pidgin? a clear yes?"),
  node("search", "logic", 2, "search.py", "top 5 passages"),
  node("graph", "logic", 3, "graph.py", "fixed queries, 10-min cache"),
  node("usage", "logic", 4, "usage.py", "tokens and cost per day"),
  node("checklists", "logic", 5, "checklists.py", "plans, progress, reminders"),

  node("claude", "connections", 0, "claude.py", "Bedrock, prompt caching"),
  node("embed", "connections", 1, "embeddings.py", "Cohere, Voyage fallback"),
  node("db", "connections", 2, "database.py", "one shared connection"),

  node("haiku", "outside", 0, "Claude Haiku 5.5", "Amazon Bedrock", { external: true }),
  node("cohere", "outside", 1, "Cohere Embed v4", "Amazon Bedrock", { external: true }),
  node("aura", "outside", 2, "Neo4j AuraDB", "graph + 95 passages", { external: true }),
  node("sonnet", "outside", 4, "Claude Sonnet 5.5", "drew the graph, once", { external: true, build: true }),

  // on the server's disk
  { id: "sessions", x: 250, y: 600, w: 90, h: 54, title: "Sessions", sub: "chat files" },
  { id: "logs", x: 350, y: 600, w: 90, h: 54, title: "Logs", sub: "JSON lines" },
  { id: "sqlite", x: 750, y: 600, w: 200, h: 54, title: "Checklist database", sub: "SQLite" },

  // built once
  { id: "sites", x: 20, y: 700, w: 180, h: 54, title: "Official sites", sub: "19 pages, saved and dated", build: true },
  { id: "steps", x: 250, y: 700, w: 450, h: 54, title: "build_knowledge, step 1 to step 7",
    sub: "fetch · check · extract graph · score · check · load · chunk and embed", build: true },
];

export const bands = [
  { id: "disk", x: 240, y: 580, w: 720, h: 86, title: "On the server's disk" },
  { id: "once", x: 10, y: 682, w: 1380, h: 86, title: "Built once, before launch" },
];

const n = Object.fromEntries(nodes.map((x) => [x.id, x]));
const R = (id) => n[id].x + n[id].w;
const L = (id) => n[id].x;
const B = (id) => n[id].y + n[id].h;
const T = (id) => n[id].y;
const CX = (id) => n[id].x + n[id].w / 2;

// points run from the caller to the part it calls; `label` sits at `at` when given
export const edges = [
  { id: "chat-api", from: "chat", to: "api_agent", points: [[R("chat"), mid(0)], [L("api_agent"), mid(0)]] },
  { id: "usagepg-api", from: "usagepg", to: "api_usage", points: [[R("usagepg"), mid(4)], [L("api_usage"), mid(4)]] },
  { id: "pathpg-api", from: "pathpg", to: "api_check", points: [[R("pathpg"), mid(5)], [L("api_check"), mid(5)]] },

  { id: "api-conv", from: "api_agent", to: "conv", points: [[R("api_agent"), mid(0)], [L("conv"), mid(0)]] },
  { id: "conv-loop", from: "conv", to: "loop", points: [[CX("conv"), B("conv")], [CX("loop"), T("loop")]] },
  { id: "loop-tools", from: "loop", to: "tools", points: [[CX("loop"), B("loop")], [CX("tools"), T("tools")]] },
  { id: "conv-lang", from: "conv", to: "lang", points: [[R("conv"), mid(0)], [L("lang"), mid(0)]] },
  { id: "loop-claude", from: "loop", to: "claude", label: "every model call", at: [850, mid(1) - 20],
    points: [[R("loop"), mid(1) - 14], [980, mid(1) - 14], [980, mid(0)], [L("claude"), mid(0)]] },
  { id: "claude-haiku", from: "claude", to: "haiku", points: [[R("claude"), mid(0)], [L("haiku"), mid(0)]] },

  { id: "tools-search", from: "tools", to: "search", points: [[R("tools"), mid(2)], [L("search"), mid(2)]] },
  { id: "tools-graph", from: "tools", to: "graph",
    points: [[R("tools"), mid(2)], [735, mid(2)], [735, mid(3)], [L("graph"), mid(3)]] },
  { id: "tools-checklists", from: "tools", to: "checklists",
    points: [[R("tools"), mid(2)], [735, mid(2)], [735, mid(5) - 12], [L("checklists"), mid(5) - 12]] },

  { id: "search-embed", from: "search", to: "embed",
    points: [[R("search"), mid(2) - 10], [965, mid(2) - 10], [965, mid(1) + 10], [L("embed"), mid(1) + 10]] },
  { id: "search-db", from: "search", to: "db", points: [[R("search"), mid(2) + 6], [L("db"), mid(2) + 6]] },
  { id: "graph-db", from: "graph", to: "db",
    points: [[R("graph"), mid(3)], [985, mid(3)], [985, mid(2) + 18], [L("db"), mid(2) + 18]] },
  { id: "embed-cohere", from: "embed", to: "cohere", points: [[R("embed"), mid(1)], [L("cohere"), mid(1)]] },
  { id: "db-aura", from: "db", to: "aura", points: [[R("db"), mid(2)], [L("aura"), mid(2)]] },

  { id: "api-usage", from: "api_usage", to: "usage", points: [[R("api_usage"), mid(4)], [L("usage"), mid(4)]] },
  { id: "api-check", from: "api_check", to: "checklists",
    points: [[R("api_check"), mid(5) + 12], [L("checklists"), mid(5) + 12]] },
  { id: "checklists-graph", from: "checklists", to: "graph",
    points: [[R("checklists"), mid(5)], [958, mid(5)], [958, mid(3) + 14], [R("graph"), mid(3) + 14]] },
  { id: "checklists-sqlite", from: "checklists", to: "sqlite",
    points: [[CX("checklists"), B("checklists")], [CX("sqlite"), T("sqlite")]] },
  { id: "usage-logs", from: "usage", to: "logs",
    points: [[L("usage"), mid(4) + 14], [725, mid(4) + 14], [725, 560], [395, 560], [395, T("logs")]] },
  { id: "hooks-logs", from: "hooks", to: "logs",
    points: [[L("hooks"), mid(3)], [470, mid(3)], [470, 548], [380, 548], [380, T("logs")]] },
  { id: "conv-sessions", from: "conv", to: "sessions",
    points: [[L("conv"), mid(0) + 16], [478, mid(0) + 16], [478, 536], [295, 536], [295, T("sessions")]] },

  { id: "sites-steps", from: "sites", to: "steps", dashed: true, points: [[R("sites"), 727], [L("steps"), 727]] },
  { id: "steps-sonnet", from: "steps", to: "sonnet", dashed: true,
    points: [[R("steps"), 727], [1195, 727], [1195, mid(4)], [L("sonnet"), mid(4)]] },
  { id: "steps-aura", from: "steps", to: "aura", dashed: true,
    points: [[1195, mid(4)], [1195, mid(2) + 16], [L("aura"), mid(2) + 16]] },
];

export const SIZE = { w: 1400, h: 780 };
