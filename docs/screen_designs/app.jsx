/* Business Licensing Navigator: React mockups (pictures only, no backend).
   Screens: ?screen=landing | chat | path | mobile      Theme: &theme=dark
   Content comes from the real summaries and graph: the zobo journey in Lagos, real citations,
   the yes/no confirmation the Strands interrupt asks for, and the "order not stated" status. */

const params = new URLSearchParams(location.search);
const SCREEN = params.get("screen") || "landing";
document.documentElement.dataset.theme = params.get("theme") === "dark" ? "dark" : "light";

const I = ({ n, fill, style }) => <i className={`${fill ? "ph-fill" : "ph-light"} ph-${n}`} style={style} aria-hidden="true" />;
const Cite = ({ children }) => <span className="cite"><I n="file-text" />{children}</span>;
const Plate = ({ children, style, className = "" }) => (
  <div className={`bezel ${className}`}><div className="plate" style={style}>{children}</div></div>
);

function Island({ active, landing }) {
  return (
    <nav className="island">
      <div className="brand"><span className="mark">N</span>Navigator</div>
      {landing ? (
        <>
          <span className="navlink">How it works</span>
          <span className="navlink">What it covers</span>
          <span className="navlink">Sources</span>
          <span style={{ width: 8 }} />
          <button className="btn primary small">Start my checklist<span className="nest"><I n="arrow-up-right" /></span></button>
        </>
      ) : (
        <>
          <span className={`navlink ${active === "ask" ? "on" : ""}`}>Ask</span>
          <span className={`navlink ${active === "path" ? "on" : ""}`}>My path</span>
          <span className="navlink">Reminders</span>
          <div className="seg"><span className="on">English</span><span>Pidgin</span></div>
          <span className="avatar">FA</span>
        </>
      )}
    </nav>
  );
}

/* ------------------------------------------------------------------ shared pieces */

const ZOBO_STEPS = [
  { id: "cac", name: "CAC business name registration", reg: "CAC", status: "ready" },
  { id: "tax", name: "National Tax ID", reg: "NRS and JRB", status: "blocked", wait: "Waiting for CAC registration" },
  { id: "insp", name: "NAFDAC production facility inspection", reg: "NAFDAC", status: "blocked", wait: "Waiting for the Tax ID" },
  { id: "prem", name: "Lagos business premises registration", reg: "LIRS", status: "unstated" },
  { id: "prod", name: "NAFDAC product registration", reg: "NAFDAC", status: "blocked", wait: "Waiting for the inspection" },
  { id: "renew", name: "Lagos business premises renewal", reg: "LIRS", status: "yearly" },
];

function StatusIcon({ s }) {
  const map = { done: ["done", "check"], ready: ["ready", "arrow-right"], blocked: ["blocked", "lock-simple"],
                unstated: ["unstated", "question"], yearly: ["blocked", "arrows-clockwise"] };
  const [cls, icon] = map[s];
  return <span className={`status ${cls}`}><I n={icon} /></span>;
}

function ConfirmCard({ compact }) {
  const names = ZOBO_STEPS.map((s) => s.name);
  return (
    <Plate className="confirm">
      <div style={{ display: "flex", gap: 12, alignItems: "flex-start" }}>
        <span className="status ready" style={{ marginTop: 1 }}><I n="seal-check" /></span>
        <div style={{ flex: 1 }}>
          <h4>Shall I save this as your checklist?</h4>
          <div className="sub">6 steps for packaged zobo in Lagos. Nothing is saved until you say yes.</div>
          {!compact && <ol>{names.map((n) => <li key={n}>{n}</li>)}</ol>}
          {compact && <ol>{names.slice(0, 3).map((n) => <li key={n}>{n}</li>)}<li style={{ color: "var(--ink-3)" }}>and 3 more</li></ol>}
          <div className="actions">
            <button className="btn primary small">Yes, save it<span className="nest"><I n="check" /></span></button>
            <button className="btn quiet small">Not yet</button>
          </div>
        </div>
      </div>
    </Plate>
  );
}

