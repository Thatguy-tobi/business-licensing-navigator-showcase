// The part of the knowledge graph behind an answer (src/logic/graph_view.py on the server):
// a Mermaid diagram, then why each arrow is there, with its source. Mermaid is loaded only when the
// first diagram is shown, so the chat page itself stays light.
import { useEffect, useId, useRef, useState } from "react";
import { useApp } from "../state.jsx";
import { Cite } from "./ui.jsx";

let mermaidReady = null;
const loadMermaid = () => (mermaidReady ||= import("mermaid").then(({ default: mermaid }) => mermaid));

// The server colours the step boxes for a light page (its classDef lines, graph_view.py); on a dark page
// each gets the matching dark colours from styles.css instead. A class not listed here keeps its colours.
const DARK_CLASSES = {
  done: "fill:#46c08d,color:#06130d,stroke:#46c08d",
  ready: "fill:#1b2d29,color:#eceef0,stroke:#46c08d,stroke-width:2px",
  focus: "fill:#1b2d29,color:#eceef0,stroke:#46c08d,stroke-width:2px",
  blocked: "fill:#1b1e22,color:#b3b8bf,stroke:#5c636b",
  order_not_stated: "fill:#15171a,color:#b3b8bf,stroke:#5c636b,stroke-dasharray:4 3",
};
const forTheme = (source, theme) => (theme !== "dark" ? source
  : source.replace(/^(\s*classDef\s+(\w+)\s+).*$/gm, (line, head, name) => (DARK_CLASSES[name] ? head + DARK_CLASSES[name] : line)));

export default function GraphView({ graph, showReasons = true }) {
  const { theme } = useApp();
  const box = useRef(null);
  const id = `g${useId().replace(/[^a-zA-Z0-9]/g, "")}`;
  const [failed, setFailed] = useState(false);

  // drawn again when the user switches between light and dark
  useEffect(() => {
    let cancelled = false;
    loadMermaid()
      .then((mermaid) => {
        mermaid.initialize({ startOnLoad: false, securityLevel: "strict", theme: theme === "dark" ? "dark" : "default",
                             flowchart: { useMaxWidth: true, htmlLabels: true } });
        return mermaid.render(id, forTheme(graph.mermaid, theme));
      })
      .then(({ svg }) => { if (!cancelled && box.current) box.current.innerHTML = svg; })   // Mermaid's own SVG, strict mode
      .catch(() => { if (!cancelled) setFailed(true); });
    return () => { cancelled = true; };
  }, [graph.mermaid, id, theme]);

  const names = Object.fromEntries(graph.nodes.map((node) => [node.id, node.label]));
  const reasons = graph.edges.filter((edge) => edge.reason);
  return (
    <div className="graph-view">
      {failed ? <pre className="graph-text">{graph.text}</pre> : <div ref={box} className="graph-diagram" aria-label={graph.title} />}
      {showReasons && reasons.length > 0 && (
        <ol className="graph-reasons">
          {reasons.map((edge, i) => (
            <li key={i}>
              <b>{names[edge.to]}</b> needs <b>{names[edge.from]}</b> first: {edge.reason}
              {edge.cite && <div className="cites"><Cite>{edge.cite}</Cite></div>}
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
