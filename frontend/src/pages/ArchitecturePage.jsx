// Architecture page: how the Navigator is put together, at three depths.
// - System architecture: two overview pictures (Layers; Build, store, serve), each can be played step by
//   step, and every part (engineering detail)
// - Solution architecture: who it is for, the need, the capabilities, the services, the value
// - Request flows: one request at a time, lighting up the parts it uses on the detailed map
// - Decisions: the one-table summary of every decision record, read from docs/decisions/at-a-glance.md
import { useEffect, useMemo, useState } from "react";
import decisionsMarkdown from "../../../docs/decisions/at-a-glance.md?raw";
import { DetailDiagram, ZoomPane } from "../architecture/Diagrams.jsx";
import { ColumnsDiagram, LayersDiagram, OVERVIEW_STAGES } from "../architecture/Overview.jsx";
import { flows } from "../architecture/flows.js";
import { I, Island, Plate } from "../components/ui.jsx";
import "../architecture/architecture.css";

const TABS = [
  ["system", "System architecture"],
  ["solution", "Solution architecture"],
  ["flows", "Request flows"],
  ["decisions", "Decisions"],
];

const reducedMotion = () => typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

function Tabs({ items, value, onChange, label, small }) {
  return (
    <div className={`arch-tabs ${small ? "small" : ""}`} role="tablist" aria-label={label}>
      {items.map(([key, text]) => (
        <button key={key} type="button" role="tab" aria-selected={value === key} className={value === key ? "on" : ""}
                onClick={() => onChange(key)}>{text}</button>
      ))}
    </div>
  );
}

// plays a list of steps: Play / Pause, step back and forward, reset, speed
function usePlayer(count, { autoplay = false, loop = false, ms = 2600 } = {}) {
  const [index, setIndex] = useState(autoplay ? 0 : -1);
  const [playing, setPlaying] = useState(autoplay && !reducedMotion());
  const [speed, setSpeed] = useState(1);
  useEffect(() => {
    if (!playing) return undefined;
    const timer = setTimeout(() => {
      setIndex((i) => {
        if (i + 1 < count) return i + 1;
        if (loop) return 0;
        setPlaying(false);
        return i;
      });
    }, (index < 0 ? 300 : ms) / speed);
    return () => clearTimeout(timer);
  }, [playing, index, count, loop, ms, speed]);
  const reset = () => { setPlaying(false); setIndex(-1); };
  return { index, setIndex, playing, setPlaying, speed, setSpeed, reset };
}

function PlayerControls({ player, count }) {
  const { index, setIndex, playing, setPlaying, speed, setSpeed, reset } = player;
  return (
    <div className="player">
      <button type="button" className="btn primary small" onClick={() => {
        if (!playing && index >= count - 1) setIndex(-1);
        setPlaying(!playing);
      }}>{playing ? "Pause" : "Play"}</button>
      <button type="button" className="btn quiet small" disabled={index <= 0} onClick={() => { setPlaying(false); setIndex(index - 1); }}>Step back</button>
      <button type="button" className="btn quiet small" disabled={index >= count - 1} onClick={() => { setPlaying(false); setIndex(index + 1); }}>Step forward</button>
      <button type="button" className="btn quiet small" onClick={reset}>Reset</button>
      <div className="seg" role="group" aria-label="Speed">
        {[0.5, 1, 2].map((s) => (
          <button key={s} type="button" className={speed === s ? "on" : ""} aria-pressed={speed === s} onClick={() => setSpeed(s)}>{s}x</button>
        ))}
      </div>
    </div>
  );
}

// ---------- System architecture ----------

const SYSTEM_VIEWS = {
  layers: ["Layers", "Top to bottom: who asks, the part we built, the AI it rents, the checked knowledge, and where that knowledge came from."],
  columns: ["Build, store, serve", "Left to right: what was built once, the checked knowledge it became, and what happens for every question."],
  detail: ["Engineering detail", "Each box is a real part of the code; dashed boxes are outside services or work done once. The Request flows tab lights up the parts each request uses."],
};

