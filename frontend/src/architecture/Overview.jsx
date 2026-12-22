// The two overview pictures of the System architecture tab, hand-placed SVG themed by the app's tokens:
// - LayersDiagram: top to bottom, who asks, the part we built, the rented AI, the knowledge, its sources
// - ColumnsDiagram: left to right, what was built once, the checked knowledge, every question
// Both take `stage`, an index into OVERVIEW_STAGES, and light that hop (the animated view).
import { Arrowheads, Cylinder, Wire, roundedPath } from "./Diagrams.jsx";

// hops the animated view walks through, with what each one means in plain words
export const OVERVIEW_STAGES = [
  { edge: "in", text: "Amaka asks on her phone: “Wetin I need to sell zobo for Lagos?”" },
  { edge: "claude", text: "The server passes the question to Claude, which decides what to look up." },
  { edge: "graph", text: "The knowledge graph says which registrations apply, in what order, with sources." },
  { edge: "passages", text: "Search finds the checked passages with the details, using Cohere to match by meaning." },
  { edge: "fees", text: "For any fee, the checked fee table is looked up exactly, with the page it came from." },
  { edge: "claude", text: "Claude writes the answer in Pidgin, citing the official source for each step." },
  { edge: "out", text: "The answer streams back to her phone; a sentence with an amount waits until the amount is checked." },
  { edge: "plans", text: "She says “save am”; after the yes/no card and her yes, the plan is saved." },
];

const litBy = (stage) => {
  const edge = stage == null ? null : OVERVIEW_STAGES[stage]?.edge;
  return (key) => edge === key;
};

const RULES = ["reads English and Pidgin", "the AI picks what to look up", "works out the order itself",
  "asks yes or no before saving", "checks every amount first", "cites the official source"];

// ---------- small icons ----------

function Laptop({ x, y }) {
  return (
    <g transform={`translate(${x} ${y})`}>
      <rect className="arch-icon" x="4" y="0" width="44" height="28" rx="3" />
      <path className="arch-icon" d="M-4 34 h60 l-5 -6 h-50 z" />
    </g>
  );
}

function Phone({ x, y }) {
  return (
    <g transform={`translate(${x} ${y})`}>
      <rect className="arch-icon" x="0" y="0" width="22" height="38" rx="4" />
      <line className="arch-icon" x1="8" y1="32" x2="14" y2="32" />
    </g>
  );
}

function Chip({ x, y }) {
  return (
    <g transform={`translate(${x} ${y})`}>
      <rect className="arch-icon" x="0" y="0" width="24" height="24" rx="3" />
      <rect className="arch-icon" x="7" y="7" width="10" height="10" rx="2" />
      <path className="arch-icon" d="M6 -4 v4 M12 -4 v4 M18 -4 v4 M6 24 v4 M12 24 v4 M18 24 v4" />
    </g>
  );
}

function Lens({ x, y }) {
  return (
    <g transform={`translate(${x} ${y})`}>
      <circle className="arch-icon" cx="10" cy="10" r="9" />
      <line className="arch-icon" x1="17" y1="17" x2="25" y2="25" />
    </g>
  );
}

function Globe({ x, y }) {
  return (
    <g transform={`translate(${x} ${y})`}>
      <circle className="arch-icon" cx="0" cy="0" r="12" />
      <path className="arch-icon" d="M-12 0 h24 M0 -12 c-7 8 -7 16 0 24 M0 -12 c7 8 7 16 0 24" />
    </g>
  );
}

// a short line of text in a rounded box
function Pill({ x, y, w, text }) {
  return (
    <g>
      <rect className="arch-box" x={x} y={y} width={w} height={30} rx={15} />
      <text className="arch-text" x={x + w / 2} y={y + 19.5} textAnchor="middle">{text}</text>
    </g>
  );
}

// ---------- Layers ----------

