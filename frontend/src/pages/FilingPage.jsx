// Filing: the CAC business name form as Navigator has prepared it (GET /api/filing), Navigator v2,
// ADR 0025. The user checks every answer and approves it here; only this page can approve, never
// the agent. Answers are given in the chat, where the agent asks the user to confirm before saving.
// Approved answers can be downloaded written onto CAC's own form (GET /api/filing/pdf).
// The NIN and identity number are never kept: the user types them into the portal themselves.
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { approveField, forgetFiling, getFiling, getFilingPdf } from "../api.js";
import { AdviserCard, Cite, I, Island, Plate } from "../components/ui.jsx";
import { useApp } from "../state.jsx";

const STATUS = {
  approved: ["done", "check", "Approved"],
  saved: ["ready", "seal-check", "Check and approve"],
  missing: ["blocked", "circle-dashed", "Not given yet"],
  enter_on_portal: ["unstated", "lock-simple", "You type this on the portal"],
};

function FieldRow({ field, onApprove, busy }) {
  const [cls, icon, words] = STATUS[field.status] || STATUS.missing;
  const canApprove = field.status === "saved" || field.status === "approved";
  return (
    <div className="filing-row">
      <span className={`status ${cls}`}><I n={icon} /></span>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div className="filing-label">{field.label}{field.required ? "" : <span className="filing-optional"> (optional)</span>}</div>
        <div className={`filing-value ${field.value ? "" : "empty"}`}>{field.value || words}</div>
        {field.note && <div className="path-row-line">{field.note}</div>}
        <Cite>{field.source}</Cite>
      </div>
      {canApprove && (
        <button className={`chip-button ${field.status === "approved" ? "on" : ""}`} disabled={busy}
                aria-pressed={field.status === "approved"} onClick={() => onApprove(field.id, field.status !== "approved")}>
          <I n={field.status === "approved" ? "check" : "seal-check"} />
          {field.status === "approved" ? "Approved" : "Approve"}
        </button>
      )}
    </div>
  );
}

function PortalSteps({ submission }) {
  return (
    <ol className="portal-steps">
      {submission.portal_steps.map((step) => (
        <li key={step.title}>
          <div className="path-row-name">{step.title} <Cite>{step.source}</Cite></div>
          <ul>{step.steps.map((line) => <li key={line}>{line}</li>)}</ul>
          {step.to_type && (
            <div className="portal-to-type">
              {step.to_type.map((item) => (
                <div key={item.label}><span>{item.label}</span>
                  <b>{item.value || (item.status === "enter_on_portal" ? "type it yourself" : "not given yet")}</b></div>
              ))}
            </div>
          )}
        </li>
      ))}
    </ol>
  );
}

