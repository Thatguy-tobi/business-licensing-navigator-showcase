// "Your path": the user's saved checklist, re-planned with their progress (GET /api/checklist).
// Changes still go through the agent: "Mark as done" and "Set a reminder" open the chat, where the
// agent asks the user to confirm before anything is saved.
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { getChecklist } from "../api.js";
import GraphView from "../components/GraphView.jsx";
import { AdviserCard, Cite, I, Island, Plate, STEP_ICON, StatusIcon } from "../components/ui.jsx";
import { nextStep, reminderDate, splitReminders } from "../plan.js";
import { useApp } from "../state.jsx";

// "Tax ID (national Tax ID and Lagos taxpayer ID) (summary); S3: Nigeria Revenue Service, ..." -> "Tax ID summary, S3"
export function shortCite(cite) {
  if (!cite) return null;
  const [summary, source] = cite.split("; ");
  const name = summary.replace(/\s*\(summary\)$/, "").replace(/\s*\(.*\)\s*$/, "").split(/\s+(?:registration|business)\b/i)[0];
  const code = source ? source.split(":")[0] : "";
  return [name && `${name} summary`, code].filter(Boolean).join(", ");
}

const ChipCite = ({ cite }) => (cite ? <span title={cite}><Cite>{shortCite(cite)}</Cite></span> : null);

const PROFILE_WORDS = {
  is_company: ["Company (Ltd)", "Business name"], collects_personal_data: ["Keeps customer records", "No customer records"],
  has_premises: ["Has premises", "No premises"], pharmacist_owned: ["Pharmacist-owned", "Not pharmacist-owned"],
};

function profileLine(checklist, profile) {
  const parts = [`${checklist.business_types.join(" and ")} in ${checklist.state}.`];
  for (const [key, [yes, no]] of Object.entries(PROFILE_WORDS)) {
    if (profile?.[key] === true) parts.push(`${yes}.`);
    if (profile?.[key] === false) parts.push(`${no}.`);
  }
  return parts.join(" ");
}

const TAG = { blocked: "blocked", order_not_stated: "unstated", ready: "ready", done: "done" };

function StepRow({ step }) {
  const waiting = step.waiting_for?.length ? `After ${step.waiting_for.join(", ")}` : null;
  const tag = step.status === "order_not_stated" ? "Order not stated" : step.status === "ready" ? "Ready" : waiting;
  const lines = [
    step.status === "blocked" && step.waiting_for?.length && `Waiting for: ${step.waiting_for.join("; ")}.`,
    step.status === "order_not_stated" && "The sources do not say what must come first, so ask the regulator before you apply.",
    step.only_if && `Only if: ${step.only_if}.`,
    step.note,
  ].filter(Boolean);
  return (
    <div className="path-row">
      <StatusIcon s={step.recurring ? "yearly" : STEP_ICON[step.status]} />
      <div style={{ minWidth: 0 }}>
        <div className="path-row-name">{step.name}</div>
        <div className="path-row-reg">{step.regulators.join(" and ")}</div>
        {lines.map((line, i) => <div key={i} className="path-row-line">{line}</div>)}
        <div className="cites"><ChipCite cite={step.cite} /></div>
      </div>
      {tag && !step.recurring && step.status !== "done" && <span className={`tag ${TAG[step.status] || "blocked"}`}>{tag}</span>}
    </div>
  );
}

const Divider = () => <div style={{ height: 1, background: "var(--hair)" }} />;

