// Small building blocks shared by every page: icons, citations, the double-bezel card, step status
// icons, the floating navigation (with the reply-language switch and the user switcher), and the
// "Talk to a person" card.
import {
  ArrowCounterClockwise, ArrowRight, ArrowUp, ArrowUpRight, ArrowsClockwise, BellSimple, Books, CaretDown, CaretLeft,
  CaretRight, ChartBar, ChatCircleText, Check, CircleDashed, Clock, Coins, Drop, FileText, Gauge, Graph, Headset, Info,
  Key, ListChecks, LockSimple, Moon, Path as PathGlyph, Pill, Plugs, Plus, Question, SealCheck, ShieldCheck, Storefront,
  Sun, Table, Translate, TreeStructure, User, WarningCircle, Wrench, X,
} from "@phosphor-icons/react";
import { useEffect, useRef, useState } from "react";
import { Link, NavLink, useNavigate } from "react-router-dom";
import { LANGUAGES, useApp, validUserId } from "../state.jsx";

const ICONS = {
  "arrow-counter-clockwise": ArrowCounterClockwise, "arrow-right": ArrowRight, "arrow-up": ArrowUp,
  "arrow-up-right": ArrowUpRight, "arrows-clockwise": ArrowsClockwise, "bell-simple": BellSimple, books: Books,
  "caret-down": CaretDown, "caret-left": CaretLeft, "caret-right": CaretRight, "chart-bar": ChartBar,
  "chat-circle-text": ChatCircleText, check: Check, "circle-dashed": CircleDashed, clock: Clock, coins: Coins, drop: Drop,
  "file-text": FileText, gauge: Gauge, graph: Graph, headset: Headset, info: Info, key: Key, "list-checks": ListChecks,
  "lock-simple": LockSimple, moon: Moon, path: PathGlyph, pill: Pill, plugs: Plugs, plus: Plus, question: Question,
  "seal-check": SealCheck, "shield-check": ShieldCheck, storefront: Storefront, sun: Sun, table: Table, translate: Translate,
  "tree-structure": TreeStructure, user: User, "warning-circle": WarningCircle, wrench: Wrench, x: X,
};

// Phosphor Light icons; size follows the surrounding font size, like the mockups' icon font.
export function I({ n, style }) {
  const Glyph = ICONS[n] || Info;
  return <Glyph weight="light" size="1em" style={{ flex: "none", ...style }} aria-hidden="true" />;
}

export const Cite = ({ children }) => <span className="cite"><I n="file-text" />{children}</span>;

export function Plate({ children, style, className = "", outerStyle }) {
  return (
    <div className={`bezel ${className}`} style={outerStyle}>
      <div className="plate" style={style}>{children}</div>
    </div>
  );
}

// the plan's step statuses (src/logic/graph.py) mapped to the mockup's status icons
export const STEP_ICON = { done: "done", ready: "ready", blocked: "blocked", order_not_stated: "unstated" };

export function StatusIcon({ s }) {
  const map = { done: ["done", "check"], ready: ["ready", "arrow-right"], blocked: ["blocked", "lock-simple"],
                unstated: ["unstated", "question"], yearly: ["blocked", "arrows-clockwise"] };
  const [cls, icon] = map[s] || map.blocked;
  return <span className={`status ${cls}`}><I n={icon} /></span>;
}

const initials = (userId) => userId.replace(/^demo[-_]/i, "").split(/[-_. ]+/).filter(Boolean)
  .map((part) => part[0]).join("").slice(0, 2).toUpperCase() || "U";