/* ------------------------------------------------------------------ landing */

function Landing() {
  return (
    <div className="page">
      <Island landing />

      {/* Hero: asymmetric split, real component preview on the right */}
      <section style={{ maxWidth: 1240, margin: "0 auto", padding: "72px 32px 40px", display: "grid",
                        gridTemplateColumns: "1fr 520px", gap: 56, alignItems: "center", minHeight: 640 }}>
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
          <div style={{ display: "flex", gap: 12, alignItems: "center" }}>
            <button className="btn primary">Start my checklist<span className="nest"><I n="arrow-up-right" /></span></button>
            <button className="btn quiet">See an example</button>
          </div>
        </div>

        {/* Z-axis cascade: the conversation, with the confirmation resting on top */}
        <div>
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
            <ConfirmCard compact />
          </div>
        </div>
      </section>

      {/* Coverage: asymmetric bento, exactly three cells for three business types */}
      <section style={{ maxWidth: 1240, margin: "0 auto", padding: "96px 32px 40px" }}>
        <h2 style={{ fontSize: 44, lineHeight: 1.05, maxWidth: 640, marginBottom: 40 }}>Three kinds of business. One clear order for each.</h2>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(12, 1fr)", gridAutoRows: "minmax(250px, auto)", gap: 18 }}>
          <div className="bezel" style={{ gridColumn: "span 7", gridRow: "span 2" }}>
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

          <div className="bezel" style={{ gridColumn: "span 5" }}>
          <div className="plate" style={{ height: "100%", padding: 30, display: "flex", flexDirection: "column" }}>
            <I n="storefront" style={{ fontSize: 26, color: "var(--accent)" }} />
            <h3 style={{ fontSize: 22, margin: "14px 0 6px" }}>Online stores</h3>
            <p style={{ color: "var(--ink-2)", margin: 0 }}>Keep customer records? NDPC registration applies, and your tier sets the fee.</p>
            <div style={{ marginTop: "auto", display: "flex", alignItems: "flex-end", justifyContent: "space-between", paddingTop: 18 }}>
              <div>
                <div style={{ fontSize: 40, fontWeight: 640, letterSpacing: "-0.04em", lineHeight: 1 }}>₦10,000</div>
                <div style={{ color: "var(--ink-3)", fontSize: 13, marginTop: 6 }}>200 to 1,000 people in six months</div>
              </div>
              <Cite>NDPC summary, S8 p.4</Cite>
            </div>
          </div>
          </div>

          <div className="bezel" style={{ gridColumn: "span 5" }}>
            <div className="plate" style={{ height: "100%", padding: 30, background: "var(--user-bubble)", color: "var(--user-ink)" }}>
              <I n="pill" style={{ fontSize: 26, color: "var(--accent)" }} />
              <h3 style={{ fontSize: 22, margin: "14px 0 6px" }}>Retail pharmacies</h3>
              <p style={{ margin: "0 0 20px", opacity: 0.72 }}>The pharmacist's own registration comes before the premises.</p>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center" }}>
                {["Provisional", "Internship", "Full registration", "Annual licence", "Location approval", "Pre-registration", "Licence"].map((s, i, all) => (
                  <React.Fragment key={s}>
                    <span style={{ padding: "4px 11px", borderRadius: 999, fontSize: 12.5, background: "rgba(255,255,255,0.08)",
                                   boxShadow: "inset 0 0 0 1px rgba(255,255,255,0.12)" }}>{s}</span>
                    {i < all.length - 1 && <I n="arrow-right" style={{ opacity: 0.45, fontSize: 12 }} />}
                  </React.Fragment>
                ))}
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Sources: a real answer with its source opened, then three plain promises */}
      <section style={{ maxWidth: 1240, margin: "0 auto", padding: "96px 32px", display: "grid",
                        gridTemplateColumns: "1fr 1fr", gap: 72, alignItems: "center" }}>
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
          <div style={{ width: 330, marginLeft: "auto", marginRight: -24, marginTop: -16, position: "relative" }}>
            <Plate style={{ padding: 18 }}>
              <div className="mono" style={{ fontSize: 11.5, color: "var(--accent-ink)", marginBottom: 6 }}>S4, page 2</div>
              <div style={{ fontWeight: 600, fontSize: 14, lineHeight: 1.35 }}>Guidelines for production inspection of small scale food enterprises</div>
              <div style={{ color: "var(--ink-3)", fontSize: 13, marginTop: 4 }}>NAFDAC. Read on 23 October 2026.</div>
            </Plate>
          </div>
        </div>
        <div>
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
      <section style={{ maxWidth: 1240, margin: "0 auto", padding: "40px 32px 96px" }}>
        <Plate style={{ padding: "56px 56px", display: "flex", alignItems: "center", justifyContent: "space-between",
                        background: "linear-gradient(120deg, var(--surface), var(--accent-soft))" }}>
          <div>
            <h2 style={{ fontSize: 40 }}>Start with one question.</h2>
            <p style={{ color: "var(--ink-2)", margin: "10px 0 0", fontSize: 17 }}>Tell it what you sell and where. It does the ordering.</p>
          </div>
          <button className="btn primary">Start my checklist<span className="nest"><I n="arrow-up-right" /></span></button>
        </Plate>
        <p style={{ color: "var(--ink-3)", fontSize: 12.5, marginTop: 28, textAlign: "center" }}>
          A student project using synthetic data. Built from official sources read on 23 October 2026. Not legal advice; confirm with the regulator before you pay.
        </p>
      </section>
    </div>
  );
}