function NextUp({ step, steps }) {
  const navigate = useNavigate();
  const members = step.name.split(" OR ");
  // why this step comes first: the reasons later steps give for needing it
  const unlocks = steps.flatMap((s) => (s.must_come_first || []).filter((need) => members.includes(need.name))
    .map((need) => ({ ...need, step: s.name }))).slice(0, 2);
  const needs = step.must_come_first || [];
  return (
    <Plate style={{ padding: 28, background: "linear-gradient(150deg, var(--accent-soft), var(--surface) 55%)" }}>
      <div style={{ display: "flex", gap: 16 }}>
        <StatusIcon s={STEP_ICON[step.status]} />
        <div style={{ flex: 1, minWidth: 0 }}>
          <span className="tag ready">{step.status === "order_not_stated" ? "You can ask about this now" : "Next up"}</span>
          <h2 className="next-title">{step.name}</h2>
          <div style={{ color: "var(--ink-3)", fontSize: 13.5 }}>{step.regulators.join(" and ")}</div>
          <div className="two-col" style={{ gap: 22, marginTop: 20 }}>
            <div>
              <div className="next-label">What it needs first</div>
              <div className="next-text">{needs.length ? needs.map((n) => n.name).join(", ") : "Nothing: the sources say it is a starting point, or do not say what comes first."}</div>
              {needs[0] && <div className="next-text muted">{needs[0].reason}</div>}
              <div className="cites"><ChipCite cite={needs[0]?.cite || step.cite} /></div>
            </div>
            <div>
              <div className="next-label">Why now</div>
              {unlocks.length ? unlocks.map((u, i) => (
                <div key={i} style={{ marginBottom: 8 }}>
                  <div className="next-text">{u.step}: {u.reason}</div>
                  <div className="cites"><ChipCite cite={u.cite} /></div>
                </div>
              )) : <div className="next-text">{step.note || "It is the next step your sources put in order for this business."}</div>}
            </div>
          </div>
          <div style={{ display: "flex", gap: 8, marginTop: 22, flexWrap: "wrap" }}>
            <button className="btn primary small" onClick={() => navigate(`/chat?say=${encodeURIComponent(`I have finished ${members[0]}.`)}`)}>
              Mark as done<span className="nest"><I n="check" /></span>
            </button>
            <button className="btn quiet small" onClick={() => navigate(`/chat?draft=${encodeURIComponent(`Set a reminder for ${members[0]} on `)}`)}>
              <I n="bell-simple" style={{ marginRight: 6 }} />Set a reminder
            </button>
            <button className="btn quiet small" onClick={() => navigate(`/chat?say=${encodeURIComponent(`How do I get ${members[0]}, and how much does it cost?`)}`)}>
              <I n="question" style={{ marginRight: 6 }} />How do I do it?
            </button>
          </div>
        </div>
      </div>
    </Plate>
  );
}

