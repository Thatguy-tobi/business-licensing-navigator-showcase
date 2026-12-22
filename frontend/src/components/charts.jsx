// Small hand-built charts for the admin usage page (no chart library).
// Rules followed (from the dataviz guide): one series per chart in the chart colour, no dual axes,
// columns at most 24px wide with a 4px rounded end and a square base, solid hairline gridlines,
// a label only on the highest column, every mark hoverable and focusable, and every value also
// in a table on the page, so the tooltip never hides anything.
import { useEffect, useRef, useState } from "react";
import { I } from "./ui.jsx";

const compact = new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 });
const full = new Intl.NumberFormat("en");
export const fmtCompact = (n) => compact.format(n);
export const fmtFull = (n) => full.format(n);
export const fmtDay = (iso) =>
  new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });

// Width of an element, kept up to date as the window resizes.
function useWidth(ref) {
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, [ref]);
  return width;
}

// A round top for the y axis (1, 2 or 5 times a power of ten) and four ticks up to it.
function niceScale(max) {
  const raw = Math.max(max, 1) / 4;
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 5, 10].map((m) => m * power).find((s) => s >= raw);
  return { top: step * 4, ticks: [0, 1, 2, 3, 4].map((n) => n * step) };
}

// A column: square at the baseline, 4px rounded at the data end.
function columnPath(x, y, w, h) {
  const r = Math.min(4, w / 2, h);
  return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`;
}

function Tooltip({ x, y, width, children }) {
  const left = Math.min(Math.max(x, 70), width - 70);   // keep it inside the card
  return <div className="tip" style={{ left, top: y }} role="status">{children}</div>;
}

// Columns over time, one series. rows: [{date, ...}], value(row) gives the height.
export function ColumnChart({ rows, value, unit, extra }) {
  const box = useRef(null);
  const width = useWidth(box);
  const [active, setActive] = useState(null);
  const PLOT = 170, AXIS = 26, LEFT = 40, TOP = 22;
  const values = rows.map(value);
  const peak = Math.max(...values);
  const { top, ticks } = niceScale(peak);
  const plotW = Math.max(width - LEFT, 0);
  const band = rows.length ? plotW / rows.length : 0;
  const barW = Math.max(2, Math.min(24, band * 0.62));
  const y = (v) => TOP + PLOT - (v / top) * PLOT;
  const labelEvery = Math.max(1, Math.ceil(52 / Math.max(band, 1)));   // keep date labels about 52px apart
  const peakIndex = peak > 0 ? values.lastIndexOf(peak) : -1;

  return (
    <div ref={box} className="chart-box" onMouseLeave={() => setActive(null)}>
      {width > 0 && (
        <svg width={width} height={TOP + PLOT + AXIS} role="group" aria-label={`${unit} per day`}>
          {ticks.map((t) => (
            <g key={t}>
              <line x1={LEFT} x2={width} y1={y(t)} y2={y(t)} className="grid" />
              <text x={LEFT - 8} y={y(t) + 4} textAnchor="end" className="axis">{fmtCompact(t)}</text>
            </g>
          ))}
          {rows.map((row, i) => {
            const v = values[i];
            const cx = LEFT + band * i + band / 2;
            return (
              <g key={row.date}>
                {v > 0 && (
                  <path d={columnPath(cx - barW / 2, y(v), barW, TOP + PLOT - y(v))} className="col"
                        style={{ opacity: active === null || active === i ? 1 : 0.4 }} />
                )}
                {i === peakIndex && active === null && (
                  <text x={cx} y={y(v) - 7} textAnchor="middle" className="peak">{fmtCompact(v)}</text>
                )}
                {(rows.length - 1 - i) % labelEvery === 0 && (
                  <text x={cx} y={TOP + PLOT + 18} textAnchor="middle" className="axis">{fmtDay(row.date)}</text>
                )}
                {/* the hit area is the whole day's band, not just the painted column */}
                <rect x={LEFT + band * i} y={TOP} width={band} height={PLOT} fill="transparent" tabIndex={0}
                      aria-label={`${fmtDay(row.date)}: ${fmtFull(v)} ${unit}`}
                      onMouseEnter={() => setActive(i)} onFocus={() => setActive(i)} onBlur={() => setActive(null)} />
              </g>
            );
          })}
          <line x1={LEFT} x2={width} y1={TOP + PLOT} y2={TOP + PLOT} className="baseline" />
        </svg>
      )}
      {active !== null && (
        <Tooltip x={LEFT + band * active + band / 2} y={Math.max(y(values[active]) - 12, 0)} width={width}>
          <div><strong>{fmtFull(values[active])}</strong> {unit}</div>
          <span>{fmtDay(rows[active].date)}{extra ? ` · ${extra(rows[active])}` : ""}</span>
        </Tooltip>
      )}
    </div>
  );
}

// Horizontal bars, one row per tool, the count at the bar's tip and failures beside it.
export function BarList({ rows }) {
  const peak = Math.max(1, ...rows.map((r) => r.calls));
  const [active, setActive] = useState(null);
  return (
    <div className="barlist" onMouseLeave={() => setActive(null)}>
      {rows.map((row, i) => (
        <div key={row.tool} className={`bar-row ${active === i ? "on" : ""}`} tabIndex={0}
             onMouseEnter={() => setActive(i)} onFocus={() => setActive(i)} onBlur={() => setActive(null)}
             aria-label={`${row.tool}: ${row.calls} calls, ${row.errors} failed`}>
          <span className="mono bar-name">{row.tool}</span>
          {/* the lane leaves room on the right, so even the longest bar has its count at the tip */}
          <span className="bar-lane">
            <span className="bar" style={{ width: `${(row.calls / peak) * 100}%`, opacity: active === null || active === i ? 1 : 0.4 }} />
            <span className="bar-value" style={{ left: `calc(${(row.calls / peak) * 100}% + 8px)` }}>
              {fmtFull(row.calls)}
              {row.errors > 0 && <span className="failed"><I n="warning-circle" />{row.errors} failed</span>}
            </span>
          </span>
        </div>
      ))}
    </div>
  );
}
