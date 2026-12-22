// The architecture drawings, hand-placed SVG themed by the app's colour tokens:
// - DetailDiagram: every part and wire; `active` lights the parts one flow step uses
// - ZoomPane: + / - / Fit, Ctrl and the wheel (or a trackpad pinch), drag to move when zoomed in
// - Arrowheads, Wire, Cylinder, roundedPath: drawing pieces shared with the overview pictures (Overview.jsx)
import { useCallback, useEffect, useRef, useState } from "react";
import { I } from "../components/ui.jsx";
import { SIZE, bands, edges, lanes, nodes } from "./detail.js";

// ---------- zoom ----------

const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

export function ZoomPane({ children, label }) {
  const [view, setView] = useState({ scale: 1, x: 0, y: 0 });
  const box = useRef(null);
  const drag = useRef(null);

  const zoomBy = useCallback((factor, cx, cy) => {
    setView((v) => {
      const scale = clamp(v.scale * factor, 1, 4);
      const rect = box.current?.getBoundingClientRect();
      const px = cx ?? (rect ? rect.width / 2 : 0);
      const py = cy ?? (rect ? rect.height / 2 : 0);
      // keep the point under the cursor (or the centre) where it is
      const k = scale / v.scale;
      return scale === 1 ? { scale: 1, x: 0, y: 0 } : { scale, x: px - (px - v.x) * k, y: py - (py - v.y) * k };
    });
  }, []);

  useEffect(() => {
    const el = box.current;
    if (!el) return undefined;
    const onWheel = (e) => {
      if (!e.ctrlKey) return;   // plain wheel scrolls the page; Ctrl+wheel and trackpad pinch zoom
      e.preventDefault();
      const rect = el.getBoundingClientRect();
      zoomBy(e.deltaY < 0 ? 1.15 : 1 / 1.15, e.clientX - rect.left, e.clientY - rect.top);
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [zoomBy]);

  const onPointerDown = (e) => {
    if (view.scale === 1) return;
    drag.current = { x: e.clientX - view.x, y: e.clientY - view.y };
    e.currentTarget.setPointerCapture(e.pointerId);
  };
  const onPointerMove = (e) => {
    if (!drag.current) return;
    setView((v) => ({ ...v, x: e.clientX - drag.current.x, y: e.clientY - drag.current.y }));
  };
  const onPointerUp = () => { drag.current = null; };

  return (
    <div className="zoom">
      <div className="zoom-tools">
        <span className="zoom-hint">Zoom with + and -, or Ctrl and the wheel; drag to move once zoomed in.</span>
        <div className="zoom-buttons">
          <button type="button" className="btn quiet small" onClick={() => zoomBy(1.25)} aria-label="Zoom in">+</button>
          <button type="button" className="btn quiet small" onClick={() => zoomBy(1 / 1.25)} aria-label="Zoom out">-</button>
          <button type="button" className="btn quiet small" onClick={() => setView({ scale: 1, x: 0, y: 0 })}>Fit</button>
        </div>
      </div>
      <div ref={box} className={`zoom-box ${view.scale > 1 ? "zoomed" : ""}`} aria-label={label}
           onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={onPointerUp} onPointerCancel={onPointerUp}>
        <div className="zoom-content" style={{ transform: `translate(${view.x}px, ${view.y}px) scale(${view.scale})` }}>
          {children}
        </div>
      </div>
    </div>
  );
}

// ---------- shared drawing bits ----------

export function Arrowheads() {
  return (
    <defs>
      <marker id="arch-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
        <path d="M0,0 L10,5 L0,10 z" className="arch-head" />
      </marker>
      <marker id="arch-arrow-on" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
        <path d="M0,0 L10,5 L0,10 z" className="arch-head on" />
      </marker>
    </defs>
  );
}

// a polyline with rounded corners
export function roundedPath(points, r = 8) {
  let d = `M${points[0][0]},${points[0][1]}`;
  for (let i = 1; i < points.length; i += 1) {
    const [x, y] = points[i];
    if (i === points.length - 1) { d += ` L${x},${y}`; break; }
    const [px, py] = points[i - 1];
    const [nx, ny] = points[i + 1];
    const inLen = Math.hypot(x - px, y - py);
    const outLen = Math.hypot(nx - x, ny - y);
    const k = Math.min(r, inLen / 2, outLen / 2);
    const ax = x - ((x - px) / inLen) * k;
    const ay = y - ((y - py) / inLen) * k;
    const bx = x + ((nx - x) / outLen) * k;
    const by = y + ((ny - y) / outLen) * k;
    d += ` L${ax},${ay} Q${x},${y} ${bx},${by}`;
  }
  return d;
}

export function Wire({ d, on, dashed, arrow = true, start = false }) {
  const head = `url(#${on ? "arch-arrow-on" : "arch-arrow"})`;
  return (
    <>
      <path d={d} className="arch-halo" />
      <path d={d} className={`arch-wire ${on ? "on" : ""} ${dashed ? "dashed" : ""}`}
            markerEnd={arrow ? head : undefined} markerStart={start ? head : undefined} />
    </>
  );
}

// a database, drawn as a cylinder (the overview pictures in Overview.jsx)
export function Cylinder({ x, y }) {
  return (
    <g transform={`translate(${x} ${y})`}>
      <path className="arch-icon-fill" d="M-22 0 v34 a22 7 0 0 0 44 0 v-34" />
      <ellipse className="arch-icon-fill" cx="0" cy="0" rx="22" ry="7" />
      <path className="arch-icon" d="M-22 12 a22 7 0 0 0 44 0 M-22 23 a22 7 0 0 0 44 0" />
    </g>
  );
}

// ---------- the engineering detail ----------

export function DetailDiagram({ active = null }) {
  const litNode = (id) => active?.nodes.includes(id);
  const litEdge = (id) => active?.edges.includes(id);
  const dim = active != null;
  return (
    <svg viewBox={`0 0 ${SIZE.w} ${SIZE.h}`} className={`arch-svg detail ${dim ? "tracing" : ""}`} role="img"
         aria-label="Every part of the Navigator: the website, the FastAPI server, the Strands agent with its tools and hooks, our own rules, the connections to Bedrock and Neo4j, the files on the server's disk, and the build steps run once.">
      <Arrowheads />
      {lanes.map((l) => (
        <g key={l.id}>
          <rect className="arch-lane" x={l.x - 8} y={44} width={l.w + 16} height={516} rx={12} />
          <text className="arch-lane-title" x={l.x} y={66}>{l.title}</text>
          <text className="arch-label" x={l.x} y={82}>{l.sub}</text>
        </g>
      ))}
      {bands.map((b) => (
        <g key={b.id}>
          <rect className="arch-group" x={b.x} y={b.y} width={b.w} height={b.h} rx={12} />
          <text className="arch-label" x={b.x + b.w - 12} y={b.y + b.h - 8} textAnchor="end">{b.title}</text>
        </g>
      ))}
      {edges.map((e) => (
        <g key={e.id} className={dim && !litEdge(e.id) ? "faded" : ""}>
          <Wire d={roundedPath(e.points)} on={litEdge(e.id)} dashed={e.dashed} />
          {e.label && <text className="arch-label" x={e.at[0]} y={e.at[1]} textAnchor="middle">{e.label}</text>}
        </g>
      ))}
      {nodes.map((nd) => (
        <g key={nd.id} className={`arch-node ${litNode(nd.id) ? "on" : ""} ${dim && !litNode(nd.id) ? "faded" : ""}`}>
          <rect x={nd.x} y={nd.y} width={nd.w} height={nd.h} rx={10}
                className={`arch-box ${nd.external ? "external" : ""} ${nd.build ? "build" : ""}`} />
          <text className="arch-name small" x={nd.x + 12} y={nd.y + 24}>{nd.title}</text>
          <text className="arch-sub small" x={nd.x + 12} y={nd.y + 42}>{nd.sub}</text>
        </g>
      ))}
    </svg>
  );
}