export function LayersDiagram({ stage = null }) {
  const on = litBy(stage);
  return (
    <svg viewBox="0 0 1160 770" className="arch-svg" role="img"
         aria-label="Layers, top to bottom: people on the website; the Navigator server we built, with its rules; the rented AI on Amazon Bedrock; the checked knowledge in Neo4j and the saved plans; and, at the bottom, the official government sites it was built from once.">
      <Arrowheads />
      <rect className="arch-lane" x="20" y="20" width="1120" height="96" rx="14" />
      <text className="arch-eyebrow" x="44" y="48">PEOPLE</text>
      <Laptop x={420} y={44} />
      <Phone x={496} y={40} />
      <text className="arch-name" x="548" y="62">Website, on a laptop or a phone</text>
      <text className="arch-sub" x="548" y="82">people ask in English or Nigerian Pidgin</text>

      <Wire d="M560 118 V158" on={on("in")} />
      <Wire d="M640 160 V120" on={on("out")} />
      <text className="arch-label" x="552" y="143" textAnchor="end">question</text>
      <text className="arch-label" x="648" y="143">answer, word by word</text>

      <rect className="arch-built" x="20" y="160" width="1120" height="136" rx="14" />
      <text className="arch-eyebrow" x="44" y="188">THE PART WE BUILT</text>
      <text className="arch-title" x="44" y="220">Navigator server</text>
      <text className="arch-sub" x="44" y="242">FastAPI and a Strands agent</text>
      <text className="arch-sub" x="44" y="260">this computer today, Amazon AgentCore next</text>
      {RULES.map((rule, i) => (
        <Pill key={rule} x={392 + (i % 3) * 240} y={i < 3 ? 184 : 232} w={232} text={rule} />
      ))}

      <rect className="arch-group" x="20" y="336" width="1120" height="112" rx="12" />
      <text className="arch-label" x="212" y="349">rented AI, on Amazon Bedrock</text>
      <rect className="arch-box" x="40" y="352" width="300" height="80" rx="10" />
      <Chip x={60} y={372} />
      <text className="arch-name" x="100" y="380">Claude Haiku</text>
      <text className="arch-sub" x="100" y="399">understands, decides, writes</text>
      <text className="arch-sub" x="100" y="416">backup: the Anthropic API</text>
      <rect className="arch-box" x="640" y="352" width="340" height="80" rx="10" />
      <Lens x={658} y={372} />
      <text className="arch-name" x="696" y="380">Cohere Embed</text>
      <text className="arch-sub" x="696" y="399">finds passages by meaning</text>
      <text className="arch-sub" x="696" y="416">backup: Voyage AI</text>

      <Wire d="M190 298 V350" start on={on("claude")} />
      <text className="arch-label" x="198" y="322">asks, gets the answer</text>
      <Wire d="M400 298 V488" on={on("graph")} />
      <text className="arch-label" x="408" y="322">the steps</text>
      <Wire d="M540 298 V488" on={on("fees")} />
      <text className="arch-label" x="548" y="322">the fees</text>
      <Wire d="M810 298 V350" on={on("passages")} />
      <text className="arch-label" x="818" y="322">details</text>
      <Wire d="M750 434 V488" on={on("passages")} />
      <Wire d="M910 434 V488" on={on("passages")} />
      <text className="arch-label" x="758" y="462">searches</text>
      <Wire d="M1080 298 V488" on={on("plans")} />
      <text className="arch-label" x="1072" y="322" textAnchor="end">saves after a yes</text>

      <rect className="arch-group" x="320" y="470" width="680" height="190" rx="12" />
      <text className="arch-label" x="660" y="648" textAnchor="middle">Neo4j database, in the cloud</text>
      {[[400, "Knowledge graph", "which licence first,", "and why"],
        [540, "Checked fees", "456 amounts,", "looked up exactly"],
        [750, "Summary passages", "95, from 8 checked", "summaries"],
        [910, "Official documents", "447, from 20 sources,", "for detail; not checked"],
        [1080, "Saved plans", "each checklist,", "kept on the server"]].map(([x, name, a, b]) => (
        <g key={name}>
          <Cylinder x={x} y={500} />
          <text className="arch-name" x={x} y="570" textAnchor="middle">{name}</text>
          <text className="arch-sub" x={x} y="588" textAnchor="middle">{a}</text>
          <text className="arch-sub" x={x} y="604" textAnchor="middle">{b}</text>
        </g>
      ))}

      <rect className="arch-group" x="320" y="696" width="680" height="56" rx="12" />
      <Globe x={352} y={724} />
      <text className="arch-name" x="376" y="720">Official government sites</text>
      <text className="arch-sub" x="376" y="739">CAC · NAFDAC · PCN · NDPC · Lagos and Oyo tax and trade, read and checked once</text>
      <Wire d="M660 696 V664" dashed />
      <text className="arch-label" x="668" y="685">built once</text>
    </svg>
  );
}

// ---------- Build, store, serve ----------

const BUILD = [
  ["Official government sites", "CAC · NAFDAC · PCN · NDPC", "Lagos and Oyo tax and trade"],
  ["Read into text", "20 documents, scans by OCR,", "checked: nothing lost"],
  ["Summarised and checked", "8 summaries; every number", "matched to its page"],
  ["Reviewed by a person", "then built into the graph,", "the fees and the passages"],
];
const STORES = [
  ["Knowledge graph", "which licence comes first,", "and why"],
  ["Checked fees", "456 amounts, each matched", "to its page"],
  ["Summary passages", "95, from 8 checked", "summaries"],
  ["Official documents", "447 passages, 20 sources,", "for detail, not amounts"],
];

