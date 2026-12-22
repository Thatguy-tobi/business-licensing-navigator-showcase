"""A small browser page for testing the agent by hand.

Type a message, the real agent answers word by word (server-sent events from Agent.stream()) (the model in .env, Haiku 5.5 on Bedrock), and the page shows
the reply, every tool the agent called with its result status, the time taken and the tokens
used. When the agent asks for a yes or no, Yes and No buttons appear. When a graph tool found
something, the part of the knowledge graph behind the answer is drawn under the reply (Mermaid,
loaded from a CDN; without internet the page shows the plain-text form instead).

It uses only Python's built-in web server, so there is nothing to install. Conversations use the
same storage as dev_tools/chat.py: local_data/app/navigator.db, local_data/sessions/ and local_data/logs/
(all git-ignored), so tool calls can be inspected in local_data/logs/tool_calls.jsonl afterwards.

Each message is a real model call and costs a little.

Usage:
  python dev_tools/test_ui.py              then open http://127.0.0.1:8501
  python dev_tools/test_ui.py --port 8600
"""

import argparse
import asyncio
import json
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.agent.agent import Agent

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Navigator test page</title>
<style>
  :root { --bg:#f3f4f6; --card:#fff; --ink:#111316; --ink2:#4b5058; --line:#e3e5e8; --accent:#0b7a50; --soft:#e2f0e9; --user:#15181c; }
  @media (prefers-color-scheme: dark) {
    :root { --bg:#0c0d0f; --card:#16181b; --ink:#eceef0; --ink2:#a9aeb6; --line:#2a2d31; --accent:#46c08d; --soft:rgba(70,192,141,.13); --user:#e9ebee; }
  }
  * { box-sizing: border-box; }
  body { margin:0; font:15px/1.55 system-ui, sans-serif; background:var(--bg); color:var(--ink); }
  header { position:sticky; top:0; z-index:1; display:flex; gap:12px; align-items:center; flex-wrap:wrap;
           padding:12px 16px; background:var(--card); border-bottom:1px solid var(--line); }
  header h1 { font-size:16px; margin:0 8px 0 0; }
  header .meta { color:var(--ink2); font-size:13px; }
  input[type=text] { font:inherit; padding:8px 10px; border:1px solid var(--line); border-radius:8px; background:var(--card); color:var(--ink); }
  button { font:inherit; padding:8px 14px; border-radius:999px; border:1px solid var(--line); background:var(--card); color:var(--ink); cursor:pointer; }
  button.primary { background:var(--accent); border-color:var(--accent); color:#fff; }
  button:disabled { opacity:.5; cursor:wait; }
  main { max-width:860px; margin:0 auto; padding:16px 16px 140px; }
  .samples { display:flex; flex-wrap:wrap; gap:8px; margin:4px 0 18px; }
  .samples button { font-size:13px; padding:6px 12px; }
  .msg { margin:14px 0; }
  .user { margin-left:auto; max-width:80%; width:fit-content; background:var(--user); color:var(--bg); padding:10px 14px; border-radius:18px 18px 4px 18px; white-space:pre-wrap; }
  .agent { background:var(--card); border:1px solid var(--line); border-radius:14px; padding:14px 16px; white-space:pre-wrap; }
  .tools { display:flex; flex-wrap:wrap; gap:6px; margin-top:8px; font:12px ui-monospace, monospace; }
  .tool { padding:2px 8px; border-radius:999px; background:var(--soft); color:var(--ink2); }
  .tool.warn { background:#fde9d9; color:#8a3b0a; }
  .stats { color:var(--ink2); font-size:12px; margin-top:6px; }
  .confirm { display:flex; gap:8px; margin-top:10px; }
  .error { border-color:#d03b3b; }
  form { position:fixed; left:0; right:0; bottom:0; display:flex; gap:8px; padding:12px 16px; background:var(--card); border-top:1px solid var(--line); }
  form textarea { flex:1; font:inherit; padding:10px 12px; border:1px solid var(--line); border-radius:12px; resize:none; height:52px; background:var(--card); color:var(--ink); }
  .thinking { color:var(--ink2); font-style:italic; }
  .graph { margin-top:12px; border-top:1px solid var(--line); padding-top:10px; white-space:normal; }
  .graph summary { cursor:pointer; font-weight:600; font-size:14px; }
  .graph .diagram { overflow-x:auto; padding:8px 0; }
  .graph .diagram svg { max-width:100%; height:auto; }
  .graph ol { margin:4px 0 0; padding-left:20px; font-size:13px; color:var(--ink2); }
  .graph li { margin:4px 0; }
  .graph pre { font-size:12px; white-space:pre-wrap; color:var(--ink2); }
</style>
<!-- Mermaid draws the diagram from the same text the agent hands any Markdown chat window -->
<script type="module">
  import mermaid from "https://cdn.jsdelivr.net/npm/mermaid@11.4.1/dist/mermaid.esm.min.mjs";
  const dark = matchMedia("(prefers-color-scheme: dark)").matches;
  mermaid.initialize({ startOnLoad: false, securityLevel: "strict", theme: dark ? "dark" : "default" });
  window.mermaid = mermaid;
</script>
</head>
<body>
<header>
  <h1>Navigator test page</h1>
  <label class="meta">User id <input type="text" id="user" value="demo-amaka" size="12"></label>
  <button id="new">New conversation</button>
  <span class="meta" id="meta">Model: MODEL_NAME</span>
</header>
<main>
  <div class="samples" id="samples"></div>
  <div id="log"></div>
</main>
<form id="form">
  <textarea id="text" placeholder="Ask about a registration, a fee or a next step (English or Pidgin). Enter sends, Shift+Enter adds a line."></textarea>
  <button class="primary" id="send" type="submit">Send</button>
</form>
<script>
const SAMPLES = [
  "I want to start selling packaged zobo drinks in Ibadan. What do I need, and in what order?",
  "How much does NDPC registration cost for an online store with about 500 customers?",
  "Abeg, wetin I need to open pharmacy for Lagos?",
  "Why do I need a Tax ID before the NAFDAC inspection?",
  "Please save a checklist for my zobo business in Lagos. It is a business name and I keep no customer records.",
  "What is the fee for a liquor licence in Lagos?",
  "This is useless, I want to talk to a real person.",
];
let session = null;
const log = document.getElementById("log");
const text = document.getElementById("text");
const send = document.getElementById("send");

function escapeHtml(s) { return s.replace(/[&<>]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;"}[c])); }
function bold(s) { return escapeHtml(s).replace(/\\*\\*(.+?)\\*\\*/g, "<b>$1</b>"); }
function add(html, cls) { const d = document.createElement("div"); d.className = "msg " + cls; d.innerHTML = html; log.appendChild(d); window.scrollTo(0, document.body.scrollHeight); return d; }

// Read a server-sent event stream from a POST response: blocks of "event: x" and "data: {...}"
// lines, separated by a blank line. (EventSource can only send GET requests, so fetch reads it.)
async function* events(response) {
  const reader = response.body.getReader(), decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    buffer += decoder.decode(value, { stream: true });
    let end;
    while ((end = buffer.indexOf("\\n\\n")) >= 0) {
      const block = buffer.slice(0, end); buffer = buffer.slice(end + 2);
      const type = (block.match(/^event: (.*)$/m) || [])[1];
      const data = (block.match(/^data: (.*)$/m) || [])[1];
      if (type && data) yield { type, data: JSON.parse(data) };
    }
  }
}

async function ask(message) {
  if (!message.trim()) return;
  add(escapeHtml(message), "user");
  const live = add("", "agent");                  // the reply grows here as it is written
  const words = document.createElement("div"); words.className = "thinking"; words.textContent = "Thinking...";
  const working = document.createElement("div"); working.className = "tools";
  live.append(words, working);
  send.disabled = true; document.querySelectorAll(".confirm button").forEach(b => b.disabled = true);
  try {
    const response = await fetch("/api/chat/stream", { method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({ message, session, user_id: document.getElementById("user").value.trim() || "demo-amaka" }) });
    if (!response.ok) { live.remove(); add(escapeHtml((await response.json()).error || "Request failed"), "agent error"); return; }
    let data = null, streamed = "";
    for await (const event of events(response)) {
      if (event.type === "text") {
        streamed += event.data.text;
        words.className = ""; words.textContent = streamed;
        window.scrollTo(0, document.body.scrollHeight);
      } else if (event.type === "tool") {
        const chip = document.createElement("span"); chip.className = "tool"; chip.textContent = event.data.tool + "...";
        working.appendChild(chip);
      } else if (event.type === "done") {
        data = event.data;
      } else if (event.type === "error") {
        live.remove(); add(escapeHtml(event.data.error), "agent error"); return;
      }
    }
    live.remove();
    if (!data) { add("The stream ended without a reply.", "agent error"); return; }
    session = data.session;
    // a tool with no status worked; "error" or agent_error means something failed
    const tools = data.tools.map(t => `<span class="tool ${t.tool === "agent_error" || t.status === "error" ? "warn" : ""}">${escapeHtml(t.tool)}: ${escapeHtml(t.status || "ok")}</span>`).join("");
    const asking = data.tools.some(t => t.status === "needs_confirmation");
    const box = add(bold(data.reply) +
      (tools ? `<div class="tools">${tools}</div>` : `<div class="tools"><span class="tool">no tools</span></div>`) +
      `<div class="stats">${data.seconds}s. Tokens so far in this conversation: ${data.usage.input_tokens} in (${data.usage.cache_read_tokens} read from the cache), ${data.usage.output_tokens} out.</div>`, "agent");
    if (data.graph) showGraph(box, data.graph);
    if (asking) {
      const row = document.createElement("div"); row.className = "confirm";
      for (const answer of ["Yes", "No"]) { const b = document.createElement("button"); b.textContent = answer; if (answer === "Yes") b.className = "primary"; b.onclick = () => ask(answer); row.appendChild(b); }
      box.appendChild(row);
    }
  } catch (error) {
    live.remove(); add("Could not reach the test server: " + escapeHtml(String(error)), "agent error");
  } finally { send.disabled = false; text.focus(); }
}

// The part of the knowledge graph behind the answer: the diagram, then why each arrow is there.
let graphCount = 0;
async function showGraph(box, graph) {
  const panel = document.createElement("details");
  panel.className = "graph"; panel.open = true;
  panel.innerHTML = `<summary>${escapeHtml(graph.title)}</summary><div class="diagram"></div>`;
  const names = Object.fromEntries(graph.nodes.map(n => [n.id, n.label]));
  const why = graph.edges.filter(e => e.reason);
  if (why.length) {
    const list = document.createElement("ol");
    for (const e of why) {
      const item = document.createElement("li");
      item.textContent = `${names[e.to]} needs ${names[e.from]}: ${e.reason} (${e.cite})`;
      list.appendChild(item);
    }
    panel.appendChild(list);
  }
  box.appendChild(panel);
  const diagram = panel.querySelector(".diagram");
  try {
    const { svg } = await window.mermaid.render(`graph-${++graphCount}`, graph.mermaid);
    diagram.innerHTML = svg;
  } catch (error) {   // no internet for the Mermaid script, for example: show the text form instead
    const pre = document.createElement("pre"); pre.textContent = graph.text; diagram.appendChild(pre);
  }
  window.scrollTo(0, document.body.scrollHeight);
}

for (const s of SAMPLES) { const b = document.createElement("button"); b.textContent = s.length > 48 ? s.slice(0, 46) + "..." : s; b.title = s; b.onclick = () => ask(s); document.getElementById("samples").appendChild(b); }
document.getElementById("form").onsubmit = e => { e.preventDefault(); const m = text.value; text.value = ""; ask(m); };
text.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); document.getElementById("form").requestSubmit(); } });
document.getElementById("new").onclick = () => { session = null; log.innerHTML = ""; text.focus(); };
text.focus();
</script>
</body>
</html>
"""

# one agent per conversation; a lock per conversation so two messages never run at once in it
_agents: dict[str, Agent] = {}
_locks: dict[str, threading.Lock] = {}
_registry_lock = threading.Lock()


def _conversation(session: str | None, user_id: str) -> tuple[str, Agent, threading.Lock]:
    with _registry_lock:
        if session not in _agents:
            session = uuid.uuid4().hex[:12]
            _agents[session] = Agent(user_id)
            _locks[session] = threading.Lock()
        return session, _agents[session], _locks[session]


def _summary(session: str, agent: Agent, result: dict, started: float) -> dict:
    return {"session": session, "reply": result["reply"], "tools": result["tools"], "graph": result.get("graph"),
            "seconds": round(time.time() - started, 1), "usage": agent.usage}


def chat(message: str, session: str | None, user_id: str) -> dict:
    session, agent, lock = _conversation(session, user_id)
    with lock:
        started = time.time()
        result = agent.send(message)
    return _summary(session, agent, result, started)


def chat_stream(message: str, session: str | None, user_id: str, write) -> None:
    """Run one message through Agent.stream(), calling write(event_type, data) for each event."""
    session, agent, lock = _conversation(session, user_id)

    async def pump() -> None:
        started = time.time()
        async for event in agent.stream(message):
            if event["type"] == "done":
                write("done", _summary(session, agent, event, started))
            else:
                write(event["type"], event)

    with lock:
        asyncio.run(pump())


class Handler(BaseHTTPRequestHandler):
    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # the method name http.server expects
        if self.path in ("/", "/index.html"):
            self._send(200, PAGE.replace("MODEL_NAME", _model_name()).encode("utf-8"), "text/html; charset=utf-8")
        else:
            self._send(404, b"Not found", "text/plain")

    def do_POST(self) -> None:
        if self.path not in ("/api/chat", "/api/chat/stream"):
            self._send(404, b"Not found", "text/plain")
            return
        try:
            request = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            message = str(request.get("message", "")).strip()
            if not message:
                raise ValueError("Empty message")
            session, user_id = request.get("session"), str(request.get("user_id") or "demo-amaka")
            if self.path == "/api/chat/stream":
                self._stream(message, session, user_id)
                return
            body = chat(message, session, user_id)
            self._send(200, json.dumps(body, ensure_ascii=False, default=str).encode("utf-8"), "application/json")
        except Exception as error:  # noqa: BLE001 (show any problem on the page instead of hanging)
            self._send(500, json.dumps({"error": f"{type(error).__name__}: {error}"}).encode("utf-8"), "application/json")

    def _stream(self, message: str, session: str | None, user_id: str) -> None:
        """Server-sent events: the response stays open and each event is written and flushed at once.

        No Content-Length: the length is unknown until the reply is finished, so the connection
        closes when the stream ends (http.server speaks HTTP/1.0 by default, which allows that).
        """
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()

        gone = False   # the browser closed the page: stop writing, but let the agent finish its turn

        def write(event_type: str, data: dict) -> None:
            nonlocal gone
            if gone:
                return
            try:
                self.wfile.write(f"event: {event_type}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"
                                 .encode())
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                gone = True

        try:
            chat_stream(message, session, user_id, write)
        except Exception as error:  # noqa: BLE001 (headers are sent: report it as an event, not a second response)
            write("error", {"error": f"{type(error).__name__}: {error}"})

    def log_message(self, format: str, *args) -> None:  # keep the terminal quiet apart from our own lines
        pass


def _model_name() -> str:
    from src.connections.claude import describe
    return describe("agent")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8501)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"Navigator test page on http://127.0.0.1:{args.port}  (model: {_model_name()}). Ctrl+C to stop.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