/* ------------------------------------------------------------------ chat (desktop) */

function Conversation() {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 22, flex: "none" }}>
      <div className="msg-user">I want to start selling packaged zobo in Lagos. What do I need, and in what order?</div>
      <div className="msg-agent"><span className="who"><I n="path" /></span>
        <div className="body"><p style={{ margin: 0 }}>Two quick questions so I give you the right list. Will you register as a business name or a company? And will you keep customers' personal details?</p></div>
      </div>
      <div className="msg-user">Business name. No customer records, I sell at markets.</div>
      <div className="msg-agent"><span className="who"><I n="path" /></span>
        <div className="body">
          <p>Here is your order for packaged zobo in Lagos. Each step needs the one before it.</p>
          <ul className="steps">
            <li><span className="n">1</span><div><b>CAC business name registration</b><div className="why">Check the name, fill in the CAC-BNol form and pay the filing fee.</div><div className="cites"><Cite>CAC summary, S1</Cite></div></div></li>
            <li><span className="n">2</span><div><b>National Tax ID</b><div className="why">Retrieved with your CAC registration number. It comes from your CAC records.</div><div className="cites"><Cite>Tax ID summary, S10</Cite><Cite>S11</Cite></div></div></li>
            <li><span className="n">3</span><div><b>NAFDAC production facility inspection</b><div className="why">The NAFDAC portal asks you to validate your Tax ID before it saves the application.</div><div className="cites"><Cite>NAFDAC summary, S4 p.2</Cite></div></div></li>
            <li><span className="n">4</span><div><b>NAFDAC product registration</b><div className="why">Samples go for lab analysis after a satisfactory inspection.</div><div className="cites"><Cite>NAFDAC summary, S4 p.3, 5.1</Cite></div></div></li>
            <li><span className="n muted">?</span><div><b>Lagos business premises registration</b><div className="why">Up to ₦10,000 in urban areas. The sources do not say what must come first, so ask LIRS.</div><div className="cites"><Cite>Lagos premises summary, S9</Cite></div></div></li>
          </ul>
          <div className="note"><I n="info" /><span>NAFDAC lists drinks as high-risk products. Confirm which route applies to zobo before you apply. <span className="cite" style={{ marginLeft: 4 }}><I n="file-text" />S4 p.2, 1.5</span></span></div>
        </div>
      </div>
      <div style={{ marginLeft: 44 }}><ConfirmCard /></div>
    </div>
  );
}