export function ColumnsDiagram({ stage = null }) {
  const on = litBy(stage);
  return (
    <svg viewBox="0 0 1160 640" className="arch-svg" role="img"
         aria-label="Three columns: built once, on the left, from official government sites through checks and review; the checked knowledge in Neo4j in the middle; and, on the right, what happens for every question: people, the Navigator server we built, Claude and Cohere on Amazon Bedrock, and the saved plans.">
      <Arrowheads />
      <text className="arch-eyebrow" x="30" y="36">BUILT ONCE</text>
      <text className="arch-eyebrow" x="420" y="36">CHECKED KNOWLEDGE</text>
      <text className="arch-eyebrow" x="760" y="36">EVERY QUESTION</text>

      {BUILD.map(([name, a, b], i) => {
        const y = 56 + i * 140;
        const x = i === 0 ? 86 : 52;
        return (
          <g key={name}>
            <rect className="arch-box build" x="30" y={y} width="340" height="96" rx="12" />
            {i === 0 && <Globe x={62} y={y + 48} />}
            <text className="arch-name" x={x} y={y + 38}>{name}</text>
            <text className="arch-sub" x={x} y={y + 58}>{a}</text>
            <text className="arch-sub" x={x} y={y + 75}>{b}</text>
            {i < 3 && <Wire d={`M200 ${y + 98} V${y + 138}`} dashed />}
          </g>
        );
      })}
      <Wire d="M372 524 H416" dashed />

      <rect className="arch-group" x="420" y="56" width="300" height="560" rx="12" />
      <text className="arch-label" x="570" y="604" textAnchor="middle">Neo4j database, in the cloud</text>
      {STORES.map(([name, a, b], i) => {
        const y = 92 + i * 130;
        return (
          <g key={name}>
            <Cylinder x={470} y={y} />
            <text className="arch-name" x="510" y={y + 10}>{name}</text>
            <text className="arch-sub" x="510" y={y + 29}>{a}</text>
            <text className="arch-sub" x="510" y={y + 45}>{b}</text>
          </g>
        );
      })}

      <rect className="arch-lane" x="760" y="56" width="370" height="80" rx="12" />
      <Laptop x={784} y={76} />
      <Phone x={850} y={72} />
      <text className="arch-name" x="890" y="90">Website</text>
      <text className="arch-sub" x="890" y="108">laptop or phone, English or Pidgin</text>
      <Wire d="M900 138 V174" on={on("in")} />
      <Wire d="M990 176 V140" on={on("out")} />

      <rect className="arch-built" x="760" y="176" width="370" height="240" rx="14" />
      <text className="arch-eyebrow" x="784" y="202">THE PART WE BUILT</text>
      <text className="arch-title" x="784" y="232">Navigator server</text>
      {RULES.map((rule, i) => (
        <text key={rule} className="arch-text" x="784" y={264 + i * 23}>{"•  "}{rule}</text>
      ))}

      <Wire d={roundedPath([[758, 196], [744, 196], [744, 110], [724, 110]])} on={on("graph")} />
      <Wire d="M758 240 H724" on={on("fees")} />
      <Wire d="M758 370 H724" on={on("passages")} />
      <Wire d={roundedPath([[758, 400], [744, 400], [744, 500], [724, 500]])} on={on("passages")} />

      <rect className="arch-box external" x="800" y="456" width="160" height="72" rx="10" />
      <text className="arch-name" x="816" y="480">Claude Haiku</text>
      <text className="arch-sub" x="816" y="498">on Amazon Bedrock</text>
      <text className="arch-sub" x="816" y="514">backup: Anthropic</text>
      <rect className="arch-box external" x="970" y="456" width="160" height="72" rx="10" />
      <text className="arch-name" x="986" y="480">Cohere Embed</text>
      <text className="arch-sub" x="986" y="498">on Amazon Bedrock</text>
      <text className="arch-sub" x="986" y="514">backup: Voyage AI</text>
      <Wire d="M880 418 V454" start on={on("claude")} />
      <Wire d="M1050 418 V454" on={on("passages")} />

      <Wire d="M776 418 V560" on={on("plans")} />
      <Cylinder x={776} y={570} />
      <text className="arch-name" x="812" y="584">Saved plans</text>
      <text className="arch-sub" x="812" y="602">after a yes, kept on the server</text>
    </svg>
  );
}
