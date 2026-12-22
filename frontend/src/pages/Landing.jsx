import { Link, useNavigate } from "react-router-dom";
import ConfirmCard from "../components/ConfirmCard.jsx";
import { Cite, I, Island, Plate, StatusIcon } from "../components/ui.jsx";
import { ZOBO_STEPS } from "../data/mock.js";

const PHARMACY_CHAIN = ["Provisional", "Internship", "Full registration", "Annual licence", "Location approval", "Pre-registration", "Licence"];

// the preview card on the landing page, in the same form as a real question from the agent
const PREVIEW_QUESTION = [`Shall I save a checklist of ${ZOBO_STEPS.length} steps for packaged zobo in Lagos?`,
  ...ZOBO_STEPS.map((step, i) => `  ${i + 1}. ${step.name}`), "Please answer yes or no."].join("\n");

export default function Landing() {
  const navigate = useNavigate();
  return (
    <div className="page">
      <Island landing />

      {/* Hero: asymmetric split, a real piece of the app on the right */}
      <section className="wrap hero">
        <div>
          <span style={{ display: "inline-flex", alignItems: "center", gap: 8, padding: "5px 12px", borderRadius: 999,
                         background: "var(--accent-soft)", color: "var(--accent-ink)", fontSize: 12.5, fontWeight: 560 }}>
            <I n="translate" /> English and Pidgin
          </span>
          <h1 style={{ fontSize: 58, lineHeight: 1.04, letterSpacing: "-0.045em", margin: "22px 0 22px", maxWidth: 620 }}>
            Register your business in the right order.
          </h1>
          <p style={{ fontSize: 19, lineHeight: 1.5, color: "var(--ink-2)", margin: "0 0 34px", maxWidth: 480 }}>
            Ask in English or Pidgin. Get every registration you need, in order, with the official source for each.
          </p>
          <div style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
            <Link to="/chat" className="btn primary">Start my checklist<span className="nest"><I n="arrow-up-right" /></span></Link>
            <Link to="/path" className="btn quiet">See an example</Link>
          </div>
        </div>

        {/* Z-axis cascade: the conversation, with the confirmation resting on top */}
        <div className="hero-preview">
          <div style={{ marginLeft: 60, transform: "rotate(1.2deg)" }}>
            <Plate style={{ padding: 22 }}>
              <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
                <div className="msg-user" style={{ fontSize: 14.5 }}>I want to sell packaged zobo in Lagos. What do I need, and in what order?</div>
                <div className="msg-agent" style={{ fontSize: 14.5 }}>
                  <span className="who"><I n="path" /></span>
                  <div className="body">
                    <p>Here is your order. Each step needs the one before it.</p>
                    <ul className="steps">
                      <li><span className="n">1</span><div><b>CAC business name registration</b><div className="cites"><Cite>CAC summary, S1</Cite></div></div></li>
                      <li><span className="n">2</span><div><b>National Tax ID</b><div className="why">Retrieved with your CAC number.</div><div className="cites"><Cite>Tax ID summary, S11</Cite></div></div></li>
                      <li><span className="n">3</span><div><b>NAFDAC facility inspection</b><div className="why">The portal checks your Tax ID first.</div><div className="cites"><Cite>NAFDAC summary, S4 p.2</Cite></div></div></li>
                    </ul>
                  </div>
                </div>
              </div>
            </Plate>
          </div>
          <div style={{ width: 390, marginTop: -26, transform: "rotate(-2deg)", position: "relative" }}>
            <ConfirmCard question={PREVIEW_QUESTION} compact onAnswer={() => navigate("/chat")} />
          </div>
        </div>
      </section>

      {/* Coverage: asymmetric bento, exactly three cells for three business types */}
      <section id="covers" className="wrap" style={{ paddingTop: 96, paddingBottom: 40 }}>
        <h2 style={{ fontSize: 44, lineHeight: 1.05, maxWidth: 640, marginBottom: 40 }}>Three kinds of business. One clear order for each.</h2>
        <div className="bento">
          <div className="bezel bento-big">
            <div className="plate" style={{ height: "100%", padding: 34, display: "flex", flexDirection: "column",
                 background: "linear-gradient(160deg, var(--accent-soft), var(--surface) 62%)" }}>
              <I n="drop" style={{ fontSize: 28, color: "var(--accent)" }} />
              <h3 style={{ fontSize: 28, margin: "18px 0 8px" }}>Packaged food and drinks</h3>
              <p style={{ color: "var(--ink-2)", margin: 0, maxWidth: 420 }}>From your CAC registration to a NAFDAC number, including the Tax ID check NAFDAC makes first.</p>
              <div style={{ marginTop: "auto", display: "grid", gap: 10, paddingTop: 30 }}>
                {[["done", "CAC business name registration", "Done"], ["ready", "National Tax ID", "Ready to start"],
                  ["blocked", "NAFDAC production facility inspection", "After the Tax ID"],
                  ["blocked", "NAFDAC product registration", "After the inspection"]].map(([s, n, t]) => (
                  <div key={n} style={{ display: "flex", alignItems: "center", gap: 12, padding: "10px 14px 10px 10px", borderRadius: 999,
                                        background: "var(--surface)", boxShadow: "0 0 0 1px var(--hair)" }}>
                    <StatusIcon s={s} /><span style={{ flex: 1, fontWeight: 520 }}>{n}</span>
                    <span className={`tag ${s}`}>{t}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>

          <div className="bezel bento-small">
            <div className="plate" style={{ height: "100%", padding: 30, display: "flex", flexDirection: "column" }}>
              <I n="storefront" style={{ fontSize: 26, color: "var(--accent)" }} />
              <h3 style={{ fontSize: 22, margin: "14px 0 6px" }}>Online stores</h3>
              <p style={{ color: "var(--ink-2)", margin: 0 }}>Keep customer records? NDPC registration applies, and your tier sets the fee.</p>
              <div style={{ marginTop: "auto", display: "flex", alignItems: "flex-end", justifyContent: "space-between", gap: 12, paddingTop: 18, flexWrap: "wrap" }}>
                <div>
                  <div style={{ fontSize: 40, fontWeight: 640, letterSpacing: "-0.04em", lineHeight: 1 }}>₦10,000</div>
                  <div style={{ color: "var(--ink-3)", fontSize: 13, marginTop: 6 }}>200 to 1,000 people in six months</div>
                </div>
                <Cite>NDPC summary, S8 p.4</Cite>
              </div>
            </div>
          </div>

          <div className="bezel bento-small">
            <div className="plate" style={{ height: "100%", padding: 30, background: "var(--user-bubble)", color: "var(--user-ink)" }}>
              <I n="pill" style={{ fontSize: 26, color: "var(--accent)" }} />
              <h3 style={{ fontSize: 22, margin: "14px 0 6px" }}>Retail pharmacies</h3>
              <p style={{ margin: "0 0 20px", opacity: 0.72 }}>The pharmacist's own registration comes before the premises.</p>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center" }}>
                {PHARMACY_CHAIN.map((s, i) => (
                  <span key={s} style={{ display: "contents" }}>
                    <span style={{ padding: "4px 11px", borderRadius: 999, fontSize: 12.5, background: "rgba(255,255,255,0.08)",
                                   boxShadow: "inset 0 0 0 1px rgba(255,255,255,0.12)" }}>{s}</span>
                    {i < PHARMACY_CHAIN.length - 1 && <I n="arrow-right" style={{ opacity: 0.45, fontSize: 12 }} />}
                  </span>
                ))}
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Sources: a real answer with its source opened, then three plain promises */}
      <section id="sources" className="wrap split">
        <div style={{ position: "relative" }}>
          <Plate style={{ padding: 26 }}>
            <div className="msg-user" style={{ marginLeft: "auto", width: "fit-content", fontSize: 14.5 }}>Why must the Tax ID come before NAFDAC?</div>
            <div className="msg-agent" style={{ marginTop: 18, fontSize: 14.5 }}>
              <span className="who"><I n="path" /></span>
              <div className="body">
                <p style={{ margin: 0 }}>The NAFDAC portal asks you to validate your Tax ID before it will save your application for the facility inspection.</p>
                <div className="cites"><span className="cite" style={{ boxShadow: "0 0 0 1.5px var(--accent)" }}><I n="file-text" />NAFDAC summary, S4 p.2</span></div>
              </div>
            </div>
          </Plate>
          <div className="split-popover" style={{ width: 330, maxWidth: "100%", marginLeft: "auto", marginRight: -24, marginTop: -16, position: "relative" }}>
            <Plate style={{ padding: 18 }}>
              <div className="mono" style={{ fontSize: 11.5, color: "var(--accent-ink)", marginBottom: 6 }}>S4, page 2</div>
              <div style={{ fontWeight: 600, fontSize: 14, lineHeight: 1.35 }}>Guidelines for production inspection of small scale food enterprises</div>
              <div style={{ color: "var(--ink-3)", fontSize: 13, marginTop: 4 }}>NAFDAC. Read on 23 October 2026.</div>
            </Plate>
          </div>
        </div>
        <div id="how">
          <h2 style={{ fontSize: 44, lineHeight: 1.05, marginBottom: 30 }}>Every step shows where it came from.</h2>
          {[["shield-check", "It asks before it saves anything.", "Your checklist only changes after you say yes."],
            ["question", "It says when the sources are silent.", "If no rule says what comes first, it tells you to ask the regulator."],
            ["headset", "It hands you to a person when it should.", "Upset, unsure, or outside what it covers: an adviser takes over."]].map(([icon, t, d]) => (
            <div key={t} style={{ display: "flex", gap: 16, padding: "18px 0", borderTop: "1px solid var(--hair)" }}>
              <I n={icon} style={{ fontSize: 24, color: "var(--accent)", marginTop: 2 }} />
              <div><div style={{ fontWeight: 600, fontSize: 16.5 }}>{t}</div><div style={{ color: "var(--ink-2)" }}>{d}</div></div>
            </div>
          ))}
        </div>
      </section>

      {/* Closing call to action: same label as the hero */}
      <section className="wrap" style={{ paddingTop: 40, paddingBottom: 96 }}>
        <Plate>
          <div className="cta-band">
            <div>
              <h2 style={{ fontSize: 40 }}>Start with one question.</h2>
              <p style={{ color: "var(--ink-2)", margin: "10px 0 0", fontSize: 17 }}>Tell it what you sell and where. It does the ordering.</p>
            </div>
            <Link to="/chat" className="btn primary">Start my checklist<span className="nest"><I n="arrow-up-right" /></span></Link>
          </div>
        </Plate>
        <p style={{ color: "var(--ink-3)", fontSize: 12.5, marginTop: 28, textAlign: "center" }}>
          A student project using synthetic data. Built from official sources read on 23 October 2026. Not legal advice; confirm with the regulator before you pay.
        </p>
      </section>
    </div>
  );
}
