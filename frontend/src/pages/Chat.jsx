// The conversation with the agent. Each message goes to the server, which streams the reply back as
// AG-UI events: tool activity first ("Planning your steps..."), then the reply word by word, then the
// final result (reply, yes/no question, tools, graph). The right-hand column shows the user's path and
// what this conversation has used.
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { getChecklist, getConversationUsage, runAgent } from "../api.js";
import ConfirmCard from "../components/ConfirmCard.jsx";
import GraphView from "../components/GraphView.jsx";
import Markdown from "../components/Markdown.jsx";
import { AdviserCard, I, Island, Plate, STEP_ICON, StatusIcon } from "../components/ui.jsx";
import { useApp } from "../state.jsx";
import { suggestReply } from "../suggest.js";

const TOOL_LABELS = {
  plan_steps: "Planning your steps", get_requirements: "Checking what you need", get_dependencies: "Checking what comes first",
  explain_path: "Tracing why one step comes first", vector_search: "Reading the official sources",
  look_up_fees: "Looking up the checked fees", read_official_source: "Reading the cited official page",
  search_official_documents: "Searching the official documents", query_graph: "Asking the graph (read-only query)",
  amount_check: "Holding back an amount it could not confirm",
  save_checklist: "Preparing your checklist", get_checklist: "Opening your checklist", update_progress: "Updating your progress",
  set_reminder: "Preparing a reminder", handoff_to_human: "Passing you to an adviser", agent_error: "Something went wrong",
};
const STATUS_WORDS = { needs_confirmation: "waiting for your yes", saved: "saved", updated: "updated", reminder_set: "set",
  not_confirmed: "not changed", handed_off: "handed over", found: "found", not_found: "none yet", error: "failed",
  tool_failed: "failed", not_in_checklist: "not in your checklist", invalid_date: "date not valid",
  held_back: "held back", refused: "refused" };
const SUGGESTIONS = {
  english: ["I want to start selling packaged zobo in Ibadan. What do I need, and in what order?",
            "How much does NDPC registration cost for an online store with about 500 customers?",
            "Why do I need a Tax ID before the NAFDAC inspection?",
            "Can I open a pharmacy inside a market in Lagos?"],
  pidgin: ["Abeg, wetin I need to open pharmacy for Lagos?", "I don finish my CAC registration. Wetin remain?",
           "How long NAFDAC go take before dem give my zobo number?"],
};