export default function FilingPage() {
  const { userId } = useApp();
  const navigate = useNavigate();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [askDelete, setAskDelete] = useState(false);

  const load = () => getFiling(userId).then(setData).catch((e) => setError(e.message));
  useEffect(() => {
    setData(null);
    setError(null);
    setAskDelete(false);
    load();
  }, [userId]); // eslint-disable-line react-hooks/exhaustive-deps

  const approve = async (field, approved) => {
    setBusy(true);
    try {
      await approveField(userId, field, approved);
      await load();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const forget = async () => {
    setBusy(true);
    try {
      await forgetFiling(userId);
      setAskDelete(false);
      await load();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const download = async () => {
    setBusy(true);
    setError(null);
    try {
      const { blob, filename } = await getFilingPdf(userId);
      const url = URL.createObjectURL(blob);
      const link = Object.assign(document.createElement("a"), { href: url, download: filename });
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 10000);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const started = data?.sections?.some((s) => s.fields.some((f) => f.value));
  const anyApproved = data?.sections?.some((s) => s.fields.some((f) => f.status === "approved"));
  const missing = data?.sections?.flatMap((s) => s.fields).filter((f) => f.required && f.status === "missing") || [];

  return (
    <div className="page">
      <Island />
      <div className="wrap path-grid">
        <main style={{ minWidth: 0 }}>
          <h1 className="page-title">Your business name form</h1>
          <p className="page-sub">
            Navigator prepares the CAC business name registration form with you. Check each answer and approve it:
            only you can approve. Your NIN and identity number are never kept; you type them into the portal yourself.
            You log in, pay and submit on the portal; Navigator never does.
          </p>
          {!data && !error && <div className="loading-block">Loading your form…</div>}
          {error && <div className="note error-note"><I n="warning-circle" /><span>{error}</span></div>}
          {data?.storage === "not_set_up" && (
            <div className="note error-note"><I n="warning-circle" /><span>Saving answers is not set up on this server (NAVIGATOR_PROFILE_KEY is missing), so nothing can be stored yet.</span></div>
          )}
          {data && (
            <>
              <Plate style={{ padding: 20 }} outerStyle={{ marginTop: 8 }}>
                <div className="filing-progress">
                  <div>
                    <div style={{ fontWeight: 600 }}>{data.fully_approved ? "Every answer is approved" : `${data.approved_required} required answers approved`}</div>
                    <div style={{ color: "var(--ink-2)", fontSize: 14 }}>
                      {missing.length ? `${missing.length} required answer${missing.length === 1 ? "" : "s"} still to give in the chat.`
                        : data.fully_approved ? "You are ready for the portal: follow the steps below." : "Everything is given. Check and approve each answer."}
                    </div>
                  </div>
                  <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                    {missing.length > 0 && (
                      <button className="btn primary small" onClick={() => navigate(`/chat?say=${encodeURIComponent(started
                        ? "Let's continue my business name form." : "I want to register a business name. Help me fill the form.")}`)}>
                        {started ? "Continue in the chat" : "Start in the chat"}<span className="nest"><I n="arrow-up-right" /></span>
                      </button>
                    )}
                    {anyApproved && (
                      <button className={`btn small ${data.fully_approved ? "primary" : "quiet"}`} disabled={busy} onClick={download}>
                        {data.fully_approved ? "Download the filled form" : "Download a draft"}<span className="nest"><I n="file-text" /></span>
                      </button>
                    )}
                  </div>
                </div>
                {anyApproved && (
                  <div className="path-row-line" style={{ maxWidth: "none" }}>
                    The download is CAC's own form with your approved answers written in{data.fully_approved ? "" : "; answers you have not approved yet stay blank"}.
                    Add your NIN, identity number, signature, photograph and the date yourself.
                  </div>
                )}
              </Plate>

              {data.sections.map((section) => (
                <div key={section.id}>
                  <h3 className="section-title">{section.title}</h3>
                  <Plate style={{ padding: "4px 22px" }}>
                    {section.fields.map((field, i) => (
                      <div key={field.id}>{i > 0 && <div className="divider" />}<FieldRow field={field} onApprove={approve} busy={busy} /></div>
                    ))}
                  </Plate>
                </div>
              ))}

              <h3 className="section-title">Have these ready to upload</h3>
              <Plate style={{ padding: "14px 22px" }}>
                <ul className="filing-uploads">
                  {data.uploads.map((u) => <li key={u.label}>{u.label} <Cite>{u.source}</Cite>{u.note && <div className="path-row-line">{u.note}</div>}</li>)}
                </ul>
                <div className="path-row-line">Navigator never receives these files: you upload them on the portal.</div>
              </Plate>

              <h3 className="section-title">On the portal, step by step</h3>
              <Plate style={{ padding: "14px 22px" }}>
                <PortalSteps submission={data.submission} />
              </Plate>
            </>
          )}
        </main>
        <aside className="path-aside">
          <Plate style={{ padding: 20 }}>
            <div style={{ fontWeight: 600 }}>Your answers are private</div>
            <div style={{ color: "var(--ink-2)", fontSize: 14, margin: "2px 0 12px" }}>They are stored encrypted, only for this form. You can delete them all at any time.</div>
            {!askDelete ? (
              <button className="btn quiet small" disabled={!started || busy} onClick={() => setAskDelete(true)}>Delete my answers</button>
            ) : (
              <div style={{ display: "grid", gap: 8 }}>
                <div style={{ fontSize: 14 }}>Delete every saved answer for this form? This cannot be undone.</div>
                <div style={{ display: "flex", gap: 8 }}>
                  <button className="btn primary small" disabled={busy} onClick={forget}>Yes, delete</button>
                  <button className="btn quiet small" disabled={busy} onClick={() => setAskDelete(false)}>Cancel</button>
                </div>
              </div>
            )}
          </Plate>
          <AdviserCard />
        </aside>
      </div>
    </div>
  );
}
