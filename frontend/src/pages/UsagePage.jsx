// Usage page (observability): what the agent used (tokens in and out, the prompt cache, models, tools,
// estimated cost), from GET /api/admin/usage, built from the server's usage log. If the server does
// not answer, the page shows sample data and says so, so it is never blank.
import { useCallback, useEffect, useState } from "react";
import { getAdminUsage } from "../api.js";
import { BarList, ColumnChart, fmtCompact, fmtDay, fmtFull } from "../components/charts.jsx";
import { I, Island, Plate } from "../components/ui.jsx";
import { sampleUsage } from "../data/mockUsage.js";

const RANGES = [7, 14, 30];

const RESULT = { end_turn: "Answered", interrupt: "Asked to confirm", error: "Failed", limit_turns: "Hit the loop limit" };

const plural = (n, word) => `${fmtFull(n)} ${word}${n === 1 ? "" : "s"}`;
const shortModel =(model) => (model || "unknown").split(" ")[0].split(".").pop();
const time = (iso) => new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

function Stat({ label, value, sub, icon }) {
  return (
    <Plate style={{ padding: "16px 18px" }}>
      <div className="stat-label">{label}</div>
      <div className="stat-value">{icon}{value}</div>
      {sub && <div className="stat-sub">{sub}</div>}
    </Plate>
  );
}

function Seg({ options, value, onChange, label }) {
  return (
    <div className="seg" role="group" aria-label={label}>
      {options.map(([key, text]) => (
        <span key={key} role="button" tabIndex={0} aria-pressed={value === key} className={value === key ? "on" : ""}
              onClick={() => onChange(key)} onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && onChange(key)}>
          {text}
        </span>
      ))}
    </div>
  );
}