// Switch to another synthetic user (each has their own checklist and conversation).
function UserMenu() {
  const { userId, setUserId, theme, setTheme } = useApp();
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState(userId);
  const box = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const close = (event) => { if (box.current && !box.current.contains(event.target)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);
  const valid = validUserId(draft.trim());
  const save = (event) => {
    event.preventDefault();
    if (setUserId(draft.trim())) setOpen(false);
  };
  return (
    <div className="user-menu" ref={box}>
      <button className="avatar" onClick={() => { setDraft(userId); setOpen(!open); }} aria-label={`User ${userId}`}
              aria-expanded={open} title={userId}>{initials(userId)}</button>
      {open && (
        <form className="user-pop" onSubmit={save}>
          <div className="user-pop-title">Test user</div>
          <div className="user-pop-sub">Each user has their own checklist and conversation. Synthetic users only.</div>
          <input id="user-id" value={draft} onChange={(e) => setDraft(e.target.value)} aria-label="User id" autoFocus />
          {!valid && <div className="field-error">1 to 64 characters, without \ / : * ? " &lt; &gt; |</div>}
          <button className="btn primary small" type="submit" disabled={!valid}>Switch user<span className="nest"><I n="user" /></span></button>
          {/* on narrow phones the light/dark button does not fit in the island, so it lives here */}
          <div className="user-pop-theme">
            <div className="user-pop-title">Appearance</div>
            <div className="seg" role="group" aria-label="Appearance">
              {[["light", "Light"], ["dark", "Dark"]].map(([key, label]) => (
                <button key={key} type="button" className={theme === key ? "on" : ""} aria-pressed={theme === key}
                        onClick={() => setTheme(key)}>{label}</button>
              ))}
            </div>
          </div>
        </form>
      )}
    </div>
  );
}

// Light or dark. Until the user clicks it the page follows the device setting; after that their pick
// is remembered in this browser.
function ThemeButton() {
  const { theme, setTheme } = useApp();
  const other = theme === "dark" ? "light" : "dark";
  return (
    <button type="button" className="theme-toggle" onClick={() => setTheme(other)}
            aria-label={`Switch to ${other} mode`} title={`Switch to ${other} mode`}>
      <I n={theme === "dark" ? "sun" : "moon"} />
    </button>
  );
}

// The floating "island" navigation. On the landing page it shows marketing links; inside the app it
// shows the app's sections, the reply-language switch, light or dark, and the user.
export function Island({ landing }) {
  const { language, setLanguage } = useApp();
  const link = ({ isActive }) => `navlink ${isActive ? "on" : ""}`;
  return (
    <nav className={landing ? "island" : "island island-app"}>
      <Link to="/" className="brand" aria-label="Navigator"><span className="mark">N</span><span className="brand-name">Navigator</span></Link>
      {landing ? (
        <>
          <a className="navlink optional" href="#how">How it works</a>
          <a className="navlink optional" href="#covers">What it covers</a>
          <a className="navlink optional" href="#sources">Sources</a>
          <Link className="navlink optional" to="/architecture">Architecture</Link>
          <ThemeButton />
          <span style={{ width: 4 }} />
          <Link to="/chat" className="btn primary small">Start my checklist<span className="nest"><I n="arrow-up-right" /></span></Link>
        </>
      ) : (
        <>
          <NavLink to="/chat" className={link}>Ask</NavLink>
          <NavLink to="/path" end className={link}>My path</NavLink>
          <NavLink to="/reminders" className={(state) => `${link(state)} optional`}>Reminders</NavLink>
          <NavLink to="/filing" className={(state) => `${link(state)} optional`}>Filing</NavLink>
          <NavLink to="/admin/usage" className={(state) => `${link(state)} optional`}>Usage</NavLink>
          <NavLink to="/architecture" className={(state) => `${link(state)} optional`}>Architecture</NavLink>
          <div className="seg" role="group" aria-label="Reply language">
            {LANGUAGES.map(([key, label]) => (
              <button key={key} type="button" className={language === key ? "on" : ""} aria-pressed={language === key}
                      title={key === "auto" ? "Reply in the language you write in" : `Always reply in ${label}`}
                      onClick={() => setLanguage(key)}>{label}</button>
            ))}
          </div>
          <ThemeButton />
          <UserMenu />
        </>
      )}
    </nav>
  );
}

// "Talk to a person": asks the agent to hand over (its handoff_to_human tool opens a mock ticket).
export function AdviserCard() {
  const navigate = useNavigate();
  return (
    <Plate style={{ padding: 20, display: "flex", gap: 14, alignItems: "flex-start" }}>
      <I n="headset" style={{ fontSize: 24, color: "var(--accent)", marginTop: 2 }} />
      <div style={{ flex: 1 }}>
        <div style={{ fontWeight: 600 }}>Talk to a person</div>
        <div style={{ color: "var(--ink-2)", fontSize: 14, margin: "2px 0 12px" }}>If something here does not fit your situation, an adviser can take over with a summary of this chat.</div>
        <button className="btn quiet small" onClick={() => navigate(`/chat?say=${encodeURIComponent("I would like to talk to a person, please.")}`)}>Ask an adviser</button>
      </div>
    </Plate>
  );
}
