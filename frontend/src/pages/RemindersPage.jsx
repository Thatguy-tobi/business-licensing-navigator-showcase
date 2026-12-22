// Reminders: every mock reminder the user has set (GET /api/checklist returns them with the
// checklist). Setting one still goes through the chat, where the agent asks the user to confirm.
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { getChecklist } from "../api.js";
import { AdviserCard, I, Island, Plate } from "../components/ui.jsx";
import { plainName, reminderDate, splitReminders, startOfToday } from "../plan.js";
import { useApp } from "../state.jsx";

const DAY = 24 * 60 * 60 * 1000;

function countdown(date) {
  const days = Math.round((date - startOfToday()) / DAY);
  if (days === 0) return "Today";
  if (days === 1) return "Tomorrow";
  if (days > 1) return `In ${days} days`;
  if (days === -1) return "Yesterday";
  return `${-days} days ago`;
}

function ReminderRow({ reminder, past, done }) {
  const navigate = useNavigate();
  const date = reminderDate(reminder);
  const step = plainName(reminder.step);
  return (
    <div className={`reminder-row ${past ? "past" : ""}`}>
      <div className="reminder-date big">
        <div>{date.toLocaleDateString("en-GB", { month: "short" }).toUpperCase()}</div>
        <div>{date.getDate()}</div>
        <div className="reminder-year">{date.getFullYear()}</div>
      </div>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div className="reminder-when">{countdown(date)} · {date.toLocaleDateString("en-GB", { weekday: "long" })}</div>
        <div className="path-row-name">{reminder.step}</div>
        {reminder.note && <div className="path-row-line">{reminder.note}</div>}
        {done ? <span className="tag done" style={{ marginTop: 10 }}><I n="check" />Step done</span> : (
          <div className="reminder-actions">
            <button className="chip-button" onClick={() => navigate(`/chat?say=${encodeURIComponent(`How do I get ${step}, and how much does it cost?`)}`)}>
              <I n="question" />How do I do it?
            </button>
            <button className="chip-button" onClick={() => navigate(`/chat?say=${encodeURIComponent(`I have finished ${step}.`)}`)}>
              <I n="check" />I have done it
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

export default function RemindersPage() {
  const { userId } = useApp();
  const navigate = useNavigate();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    setData(null);
    setError(null);
    getChecklist(userId).then(setData).catch((e) => setError(e.message));
  }, [userId]);

  const { upcoming, past } = splitReminders(data?.reminders || []);
  const steps = data?.status === "found" ? data.checklist.steps : [];
  const doneIds = new Set(steps.filter((s) => s.status === "done").flatMap((s) => s.requirement_ids));
  const remindable = steps.filter((s) => s.status !== "done").slice(0, 4);
  const row = (r, i, isPast) => (
    <div key={r.id}>{i > 0 && <div className="divider" />}<ReminderRow reminder={r} past={isPast} done={doneIds.has(r.requirement_id)} /></div>
  );

  return (
    <div className="page">
      <Island />
      <div className="wrap path-grid">
        <main style={{ minWidth: 0 }}>
          <h1 className="page-title">Reminders</h1>
          <p className="page-sub">Dates you asked Navigator to remind you about. These are mock reminders: they are saved with your checklist, and no message is sent.</p>
          {!data && !error && <div className="loading-block">Loading your reminders…</div>}
          {error && <div className="note error-note"><I n="warning-circle" /><span>{error}</span></div>}
          {data?.status === "not_found" && (
            <Plate style={{ padding: 28 }} outerStyle={{ marginTop: 8 }}>
              <h2 style={{ fontSize: 24 }}>Save a checklist first</h2>
              <p style={{ color: "var(--ink-2)", maxWidth: "60ch" }}>Reminders are for the steps in your checklist. Ask Navigator what your business needs and save the checklist; then you can set a reminder for any step.</p>
              <Link to="/chat" className="btn primary small">Start my checklist<span className="nest"><I n="arrow-up-right" /></span></Link>
            </Plate>
          )}
          {data?.status === "found" && (
            <>
              <h3 className="section-title" style={{ marginTop: 8 }}>Coming up</h3>
              <Plate style={{ padding: "4px 22px" }}>
                {upcoming.length ? upcoming.map((r, i) => row(r, i, false))
                  : <div className="empty-row">Nothing coming up. Pick a step on the right, or ask in the chat, for example "Remind me about the Tax ID next Friday".</div>}
              </Plate>
              {past.length > 0 && (
                <>
                  <h3 className="section-title">Past</h3>
                  <Plate style={{ padding: "4px 22px" }}>{past.map((r, i) => row(r, i, true))}</Plate>
                </>
              )}
            </>
          )}
        </main>
        <aside className="path-aside">
          {remindable.length > 0 && (
            <Plate style={{ padding: 20 }}>
              <div style={{ fontWeight: 600 }}>Set a reminder</div>
              <div style={{ color: "var(--ink-2)", fontSize: 14, margin: "2px 0 12px" }}>Pick a step, then type the date in the chat. Navigator asks you to confirm before it saves the reminder.</div>
              <div style={{ display: "grid", gap: 8 }}>
                {remindable.map((s) => (
                  <button key={s.step} className="suggestion" onClick={() => navigate(`/chat?draft=${encodeURIComponent(`Set a reminder for ${plainName(s.name)} on `)}`)}>
                    <I n="bell-simple" style={{ marginRight: 6 }} />{plainName(s.name)}
                  </button>
                ))}
              </div>
            </Plate>
          )}
          <Plate style={{ padding: 20 }}>
            <div style={{ fontWeight: 600 }}>Your path</div>
            <div style={{ color: "var(--ink-2)", fontSize: 14, margin: "2px 0 12px" }}>Every step in order: what is done and what comes next.</div>
            <Link to="/path" className="btn quiet small">Open my path</Link>
          </Plate>
          <AdviserCard />
        </aside>
      </div>
    </div>
  );
}