export default function UsagePage() {
  const [days, setDays] = useState(14);
  const [report, setReport] = useState(null);
  const [live, setLive] = useState(false);
  const [problem, setProblem] = useState(null);
  const [loading, setLoading] = useState(false);
  const [dailyView, setDailyView] = useState("chart");

  const load = useCallback(async () => {
    setLoading(true);   // the old numbers stay on screen, faded, until the new ones arrive
    try {
      setReport(await getAdminUsage(days)); setLive(true); setProblem(null);
    } catch (error) {
      setReport(sampleUsage(days)); setLive(false); setProblem(error.message);
    } finally {
      setLoading(false);
    }
  }, [days]);

  useEffect(() => { load(); }, [load]);

  if (!report) {
    return <div className="page"><Island /><div className="wrap usage"><div className="loading-block">Loading usage…</div></div></div>;
  }
  const t = report.totals;
  const tokens = t.input_tokens + t.output_tokens;
  const modelTokens = report.by_model.reduce((a, m) => a + m.input_tokens + m.output_tokens, 0) || 1;
  // the back end counts days in UTC (an hour behind Lagos); the recent-messages table shows local time
  const rangeText = `${fmtDay(report.start)} to ${fmtDay(report.end)} (UTC days)`;

  return (
    <div className="page">
      <Island />
      <div className="wrap usage">
        <header className="usage-head">
          <div>
            <span className="eyebrow">Observability</span>
            <h1>Usage</h1>
            <p>What the agent used: tokens in and out, the prompt cache, models and tools, one entry per message.</p>
          </div>
          <span className={`source ${live ? "live" : ""}`}><span className="dot" />{live ? "Live from the server" : "Sample data"}</span>
        </header>

        {/* one filter row; it scopes everything below it */}
        <div className="filters">
          <Seg label="Date range" value={days} onChange={setDays} options={RANGES.map((d) => [d, `${d} days`])} />
          <button className="btn quiet small" onClick={load}><I n="arrows-clockwise" style={{ marginRight: 6 }} />Refresh</button>
        </div>

        {!live && <div className="note" style={{ marginTop: 0 }}><I n="info" /><span>Showing sample data: {problem}</span></div>}

        <div className={`usage-body ${loading ? "loading" : ""}`}>
          {/* the one hero number */}
          <Plate style={{ padding: "26px 28px" }} outerStyle={{ marginTop: 22 }}>
            <div className="hero-figure">
              <div>
                <div className="stat-label">Tokens used, {rangeText}</div>
                <div className="hero-value">{fmtFull(tokens)}</div>
                <div className="stat-sub">{fmtFull(t.input_tokens)} in (what the model read) and {fmtFull(t.output_tokens)} out (what it wrote)</div>
              </div>
              <div className="cost">
                <div className="stat-label">Estimated cost</div>
                {report.estimated_cost_usd != null ? (
                  <>
                    <div className="cost-value">${report.estimated_cost_usd < 1 ? report.estimated_cost_usd.toFixed(4) : report.estimated_cost_usd.toFixed(2)}</div>
                    <div className="stat-sub" style={{ maxWidth: 260 }}>{report.price_source}; cached reads at a tenth of the input price</div>
                  </>
                ) : (
                  <div className="stat-sub" style={{ maxWidth: 260 }}>No price known for this model. Set NAVIGATOR_PRICE_INPUT_PER_MTOK and NAVIGATOR_PRICE_OUTPUT_PER_MTOK in backend/.env.</div>
                )}
              </div>
            </div>
          </Plate>

          <div className="stat-grid">
            <Stat label="Messages" value={fmtFull(t.messages)} sub={`${plural(t.conversations, "conversation")}, ${plural(t.users, "user")}`} />
            <Stat label="Model calls" value={fmtFull(t.model_calls)} sub={t.messages ? `${(t.model_calls / t.messages).toFixed(1)} per message` : "None yet"} />
            <Stat label="Read from the cache" value={fmtCompact(t.cache_read_tokens || 0)}
                  sub={t.input_tokens ? `${Math.round(((t.cache_read_tokens || 0) / t.input_tokens) * 100)}% of tokens in` : "None yet"} />
            <Stat label="Tool calls" value={fmtFull(t.tool_calls)} sub={t.tool_errors ? `${t.tool_errors} failed` : "None failed"} />
            <Stat label="Average reply time" value={`${t.average_seconds}s`} sub="From message to reply" />
            <Stat label="Failed messages" value={fmtFull(t.errors)}
                  icon={t.errors > 0 ? <I n="warning-circle" style={{ color: "var(--critical)", marginRight: 8, fontSize: "0.8em" }} /> : null}
                  sub={t.errors > 0 ? "The model call failed; the user got an apology" : "None failed"} />
          </div>

          <section>
            <div className="section-head">
              <h2>Tokens per day</h2>
              <Seg label="Show tokens per day as" value={dailyView} onChange={setDailyView}
                   options={[["chart", <><I n="chart-bar" /> Chart</>], ["table", <><I n="table" /> Table</>]]} />
            </div>
            {dailyView === "chart" ? (
              // two charts, not one with two scales: input is about 15 times output, so on one axis output would be invisible
              <div className="two-col">
                <Plate style={{ padding: "18px 18px 8px" }}>
                  <div className="chart-title">Tokens in</div>
                  <ColumnChart rows={report.by_day} value={(d) => d.input_tokens} unit="tokens in"
                               extra={(d) => `${d.messages} messages`} />
                </Plate>
                <Plate style={{ padding: "18px 18px 8px" }}>
                  <div className="chart-title">Tokens out</div>
                  <ColumnChart rows={report.by_day} value={(d) => d.output_tokens} unit="tokens out"
                               extra={(d) => `${d.messages} messages`} />
                </Plate>
              </div>
            ) : (
              <Plate style={{ padding: "6px 18px" }}>
                <div className="tbl-wrap">
                  <table className="tbl">
                    <thead><tr><th>Day</th><th>Messages</th><th>Tokens in</th><th>Tokens out</th></tr></thead>
                    <tbody>
                      {[...report.by_day].reverse().map((d) => (
                        <tr key={d.date}><td>{fmtDay(d.date)}</td><td>{d.messages}</td><td>{fmtFull(d.input_tokens)}</td><td>{fmtFull(d.output_tokens)}</td></tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Plate>
            )}
          </section>

          <div className="two-col">
            <section>
              <div className="section-head"><h2>Tool calls</h2></div>
              <Plate style={{ padding: "14px 18px" }}>
                {report.tools.length ? <BarList rows={report.tools} /> : <div className="empty">No tool calls in this range.</div>}
              </Plate>
            </section>
            <section>
              <div className="section-head"><h2>By model</h2></div>
              <Plate style={{ padding: "6px 18px" }}>
                {report.by_model.length ? (
                  <div className="tbl-wrap">
                    <table className="tbl">
                      <thead><tr><th>Model</th><th>Messages</th><th>In</th><th>Out</th><th>Share</th></tr></thead>
                      <tbody>
                        {report.by_model.map((m) => (
                          <tr key={m.model}>
                            <td title={m.model} className="mono">{shortModel(m.model)}</td>
                            <td>{fmtFull(m.messages)}</td><td>{fmtCompact(m.input_tokens)}</td><td>{fmtCompact(m.output_tokens)}</td>
                            <td>{Math.round(((m.input_tokens + m.output_tokens) / modelTokens) * 100)}%</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : <div className="empty">No messages in this range.</div>}
              </Plate>
            </section>
          </div>

          <section>
            <div className="section-head"><h2>Recent messages</h2></div>
            <Plate style={{ padding: "6px 18px" }}>
              {report.recent.length ? (
                <div className="tbl-wrap">
                  <table className="tbl">
                    <thead><tr><th>When</th><th>User</th><th>Model</th><th>In</th><th>Out</th><th>Time</th><th>Tools</th><th>Result</th></tr></thead>
                    <tbody>
                      {report.recent.map((r, n) => (
                        <tr key={`${r.time}-${n}`}>
                          <td>{time(r.time)}</td><td>{r.user}</td><td className="mono">{shortModel(r.model)}</td>
                          <td>{fmtFull(r.input_tokens)}</td><td>{fmtFull(r.output_tokens)}</td><td>{r.seconds}s</td>
                          <td className="mono tools-cell">{r.tools.join(", ") || "none"}</td>
                          <td>{r.stop_reason === "error" && <I n="warning-circle" style={{ color: "var(--critical)", marginRight: 5 }} />}{RESULT[r.stop_reason] || r.stop_reason}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : <div className="empty">No messages yet. Once /chat is connected (lesson 2), every message shows up here.</div>}
            </Plate>
          </section>
        </div>
      </div>
    </div>
  );
}
