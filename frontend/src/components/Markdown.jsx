// The agent replies in light Markdown: paragraphs, numbered and bulleted lists (sometimes nested),
// **bold**, headings and links. This turns it into React elements (never raw HTML, so nothing in a
// reply can run as code), and shows citations such as "(NAFDAC summary, S4 p.2)" as citation chips.
import { Cite } from "./ui.jsx";

const LINK = /(https?:\/\/[^\s)\]]+[^\s.,;:)\]]|\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.gov\.ng(?:\/[^\s)]*)?|\bwww\.[a-z0-9.-]+\.[a-z]{2,}(?:\/[^\s)]*)?)/gi;
// a parenthesis is a citation when it names a source code (S4), a summary, guidelines or a page
const CITATION = /\(([^()]*(?:\bS\d{1,2}\b|summary|Guidelines?|Guidance Notice|FAQ|p\.\d)[^()]*)\)/g;

function linkify(text, key) {
  const parts = [];
  let last = 0;
  for (const match of text.matchAll(LINK)) {
    if (match.index > last) parts.push(text.slice(last, match.index));
    const href = /^https?:/i.test(match[0]) ? match[0] : `https://${match[0]}`;
    parts.push(<a key={`${key}-l${match.index}`} href={href} target="_blank" rel="noreferrer" className="link">{match[0]}</a>);
    last = match.index + match[0].length;
  }
  if (last < text.length) parts.push(text.slice(last));
  return parts;
}

function bold(text, key) {
  return text.split(/(\*\*[^*]+\*\*)/g).flatMap((part, i) =>
    part.startsWith("**") && part.endsWith("**") && part.length > 4
      ? [<b key={`${key}-b${i}`}>{linkify(part.slice(2, -2), `${key}-b${i}`)}</b>]
      : linkify(part, `${key}-t${i}`));
}

export function Inline({ text, cites = true }) {
  if (!cites) return <>{bold(text, "i")}</>;
  const parts = [];
  let last = 0;
  for (const match of text.matchAll(CITATION)) {
    if (match.index > last) parts.push(...bold(text.slice(last, match.index), `c${last}`));
    parts.push(<Cite key={`cite${match.index}`}>{match[1].trim()}</Cite>);
    last = match.index + match[0].length;
  }
  if (last < text.length) parts.push(...bold(text.slice(last), `c${last}`));
  return <>{parts}</>;
}

const ORDERED = /^(\s*)(\d+)[.)]\s+(.*)$/;
const BULLET = /^(\s*)[-*•]\s+(.*)$/;

// Group lines into blocks: headings, paragraphs and lists; indented list lines nest under the item above.
function parse(text) {
  const blocks = [];
  let paragraph = [];
  const flush = () => { if (paragraph.length) blocks.push({ type: "p", lines: paragraph }); paragraph = []; };
  for (const raw of text.replace(/\r\n/g, "\n").split("\n")) {
    const line = raw.replace(/\s+$/, "");
    if (!line.trim()) { flush(); continue; }
    const ordered = line.match(ORDERED);
    const bullet = line.match(BULLET);
    const heading = line.match(/^#{1,4}\s+(.*)$/);
    if (heading) { flush(); blocks.push({ type: "h", text: heading[1] }); continue; }
    if (ordered || bullet) {
      flush();
      const indent = (ordered || bullet)[1].length;
      const item = { text: ordered ? ordered[3] : bullet[2], number: ordered ? Number(ordered[2]) : null, children: [] };
      const kind = ordered ? "ol" : "ul";
      const previous = blocks[blocks.length - 1];
      if (indent > 0 && previous && (previous.type === "ol" || previous.type === "ul") && previous.items.length) {
        previous.items[previous.items.length - 1].children.push({ ...item, kind });
      } else if (previous && previous.type === kind) {
        previous.items.push(item);
      } else {
        blocks.push({ type: kind, items: [item] });
      }
      continue;
    }
    const previous = blocks[blocks.length - 1];
    if (!paragraph.length && previous && (previous.type === "ol" || previous.type === "ul") && /^\s{2,}/.test(raw)) {
      const items = previous.items;   // a wrapped continuation of the last list item
      items[items.length - 1].text += ` ${line.trim()}`;
      continue;
    }
    paragraph.push(line.trim());
  }
  flush();
  return blocks;
}

function List({ block }) {
  const Tag = block.type;
  const start = block.type === "ol" ? block.items[0]?.number || 1 : undefined;
  return (
    <Tag className={`md-${block.type}`} start={start}>
      {block.items.map((item, i) => (
        <li key={i}>
          <Inline text={item.text} />
          {item.children.length > 0 && (
            <ul className="md-ul nested">
              {item.children.map((child, j) => <li key={j}><Inline text={child.text} /></li>)}
            </ul>
          )}
        </li>
      ))}
    </Tag>
  );
}

export default function Markdown({ text }) {
  return (
    <div className="md">
      {parse(text || "").map((block, i) => {
        if (block.type === "h") return <h4 key={i}><Inline text={block.text} cites={false} /></h4>;
        if (block.type === "p") return <p key={i}>{block.lines.map((line, j) => <span key={j}>{j > 0 && <br />}<Inline text={line} /></span>)}</p>;
        return <List key={i} block={block} />;
      })}
    </div>
  );
}