const uid = () => (crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}${Math.random()}`);
const label = (tool) => TOOL_LABELS[tool] || tool;
const withoutQuestion = (reply, question) =>
  question && reply.endsWith(question) ? reply.slice(0, -question.length).trim() : reply;

function Activity({ tools }) {
  if (!tools.length) return null;
  return (
    <div className="activity">
      {tools.map((tool, i) => <span key={i} className="activity-chip"><span className="pulse" />{label(tool)}…</span>)}
    </div>
  );
}

function AgentMessage({ message, onRetry }) {
  const [details, setDetails] = useState(false);
  const [graph, setGraph] = useState(false);
  const final = message.final;
  let text = final ? withoutQuestion(final.reply, final.question) : message.text;
  if (final && !text && final.question) {   // the whole reply is the yes/no question, shown in the card below
    text = /^Make I\b/.test(final.question) ? "Abeg check am, then answer for the card below." : "Please check this and answer in the card below.";
  }
  return (
    <div className="msg-agent">
      <span className="who"><I n="path" /></span>
      <div className="body">
        {message.streaming && <Activity tools={message.activity || []} />}
        {message.streaming && !text && !(message.activity || []).length && <div className="thinking">Thinking<span className="dots" /></div>}
        {text && <Markdown text={text} />}
        {message.streaming && text && <span className="caret" />}
        {message.error && (
          <div className="note error-note"><I n="warning-circle" />
            <span>{message.error} <button className="link-button" onClick={onRetry}>Try again</button></span>
          </div>
        )}
        {final && (
          <div className="answer-footer">
            {final.graph && (
              <button className="chip-button" onClick={() => setGraph(!graph)} aria-expanded={graph}>
                <I n="tree-structure" />{graph ? "Hide the graph" : "Show the graph"}
              </button>
            )}
            <button className="chip-button" onClick={() => setDetails(!details)} aria-expanded={details}>
              <I n="wrench" />How I answered{final.seconds != null ? ` · ${final.seconds}s` : ""}
            </button>
          </div>
        )}
        {final && graph && final.graph && <Plate style={{ padding: 16 }} outerStyle={{ marginTop: 10 }}><div className="graph-title">{final.graph.title}</div><GraphView graph={final.graph} /></Plate>}
        {final && details && (
          <div className="details">
            {final.tools.length === 0 && <div>No tools: answered from the conversation so far.</div>}
            {final.tools.map((t, i) => (
              <div key={i}>
                <div className={`detail-row ${t.status === "error" || t.tool === "agent_error" ? "bad" : ""}`}>
                  <span className="mono">{t.tool}</span><span>{label(t.tool)}</span>
                  <span className="detail-status">{STATUS_WORDS[t.status] || t.status || "done"}</span>
                </div>
                {/* the query the agent wrote for itself: checked, and run read-only (ADR 0024) */}
                {t.tool === "query_graph" && t.inputs?.cypher && <pre className="detail-query">{t.inputs.cypher}</pre>}
              </div>
            ))}
            <div className="detail-model">Model: {final.model}</div>
          </div>
        )}
      </div>
    </div>
  );
}

// "Your path": the latest plan in this conversation, or else the saved checklist.
function PathPanel({ graph, saved }) {
  const steps = graph?.nodes || [];
  return (
    <Plate style={{ padding: 22 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 10 }}>
        <div style={{ minWidth: 0 }}>
          <div style={{ color: "var(--ink-3)", fontSize: 13 }}>{graph ? graph.title.replace(/^Your plan: /, "") : "No plan yet"}</div>
          <h3 style={{ fontSize: 22, marginTop: 2 }}>Your path</h3>
        </div>
        {saved ? <span className="tag ready"><I n="check" />Saved</span> : <span className="tag unstated"><I n="circle-dashed" />Not saved yet</span>}
      </div>
      {steps.length === 0 ? (
        <div style={{ color: "var(--ink-2)", fontSize: 14, marginTop: 12 }}>Ask what your business needs. The steps appear here, in order.</div>
      ) : (
        <div style={{ display: "grid", gap: 2, marginTop: 14 }}>
          {steps.map((s, i) => (
            <div key={s.id} className="path-mini" style={{ borderTop: i ? "1px solid var(--hair)" : "none" }}>
              <StatusIcon s={s.recurring ? "yearly" : STEP_ICON[s.status]} />
              <div style={{ flex: 1, minWidth: 0 }}>
                <div className="path-mini-name">{s.label}</div>
                <div className="path-mini-sub">{s.recurring ? "Every year" : { done: "Done", ready: "Do next", blocked: "Waiting", order_not_stated: "Order not stated in the sources" }[s.status]}</div>
              </div>
            </div>
          ))}
        </div>
      )}
      <Link to="/path" className="btn quiet small" style={{ marginTop: 14 }}>Open my path</Link>
    </Plate>
  );
}

const money = (value) => value == null ? "–" : value < 0.01 ? `$${value.toFixed(4)}` : `$${value.toFixed(3)}`;
const count = (n) => new Intl.NumberFormat("en").format(n || 0);

function UsagePanel({ usage }) {
  if (!usage || !usage.messages.length) return null;
  const t = usage.totals;
  return (
    <Plate style={{ padding: 20 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <div style={{ fontWeight: 600 }}>This conversation</div>
        <I n="gauge" style={{ fontSize: 20, color: "var(--ink-3)" }} />
      </div>
      <div className="usage-mini">
        <div><span>Messages</span><b>{usage.messages.length}</b></div>
        <div><span>Tokens in</span><b>{count(t.input_tokens)}</b></div>
        <div><span>From the cache</span><b>{count(t.cache_read_tokens)}</b></div>
        <div><span>Tokens out</span><b>{count(t.output_tokens)}</b></div>
        <div><span>Model calls</span><b>{count(t.model_calls)}</b></div>
        <div><span>Estimated cost</span><b>{money(usage.cost_usd)}</b></div>
      </div>
      <div className="usage-mini-note">{usage.price_source}. <Link to="/admin/usage" className="link">All usage</Link></div>
    </Plate>
  );
}

export default function Chat() {
  const { userId, language, chat, setChat, newChat } = useApp();
  const [draft, setDraft] = useState("");
  const [running, setRunning] = useState(false);
  const [checklist, setChecklist] = useState(null);
  const [checklistLoading, setChecklistLoading] = useState(true);
  const [usage, setUsage] = useState(null);
  const [params, setParams] = useSearchParams();
  const scroller = useRef(null);
  const input = useRef(null);
  const chatRef = useRef(chat);
  chatRef.current = chat;
  const userRef = useRef(userId);   // who is on screen now: a reply can finish after a switch
  userRef.current = userId;
  const handled = useRef(null);

  const refresh = useCallback((threadId) => {
    setChecklistLoading(true);
    getChecklist(userId).then(setChecklist).catch(() => setChecklist(null)).finally(() => setChecklistLoading(false));
    if (threadId) getConversationUsage(threadId).then(setUsage).catch(() => setUsage(null));
    else setUsage(null);
  }, [userId]);

  useEffect(() => { refresh(chat.threadId); }, [refresh, chat.threadId]);
  useEffect(() => { scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: "smooth" }); }, [chat.messages]);

  const send = useCallback(async (raw) => {
    const text = raw.trim().slice(0, 2000);
    if (!text || running) return;
    const agentId = uid();
    setRunning(true);
    setChat((prev) => ({ ...prev, messages: [...prev.messages, { id: uid(), from: "user", text },
                                              { id: agentId, from: "agent", streaming: true, text: "", activity: [] }] }));
    const update = (change) => setChat((prev) => ({ ...prev, messages: prev.messages.map((m) => (m.id === agentId ? change(m) : m)) }));
    let threadId = chatRef.current.threadId;
    await runAgent({
      threadId, text, userId, language,
      onEvent: (event) => {
        if (event.type === "RUN_STARTED" && event.threadId) {
          threadId = event.threadId;
          setChat((prev) => ({ ...prev, threadId: event.threadId }));
        } else if (event.type === "TEXT_MESSAGE_CONTENT") {
          update((m) => ({ ...m, text: m.text + event.delta }));
        } else if (event.type === "TOOL_CALL_START") {
          update((m) => ({ ...m, activity: [...m.activity, event.toolCallName] }));
        } else if (event.type === "CUSTOM" && event.name === "navigator.result") {
          update((m) => ({ ...m, final: event.value }));
        } else if (event.type === "RUN_ERROR") {
          update((m) => ({ ...m, error: event.code === "ACCESS_DENIED" ? `${event.message} Start a new conversation.` : event.message }));
        }
      },
    });
    update((m) => ({ ...m, streaming: false }));
    setRunning(false);
    if (userRef.current === userId) refresh(threadId);   // else the old user's checklist would show for the new one
  }, [running, setChat, userId, language, refresh]);

  // links from other pages: /chat?say=... sends a message, /chat?draft=... fills the box
  useEffect(() => {
    const say = params.get("say");
    const prefill = params.get("draft");
    if (prefill) { setDraft(prefill); setParams({}, { replace: true }); input.current?.focus(); }
    if (say && handled.current !== say && !running) {
      handled.current = say;
      setParams({}, { replace: true });
      send(say);
    }
  }, [params, setParams, send, running]);

  const submit = (event) => {
    event.preventDefault();
    if (!draft.trim() || running) return;
    send(draft);
    setDraft("");
  };

  const messages = chat.messages;
  const last = messages[messages.length - 1];
  const pending = !running && last?.from === "agent" && last.final?.question ? last.final.question : null;
  // a saved checklist carries the user's progress, so it wins; before saving, show the latest plan in the chat
  const latestPlan = [...messages].reverse().find((m) => m.final?.graph?.kind === "plan")?.final.graph;
  const panelGraph = checklist?.status === "found" ? checklist.graph : latestPlan;
  const retry = () => {
    const lastUser = [...messages].reverse().find((m) => m.from === "user");
    if (lastUser) send(lastUser.text);
  };
  const suggestions = language === "pidgin" ? SUGGESTIONS.pidgin : [...SUGGESTIONS.english.slice(0, 3), SUGGESTIONS.pidgin[0]];
  // the suggested next message: shown while the box is empty, wait for the checklist so its next step is current
  const suggestion = running || checklistLoading || draft ? null : suggestReply({
    messages, pending, steps: checklist?.status === "found" ? checklist.checklist.steps : null,
    hasPlan: Boolean(latestPlan), language, first: suggestions[0],
  });
  const takeSuggestion = () => { setDraft(suggestion); input.current?.focus(); };
  const onKeyDown = (event) => {
    if (event.key === "Tab" && !event.shiftKey && suggestion) {
      event.preventDefault();
      takeSuggestion();
    }
  };

  return (
    <div className="page chat-page">
      <Island />
      <div className="chat-grid">
        <div className="chat-main">
          <div ref={scroller} className="chat-scroll">
            <div className="chat-column">
              {messages.length === 0 && (
                <div className="chat-empty">
                  <span className="eyebrow">Ask Navigator</span>
                  <h1>What are you starting?</h1>
                  <p>Tell me your business and your state. I will list the registrations and licences you need, in order, with the official source for each. I cover packaged food and drinks (like zobo), online stores and retail pharmacies, in Lagos and Oyo. You can write in English or Pidgin.</p>
                  <div className="suggestions">
                    {suggestions.map((s) => <button key={s} className="suggestion" onClick={() => send(s)}>{s}</button>)}
                  </div>
                </div>
              )}
              {messages.map((m) => m.from === "user"
                ? <div key={m.id} className="msg-user">{m.text}</div>
                : <AgentMessage key={m.id} message={m} onRetry={retry} />)}
              {pending && <div className="confirm-wrap"><ConfirmCard question={pending} disabled={running} onAnswer={send} /></div>}
            </div>
          </div>
          <div className="composer-wrap">
            <form className="composer" onSubmit={submit}>
              <input id="message" ref={input} value={draft} onChange={(e) => setDraft(e.target.value)} onKeyDown={onKeyDown} maxLength={2000}
                     placeholder={suggestion || (pending ? "Answer yes or no, or ask something else" : "Ask about a registration, a fee or your next step")}
                     aria-label="Your message" aria-describedby={suggestion ? "suggestion-hint" : undefined} autoComplete="off" />
              {suggestion && (
                <button type="button" className="tab-hint" onClick={takeSuggestion} title="Put the suggestion in the box">
                  <kbd>Tab</kbd><span className="tab-hint-touch">Use</span>
                  <span id="suggestion-hint" className="visually-hidden">Suggested message. Press Tab to put it in the box, then Enter to send.</span>
                </button>
              )}
              <span className="lang" title="Change it in the menu at the top"><I n="translate" />{{ auto: "Auto", english: "English", pidgin: "Pidgin" }[language]}</span>
              <button className="send" type="submit" disabled={!draft.trim() || running} aria-label="Send"><I n="arrow-up" /></button>
            </form>
            <div className="composer-row">
              <span className="fineprint">Answers come from official sources read in October 2026. Confirm with the regulator before you pay.</span>
              {messages.length > 0 && <button className="link-button" onClick={newChat} disabled={running}><I n="plus" /> New conversation</button>}
            </div>
          </div>
        </div>
        <aside className="chat-aside">
          <PathPanel graph={panelGraph} saved={checklist?.status === "found"} />
          <UsagePanel usage={usage} />
          <AdviserCard />
        </aside>
      </div>
    </div>
  );
}