function PathPanel({ draft }) {
  return (
    <Plate style={{ padding: 22 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <div>
          <div style={{ color: "var(--ink-3)", fontSize: 13 }}>Packaged zobo, Lagos</div>
          <h3 style={{ fontSize: 22, marginTop: 2 }}>Your path</h3>
        </div>
        {draft && <span className="tag unstated"><I n="circle-dashed" />Not saved yet</span>}
      </div>
      <div style={{ display: "grid", gap: 2, marginTop: 16 }}>
        {ZOBO_STEPS.map((s, i) => (
          <div key={s.id} style={{ display: "flex", gap: 12, alignItems: "center", padding: "10px 4px",
                                   borderTop: i ? "1px solid var(--hair)" : "none" }}>
            <StatusIcon s={s.status} />
            <div style={{ flex: 1, minWidth: 0 }}>
              <div style={{ fontWeight: 540, fontSize: 14.5, lineHeight: 1.3 }}>{s.name}</div>
              <div style={{ color: "var(--ink-3)", fontSize: 12.5 }}>
                {s.reg}{s.wait ? `. ${s.wait}` : ""}{s.status === "unstated" ? ". Order not stated in the sources" : ""}{s.status === "yearly" ? ". Every year" : ""}
              </div>
            </div>
          </div>
        ))}
      </div>
    </Plate>
  );
}

function AdviserCard() {
  return (
    <Plate style={{ padding: 20, display: "flex", gap: 14, alignItems: "flex-start" }}>
      <I n="headset" style={{ fontSize: 24, color: "var(--accent)", marginTop: 2 }} />
      <div style={{ flex: 1 }}>
        <div style={{ fontWeight: 600 }}>Talk to a person</div>
        <div style={{ color: "var(--ink-2)", fontSize: 14, margin: "2px 0 12px" }}>If something here does not fit your situation, an adviser can take over with a summary of this chat.</div>
        <button className="btn quiet small">Ask an adviser</button>
      </div>
    </Plate>
  );
}

function Chat() {
  return (
    <div className="page" style={{ height: "100dvh", overflow: "hidden", display: "flex", flexDirection: "column" }}>
      <Island active="ask" />
      <div style={{ flex: 1, minHeight: 0, width: "100%", maxWidth: 1280, margin: "0 auto", padding: "24px 32px 0",
                    display: "grid", gridTemplateColumns: "1fr 380px", gap: 36 }}>
        <div style={{ position: "relative", minHeight: 0, display: "flex", flexDirection: "column" }}>
          {/* scroll edge: content fades under the floating chrome instead of a hard divider */}
          <div style={{ flex: 1, minHeight: 0, overflow: "hidden", maxWidth: 740, width: "100%", margin: "0 auto",
                        display: "flex", flexDirection: "column", justifyContent: "flex-end",
                        WebkitMaskImage: "linear-gradient(to bottom, transparent 0, #000 64px)",
                        maskImage: "linear-gradient(to bottom, transparent 0, #000 64px)", paddingBottom: 130 }}>
            <Conversation />
          </div>
          <div style={{ position: "absolute", left: 0, right: 0, bottom: 22, maxWidth: 740, margin: "0 auto" }}>
            <div className="composer">
              <span className="field">Ask about a registration, a fee or your next step</span>
              <span className="lang"><I n="translate" />English</span>
              <span className="send"><I n="arrow-up" /></span>
            </div>
            <div className="fineprint">Answers come from official sources read on 23 October 2026. Confirm with the regulator before you pay.</div>
          </div>
        </div>
        <aside style={{ display: "flex", flexDirection: "column", gap: 16, paddingBottom: 24 }}>
          <PathPanel draft />
          <AdviserCard />
        </aside>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ path (checklist) */

function PathRow({ s, name, reg, line, cite, tag }) {
  return (
    <div style={{ display: "grid", gridTemplateColumns: "28px 1fr auto", gap: 16, padding: "18px 4px", alignItems: "start" }}>
      <StatusIcon s={s} />
      <div>
        <div style={{ fontWeight: 580, fontSize: 16 }}>{name}</div>
        <div style={{ color: "var(--ink-3)", fontSize: 13 }}>{reg}</div>
        <div style={{ color: "var(--ink-2)", fontSize: 14, marginTop: 6, maxWidth: 560 }}>{line}</div>
        <div className="cites">{cite}</div>
      </div>
      {tag}
    </div>
  );
}

function Path() {
  return (
    <div className="page">
      <Island active="path" />
      <div style={{ maxWidth: 1240, margin: "0 auto", padding: "44px 32px 64px", display: "grid", gridTemplateColumns: "1fr 360px", gap: 40 }}>
        <main>
          <h1 style={{ fontSize: 48, lineHeight: 1.04 }}>Your path</h1>
          <div style={{ display: "flex", alignItems: "center", gap: 18, margin: "12px 0 30px", color: "var(--ink-2)" }}>
            <span>Packaged zobo in Lagos. Business name. No customer records.</span>
            <span style={{ display: "flex", alignItems: "center", gap: 10, marginLeft: "auto" }}>
              <span style={{ display: "flex", gap: 4 }}>
                {[1, 0, 0, 0, 0, 0].map((d, i) => <span key={i} style={{ width: 22, height: 6, borderRadius: 999, background: d ? "var(--accent)" : "var(--hair)" }} />)}
              </span>
              <span style={{ fontWeight: 560, color: "var(--ink)" }}>1 of 6 done</span>
            </span>
          </div>

          {/* next step: the one thing to do now */}
          <Plate style={{ padding: 28, background: "linear-gradient(150deg, var(--accent-soft), var(--surface) 55%)" }}>
            <div style={{ display: "flex", gap: 16 }}>
              <StatusIcon s="ready" />
              <div style={{ flex: 1 }}>
                <span className="tag ready">Next up</span>
                <h2 style={{ fontSize: 28, margin: "10px 0 2px", letterSpacing: "-0.03em" }}>National Tax ID</h2>
                <div style={{ color: "var(--ink-3)", fontSize: 13.5 }}>Nigeria Revenue Service and Joint Revenue Board</div>
                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 22, marginTop: 20 }}>
                  <div>
                    <div style={{ fontWeight: 600, fontSize: 14 }}>How</div>
                    <div style={{ color: "var(--ink-2)", fontSize: 14.5 }}>Go to taxid.nrs.gov.ng and enter your CAC registration number. The portal shows your 13&#8209;digit Tax ID.</div>
                    <div className="cites"><Cite>Tax ID summary, S11</Cite></div>
                  </div>
                  <div>
                    <div style={{ fontWeight: 600, fontSize: 14 }}>Why now</div>
                    <div style={{ color: "var(--ink-2)", fontSize: 14.5 }}>NAFDAC's portal asks for it before your inspection application can be saved.</div>
                    <div className="cites"><Cite>NAFDAC summary, S4 p.2</Cite></div>
                  </div>
                </div>
                <div style={{ display: "flex", gap: 8, marginTop: 22 }}>
                  <button className="btn primary small">Mark as done<span className="nest"><I n="check" /></span></button>
                  <button className="btn quiet small"><I n="bell-simple" style={{ marginRight: 6 }} />Set a reminder</button>
                </div>
              </div>
            </div>
          </Plate>

          <h3 style={{ fontSize: 18, margin: "38px 0 6px", letterSpacing: "-0.01em" }}>After that</h3>
          <Plate style={{ padding: "4px 22px" }}>
            <PathRow s="blocked" name="NAFDAC production facility inspection" reg="NAFDAC"
              line="Send the application with evidence of CAC registration, a fumigation certificate, food handlers' medical tests and your label artwork."
              cite={<><Cite>NAFDAC summary, S4 p.3, 4.1</Cite></>} tag={<span className="tag blocked">After the Tax ID</span>} />
            <div style={{ height: 1, background: "var(--hair)" }} />
            <PathRow s="unstated" name="Lagos business premises registration" reg="Lagos State Internal Revenue Service"
              line="Up to ₦10,000 to register in urban areas. The sources do not say what must come first, so ask LIRS before you apply."
              cite={<Cite>Lagos premises summary, S9</Cite>} tag={<span className="tag unstated">Order not stated</span>} />
            <div style={{ height: 1, background: "var(--hair)" }} />
            <PathRow s="blocked" name="NAFDAC product registration" reg="NAFDAC"
              line="Samples are tested after a satisfactory inspection. On the kitchen-scale route, allow about 90 working days in total."
              cite={<><Cite>NAFDAC summary, S4 p.3, 5.1</Cite><Cite>S5 p.2</Cite></>} tag={<span className="tag blocked">After the inspection</span>} />
          </Plate>

          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 18, marginTop: 30 }}>
            <div>
              <h3 style={{ fontSize: 18, margin: "0 0 6px", letterSpacing: "-0.01em" }}>Every year</h3>
              <Plate style={{ padding: "4px 18px" }}>
                <PathRow s="yearly" name="Premises renewal" reg="LIRS" line="Up to ₦5,000 a year in urban areas." cite={<Cite>S9</Cite>} />
              </Plate>
            </div>
            <div>
              <h3 style={{ fontSize: 18, margin: "0 0 6px", letterSpacing: "-0.01em" }}>Done</h3>
              <Plate style={{ padding: "4px 18px" }}>
                <PathRow s="done" name="CAC business name" reg="CAC" line="Marked done on 21 October 2026." cite={<Cite>S1</Cite>} />
              </Plate>
            </div>
          </div>
        </main>

        <aside style={{ display: "flex", flexDirection: "column", gap: 16, paddingTop: 6 }}>
          <Plate style={{ padding: 20 }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <div style={{ fontWeight: 600 }}>Reminders</div>
              <I n="bell-simple" style={{ fontSize: 20, color: "var(--ink-3)" }} />
            </div>
            <div style={{ display: "flex", gap: 12, alignItems: "center", marginTop: 14, padding: 12, borderRadius: 16, background: "var(--surface-2)", boxShadow: "0 0 0 1px var(--hair)" }}>
              <div style={{ width: 44, textAlign: "center", lineHeight: 1.1 }}>
                <div style={{ fontSize: 11, color: "var(--accent-ink)", fontWeight: 600 }}>JAN</div>
                <div style={{ fontSize: 22, fontWeight: 640, letterSpacing: "-0.03em" }}>15</div>
              </div>
              <div><div style={{ fontWeight: 560, fontSize: 14.5 }}>National Tax ID</div><div style={{ color: "var(--ink-3)", fontSize: 12.5 }}>2027. Mock reminder, nothing is sent.</div></div>
            </div>
          </Plate>
          <Plate style={{ padding: 20 }}>
            <div style={{ fontWeight: 600 }}>Ask about your path</div>
            <div style={{ color: "var(--ink-2)", fontSize: 14, margin: "2px 0 14px" }}>Try "Why the Tax ID before NAFDAC?" or "How much is the premises fee?"</div>
            <div className="composer" style={{ boxShadow: "0 0 0 1px var(--hair)", padding: "5px 5px 5px 16px" }}>
              <span className="field" style={{ fontSize: 14 }}>Ask a question</span>
              <span className="send" style={{ width: 34, height: 34, fontSize: 16 }}><I n="arrow-up" /></span>
            </div>
          </Plate>
          <AdviserCard />
          <div style={{ color: "var(--ink-3)", fontSize: 12.5, padding: "4px 8px" }}>
            <I n="books" style={{ marginRight: 6 }} />Built from 11 official sources read on 23 October 2026.
          </div>
        </aside>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ mobile, in Pidgin */

function Mobile() {
  return (
    <div className="page" style={{ height: "100dvh", overflow: "hidden", position: "relative", display: "flex", flexDirection: "column" }}>
      <header style={{ display: "flex", alignItems: "center", gap: 12, padding: "16px 16px 12px",
                       background: "var(--glass)", backdropFilter: "blur(22px) saturate(180%)", WebkitBackdropFilter: "blur(22px) saturate(180%)",
                       boxShadow: "0 1px 0 var(--hair)" }}>
        <I n="caret-left" style={{ fontSize: 22, color: "var(--ink-2)" }} />
        <span className="mark">N</span>
        <div style={{ flex: 1, lineHeight: 1.2 }}>
          <div style={{ fontWeight: 620 }}>Navigator</div>
          <div style={{ color: "var(--ink-3)", fontSize: 12.5 }}>Replying in Pidgin</div>
        </div>
        <span className="avatar" style={{ width: 32, height: 32 }}>FA</span>
      </header>

      <div style={{ flex: 1, padding: "18px 16px", display: "flex", flexDirection: "column", gap: 16, fontSize: 15 }}>
        <div style={{ alignSelf: "center", color: "var(--ink-3)", fontSize: 12 }}>Today</div>
        <div className="msg-user" style={{ maxWidth: "84%" }}>Abeg, I don finish my CAC registration. Wetin remain?</div>
        <div className="msg-agent" style={{ gap: 10 }}>
          <span className="who" style={{ width: 26, height: 26, fontSize: 14 }}><I n="path" /></span>
          <div className="body">
            <p>Well done! Na your Tax ID be the next step. You go collect am for taxid.nrs.gov.ng with your CAC registration number.</p>
            <div className="cites" style={{ marginTop: 0, marginBottom: 10 }}><Cite>Tax ID summary, S11</Cite></div>
            <p>After dat, NAFDAC go inspect your production room. Their portal go check your Tax ID first.</p>
            <div className="cites" style={{ marginTop: 0 }}><Cite>NAFDAC summary, S4 p.2</Cite></div>
          </div>
        </div>
      </div>

      {/* modal task: dim the conversation, sheet rises from the bottom where it will return */}
      <div style={{ position: "absolute", inset: 0, background: "rgba(10, 14, 12, 0.28)" }} />
      <div className="sheet" style={{ position: "absolute", left: 0, right: 0, bottom: 0 }}>
        <div className="grabber" />
        <div style={{ display: "flex", gap: 12, alignItems: "flex-start" }}>
          <span className="status ready"><I n="check" /></span>
          <div>
            <div style={{ fontWeight: 620, fontSize: 17, letterSpacing: "-0.01em", lineHeight: 1.3 }}>Make I mark "CAC business name registration" as done?</div>
            <div style={{ color: "var(--ink-2)", fontSize: 14, marginTop: 4 }}>Your path go update. Nothing go change if you no agree.</div>
          </div>
        </div>
        <div style={{ display: "grid", gap: 10, marginTop: 20 }}>
          <button className="btn primary" style={{ justifyContent: "space-between", width: "100%" }}>Yes, mark am<span className="nest"><I n="check" /></span></button>
          <button className="btn quiet" style={{ justifyContent: "center", width: "100%", padding: "13px 20px" }}>No, wait</button>
        </div>
      </div>
    </div>
  );
}

const SCREENS = { landing: Landing, chat: Chat, path: Path, mobile: Mobile };
const Screen = SCREENS[SCREEN] || Landing;
ReactDOM.createRoot(document.getElementById("root")).render(<Screen />);