function SystemView() {
  const [view, setView] = useState("layers");
  const player = usePlayer(OVERVIEW_STAGES.length, { loop: true, ms: 3000 });
  const stage = OVERVIEW_STAGES[player.index];
  const Overview = view === "columns" ? ColumnsDiagram : LayersDiagram;
  return (
    <>
      <Tabs small label="System architecture views" value={view} onChange={setView}
            items={Object.entries(SYSTEM_VIEWS).map(([key, [name]]) => [key, name])} />
      {view !== "detail" && (
        <div className="trace-bar">
          <PlayerControls player={player} count={OVERVIEW_STAGES.length} />
          <p className="trace-text" aria-live="polite">
            {stage ? <><b>{player.index + 1} of {OVERVIEW_STAGES.length}.</b> {stage.text}</> : "Press Play to follow one question through the system."}
          </p>
        </div>
      )}
      <Plate style={{ padding: 18 }}>
        <div className="diagram-head">
          <h2>{view === "detail" ? "Every part, and how they connect" : "System architecture"}</h2>
          <p>{SYSTEM_VIEWS[view][1]}</p>
        </div>
        <ZoomPane key={view} label="Architecture diagram">
          {view === "detail" ? <DetailDiagram /> : <Overview stage={player.index} />}
        </ZoomPane>
        <p className="diagram-foot">
          {view === "detail"
            ? "Versions from requirements.txt and package.json. The website and server run on this computer today; the cloud services are reached over encrypted connections."
            : "Highlighted: the part we built. Dashed: rented services, the cloud database and work done once before launch. Connections to the cloud services are encrypted."}
        </p>
      </Plate>
    </>
  );
}

// ---------- Solution architecture ----------

const SOLUTION = [
  { title: "Who uses it", items: [
    ["Founders in Nigeria", "Starting a zobo drinks business, an online store or a retail pharmacy, in Lagos or Oyo, on a phone or a computer, in English or Nigerian Pidgin."],
    ["An adviser", "Takes over when a person asks for one (a handoff note today, no live adviser yet)."],
  ] },
  { title: "The need", items: [
    ["Which licences, in what order", "Registrations depend on each other across different regulators; missing one blocks the next."],
    ["Answers you can check", "Every fact traced to the official page it came from, with the date it was read."],
    ["In their own words", "English or Pidgin, without legal language."],
  ] },
  { title: "What it does", items: [
    ["Plans the steps", "The knowledge graph gives the registrations and their order; code, not the AI, does the ordering."],
    ["Explains each step", "Search over checked summaries gives the details: documents, fees, timelines, with citations."],
    ["Keeps a checklist", "Saves the plan, progress and reminders, always after a yes."],
    ["Hands over to a person", "When asked, or when it cannot help."],
    ["Shows what it used", "Tokens, cache and estimated cost per message (the Usage page)."],
  ] },
  { title: "Services behind it", dashed: true, items: [
    ["Amazon Bedrock", "Claude Haiku 5.5 runs the conversation; Cohere Embed v4 matches by meaning; Claude Sonnet 5.5 drew the graph once."],
    ["Neo4j AuraDB", "The knowledge graph and the 95 search passages, in one cloud database."],
    ["This computer", "The website, the server and the saved checklists, today. AWS AgentCore is the planned home."],
  ] },
  { title: "The value", items: [
    ["Fewer missed steps", "Measured: with the graph, 1 answer in 60 left out a required registration; without it, 12 in 60."],
    ["Cited answers", "Measured: every graph link and search passage carries its source."],
    ["Time saved for founders", "Not measured yet: there are no real users. Needs a pilot.", true],
  ] },
];

const SAFETY = [
  ["Nothing changes without a yes", "Saving, marking a step done and reminders pause the agent in code until the person says yes."],
  ["The AI cannot change the database", "It calls eighteen tools. One lets it write its own graph query, which is checked and run read-only; what a user types cannot change what the database does."],
  ["Each person sees only their own plan", "The user id comes from the session, never from the AI."],
  ["Facts come from checked records", "The graph holds only what the summaries state; the summaries were checked against the official pages."],
  ["Failures are explained, not hidden", "A failed tool or model call gives a short apology and the offer of a person."],
];