// The next three reminders; the Reminders page has them all.
function Reminders({ reminders }) {
  const { upcoming } = splitReminders(reminders);
  return (
    <Plate style={{ padding: 20 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <div style={{ fontWeight: 600 }}>Coming up</div>
        <Link to="/reminders" className="link-button">All reminders<I n="caret-right" /></Link>
      </div>
      {upcoming.length === 0 && <div style={{ color: "var(--ink-2)", fontSize: 14, marginTop: 10 }}>No reminders coming up. Ask in the chat, for example "Remind me about the Tax ID next Friday".</div>}
      {upcoming.slice(0, 3).map((r) => {
        const date = reminderDate(r);
        return (
          <div key={r.id} className="reminder">
            <div className="reminder-date">
              <div>{date.toLocaleDateString("en-GB", { month: "short" }).toUpperCase()}</div>
              <div>{date.getDate()}</div>
            </div>
            <div style={{ minWidth: 0 }}>
              <div style={{ fontWeight: 560, fontSize: 14.5 }}>{r.step}</div>
              <div style={{ color: "var(--ink-3)", fontSize: 12.5 }}>{date.getFullYear()}. {r.note ? `${r.note}. ` : ""}Mock reminder, nothing is sent.</div>
            </div>
          </div>
        );
      })}
      {upcoming.length > 3 && <div style={{ color: "var(--ink-3)", fontSize: 12.5, marginTop: 10 }}>and {upcoming.length - 3} more</div>}
    </Plate>
  );
}

function AskBox() {
  const navigate = useNavigate();
  const [text, setText] = useState("");
  const submit = (event) => {
    event.preventDefault();
    if (text.trim()) navigate(`/chat?say=${encodeURIComponent(text.trim())}`);
  };
  return (
    <Plate style={{ padding: 20 }}>
      <div style={{ fontWeight: 600 }}>Ask about your path</div>
      <div style={{ color: "var(--ink-2)", fontSize: 14, margin: "2px 0 14px" }}>Try "Why the Tax ID before NAFDAC?" or "How much is the premises fee?"</div>
      <form className="composer small-composer" onSubmit={submit}>
        <input id="path-question" value={text} onChange={(e) => setText(e.target.value)} placeholder="Ask a question" aria-label="Ask about your path" maxLength={2000} />
        <button className="send" type="submit" disabled={!text.trim()} aria-label="Ask"><I n="arrow-up" /></button>
      </form>
    </Plate>
  );
}

export default function PathPage() {
  const { userId } = useApp();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [attempt, setAttempt] = useState(0);   // bumped by "Try again"

  useEffect(() => {
    setData(null);
    setError(null);
    getChecklist(userId).then(setData).catch((e) => setError(e.message));
  }, [userId, attempt]);

  const plan = data?.status === "found" ? data.checklist : null;
  const steps = plan?.steps || [];
  const done = steps.filter((s) => s.status === "done");
  const next = nextStep(steps);
  const later = steps.filter((s) => s !== next && s.status !== "done" && !s.recurring);
  const yearly = steps.filter((s) => s.recurring && s.status !== "done");

  return (
    <div className="page">
      <Island />
      <div className="wrap path-grid">
        <main style={{ minWidth: 0 }}>
          <h1 className="page-title">Your path</h1>
          {!data && !error && <div className="loading-block">Loading your checklist…</div>}
          {error && (
            <div className="note error-note">
              <I n="warning-circle" />
              <span>{error}</span>
              <button type="button" className="btn quiet small" style={{ marginLeft: "auto" }}
                      onClick={() => setAttempt((n) => n + 1)}>Try again</button>
            </div>
          )}
          {data?.status === "not_found" && (
            <Plate style={{ padding: 28 }} outerStyle={{ marginTop: 24 }}>
              <h2 style={{ fontSize: 24 }}>No checklist saved yet</h2>
              <p style={{ color: "var(--ink-2)", maxWidth: "60ch" }}>Tell Navigator about your business. It works out the registrations you need, in order, and saves them here once you say yes.</p>
              <Link to={`/chat?say=${encodeURIComponent("I want to start a business. What do I need, and in what order?")}`} className="btn primary small">Start my checklist<span className="nest"><I n="arrow-up-right" /></span></Link>
            </Plate>
          )}
          {plan && (
            <>
              <div className="path-summary">
                <span>{profileLine(plan, data.profile)}</span>
                <span className="progress">
                  <span className="progress-bars">{steps.map((s, i) => <span key={i} className={s.status === "done" ? "on" : ""} />)}</span>
                  <span style={{ fontWeight: 560, color: "var(--ink)" }}>{done.length} of {steps.length} done</span>
                </span>
              </div>
              {plan.warnings?.map((w, i) => <div key={i} className="note"><I n="info" /><span>{w}</span></div>)}
              {plan.questions?.length > 0 && (
                <div className="note"><I n="question" /><span>Some steps depend on answers Navigator does not have yet: {plan.questions.map((q) => q.question).join(" ")} <Link className="link" to="/chat">Answer in the chat</Link></span></div>
              )}
              {next ? <NextUp step={next} steps={steps} /> : (
                <Plate style={{ padding: 24 }}><b>Every step is done or waiting for something.</b> <span style={{ color: "var(--ink-2)" }}>Ask in the chat what to do next.</span></Plate>
              )}
              {later.length > 0 && (
                <>
                  <h3 className="section-title">After that</h3>
                  <Plate style={{ padding: "4px 22px" }}>
                    {later.map((s, i) => <div key={s.step}>{i > 0 && <Divider />}<StepRow step={s} /></div>)}
                  </Plate>
                </>
              )}
              <div className="two-col" style={{ marginTop: 30 }}>
                <div>
                  <h3 className="section-title" style={{ marginTop: 0 }}>Every year</h3>
                  <Plate style={{ padding: "4px 18px" }}>
                    {yearly.length ? yearly.map((s, i) => <div key={s.step}>{i > 0 && <Divider />}<StepRow step={s} /></div>)
                      : <div className="empty-row">No yearly renewals in this plan.</div>}
                  </Plate>
                </div>
                <div>
                  <h3 className="section-title" style={{ marginTop: 0 }}>Done</h3>
                  <Plate style={{ padding: "4px 18px" }}>
                    {done.length ? done.map((s, i) => <div key={s.step}>{i > 0 && <Divider />}<StepRow step={s} /></div>)
                      : <div className="empty-row">Nothing marked done yet. Use "Mark as done" when you finish a step.</div>}
                  </Plate>
                </div>
              </div>
              {data.graph && (
                <>
                  <h3 className="section-title">Your plan as a graph</h3>
                  <Plate style={{ padding: 20 }}><GraphView graph={data.graph} /></Plate>
                </>
              )}
            </>
          )}
        </main>
        <aside className="path-aside">
          <Reminders reminders={data?.reminders || []} />
          <AskBox />
          <AdviserCard />
          <div className="sources-note"><I n="books" style={{ marginRight: 6 }} />Built from official sources read on 23 and 25 October 2026.</div>
        </aside>
      </div>
    </div>
  );
}
