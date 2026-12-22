// The yes/no card the agent shows before it changes anything. On the server a data-changing tool
// pauses the agent with a Strands interrupt, and the reply carries the question (src/agent/agent.py:
// question()). The user's answer, from these buttons or typed, goes back as the next message; only a
// clear yes changes anything.
import { I, Plate } from "./ui.jsx";

// "Shall I save a checklist of 6 steps for ...?\n  1. CAC ...\n  2. ...\nPlease answer yes or no."
export function parseQuestion(question) {
  const lines = question.split("\n").map((line) => line.trim()).filter(Boolean);
  const title = lines.find((line) => line.endsWith("?")) || lines[0] || "Shall I make this change?";
  const steps = lines.filter((line) => /^\d+\.\s/.test(line)).map((line) => line.replace(/^\d+\.\s+/, ""));
  const pidgin = /^Make I\b/.test(title) || /Abeg answer/.test(question);
  return { title, steps, pidgin };
}

export default function ConfirmCard({ question, disabled, onAnswer = () => {}, compact = false }) {
  if (typeof question !== "string" || !question.trim()) return null;   // nothing to confirm: show nothing, never crash
  const { title, steps: all, pidgin } = parseQuestion(question);
  const steps = compact && all.length > 3 ? all.slice(0, 3) : all;
  const more = all.length - steps.length;
  return (
    <Plate className="confirm">
      <div style={{ display: "flex", gap: 12, alignItems: "flex-start" }}>
        <span className="status ready" style={{ marginTop: 1 }}><I n="seal-check" /></span>
        <div style={{ flex: 1, minWidth: 0 }}>
          <h4>{title}</h4>
          <div className="sub">{pidgin ? "Nothing go change until you say yes." : "Nothing changes until you say yes."}</div>
          {steps.length > 0 && <ol>{steps.map((step, i) => <li key={i}>{step}</li>)}</ol>}
          {more > 0 && <div className="sub" style={{ marginTop: -8 }}>and {more} more</div>}
          <div className="actions">
            <button className="btn primary small" disabled={disabled} onClick={() => onAnswer(pidgin ? "Yes, do am" : "Yes")}>
              {pidgin ? "Yes, do am" : "Yes, go ahead"}<span className="nest"><I n="check" /></span>
            </button>
            <button className="btn quiet small" disabled={disabled} onClick={() => onAnswer(pidgin ? "No, wait" : "Not yet")}>
              {pidgin ? "No, wait" : "Not yet"}
            </button>
          </div>
        </div>
      </div>
    </Plate>
  );
}