function SolutionView() {
  return (
    <>
      <div className="solution">
        {SOLUTION.map((col) => (
          <section key={col.title} className={`solution-col ${col.dashed ? "dashed" : ""}`}>
            <div className="eyebrow">{col.title}</div>
            {col.items.map(([name, text, unconfirmed]) => (
              <div key={name} className="solution-card">
                <b>{name}</b>
                <span>{text}</span>
                {unconfirmed && <em className="unconfirmed">Needs confirmation</em>}
              </div>
            ))}
          </section>
        ))}
      </div>
      <Plate style={{ padding: "20px 22px" }}>
        <h2 className="safety-title"><I n="shield-check" /> How the Navigator stays safe</h2>
        <div className="safety">
          {SAFETY.map(([name, text]) => (
            <div key={name}><b>{name}</b><span>{text}</span></div>
          ))}
        </div>
      </Plate>
    </>
  );
}

// ---------- Request flows ----------

function FlowsView() {
  const [flowId, setFlowId] = useState(flows[0].id);
  const flow = flows.find((f) => f.id === flowId);
  const player = usePlayer(flow.steps.length);
  const step = flow.steps[player.index];
  useEffect(() => { player.reset(); }, [flowId]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <>
      <div className="trace-bar">
        <label className="flow-pick">
          <span>Flow</span>
          <select id="flow-select" value={flowId} onChange={(e) => setFlowId(e.target.value)}>
            {flows.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
          </select>
        </label>
        <PlayerControls player={player} count={flow.steps.length} />
      </div>
      <p className="flow-summary"><b>{flow.name}.</b> {flow.summary}</p>
      <ol className="step-chips">
        {flow.steps.map((s, i) => (
          <li key={s.text}>
            <button type="button" className={i === player.index ? "on" : i < player.index ? "done" : ""}
                    onClick={() => { player.setPlaying(false); player.setIndex(i); }} aria-label={`Step ${i + 1}`}>{i + 1}</button>
          </li>
        ))}
      </ol>
      <p className="trace-text" aria-live="polite">
        {step ? <><b>Step {player.index + 1}.</b> {step.text}</> : "Press Play, Step forward or a step number."}
      </p>
      <Plate style={{ padding: 18 }}>
        <ZoomPane label={`${flow.name}, traced on the detailed map`}>
          <DetailDiagram active={step ?? null} />
        </ZoomPane>
      </Plate>
    </>
  );
}

// ---------- Decisions ----------

function parseDecisions(markdown) {
  return markdown.split("\n")
    .filter((line) => line.startsWith("| ["))
    .map((line) => {
      const cells = line.slice(1, -1).split(" | ").map((c) => c.trim());
      return { number: cells[0].match(/\[(\d+)\]/)?.[1], did: cells[1], could: cells[2], why: cells[3] };
    });
}

function DecisionsView() {
  const rows = useMemo(() => parseDecisions(decisionsMarkdown), []);
  return (
    <Plate style={{ padding: 0 }}>
      <div className="decisions-head">
        <h2>Every decision, in one table</h2>
        <p>{rows.length} decision records. The full reasoning, alternatives and evidence are in docs/decisions/.</p>
      </div>
      <div className="decisions-scroll">
        <table className="decisions">
          <thead><tr><th>ADR</th><th>What we did</th><th>What we could have done</th><th>Why ours</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.number}><td className="mono">{r.number}</td><td>{r.did}</td><td>{r.could}</td><td>{r.why}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
    </Plate>
  );
}

// ---------- page ----------

const tabFromHash = () => {
  const hash = window.location.hash.slice(1);
  return TABS.some(([key]) => key === hash) ? hash : "system";
};

export default function ArchitecturePage() {
  const [tab, setTab] = useState(tabFromHash);
  useEffect(() => {
    const onHash = () => setTab(tabFromHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  const choose = (key) => { setTab(key); window.history.replaceState(null, "", `#${key}`); };
  return (
    <div className="page">
      <Island />
      <main className="wrap arch">
        <header className="usage-head" style={{ marginBottom: 18 }}>
          <div>
            <span className="eyebrow">How it is built</span>
            <h1>Navigator architecture</h1>
            <p>Start with the system architecture, a simple picture of how the Navigator is put together. The solution
              architecture shows who it is for and why; request flows follow one request through every part.</p>
          </div>
        </header>
        <Tabs label="Architecture views" value={tab} onChange={choose} items={TABS} />
        <div className="arch-body">
          {tab === "system" && <SystemView />}
          {tab === "solution" && <SolutionView />}
          {tab === "flows" && <FlowsView />}
          {tab === "decisions" && <DecisionsView />}
        </div>
      </main>
    </div>
  );
}
