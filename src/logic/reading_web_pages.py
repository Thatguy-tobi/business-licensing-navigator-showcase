"""Read a saved web page (HTML, or a browser's .mhtml single-file save) into blocks.

HTML is the easy case: the page says what its headings, lists and tables are. The reader:
  - keeps the main content (<main> or <article>, else the whole body) and drops navigation,
    headers, footers, forms, scripts and blocks whose class or id marks them as page furniture
    (related posts, comments, sidebars, share buttons, cookie notices). A block holding more than
    half the page's text is never furniture: S18's article sits inside "wgl-content-sidebar".
    Buttons are dropped unless they come as a row of choices (tabs), which carry content: S2's
    "Types of company" and S3's tax categories are rows of tab buttons;
  - turns h1-h6 into headings (h1 is level 1), li and tab buttons into list items, table into a
    table block, and any other text into paragraphs, in the order they appear;
  - drops headings with no text and the doubled heading text responsive sites print twice
    ("Company Registration Company Registration");
  - splits a heading that holds its own answer ("When did IBILE-Hub start operation? It went live
    on October 5, 2020.", as some of S9's questions do) into the question and an answer paragraph.
    A heading over 150 characters with no question mark becomes a paragraph.
The LIRS FAQ (S9) needs nothing special here: each question is an h4 heading followed by its
answer, so each question and answer is one section. The chunker keeps them together.
"""

import email
import email.policy
import re
from pathlib import Path

from bs4 import BeautifulSoup, NavigableString, Tag

from .document_blocks import Block, Document, clean

DROP_TAGS = ["script", "style", "noscript", "nav", "header", "footer", "form", "select",
             "svg", "iframe", "aside"]
FURNITURE = re.compile(r"related|comment|sidebar|widget|share|social|breadcrumb|cookie|newsletter|"
                       r"menu|navbar|pagination|skip-link|tooltip|toast", re.IGNORECASE)
# not "modal" or "dialog": S15 keeps its real guidance ("How To Pay Your Tax") in pop-up windows
HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
MAX_HEADING_CHARS = 150
MIN_ANSWER_CHARS = 10   # text after a heading's "?" longer than this is an answer printed inside it
TEXT_BLOCKS = HEADINGS | {"p", "li", "button", "dt", "dd", "blockquote", "pre", "figcaption", "td", "th",
                          "div", "section", "article", "main", "body"}


def mhtml_to_html(data: bytes) -> bytes:
    """A browser 'Webpage, Single File' save wraps the page in a MIME message."""
    message = email.message_from_bytes(data, policy=email.policy.default)
    for part in message.walk():
        if part.get_content_type() == "text/html":
            # return raw bytes: browsers often omit the charset on this MIME part, and
            # decoding it as the email default (ASCII) garbles dashes and apostrophes;
            # BeautifulSoup reads the page's own <meta charset> instead
            return part.get_payload(decode=True)
    raise RuntimeError("no HTML page found inside the .mhtml file")


def _undouble(text: str) -> str:
    """'Company Registration Company Registration' -> 'Company Registration'."""
    words = text.split()
    half = len(words) // 2
    if len(words) % 2 == 0 and half and words[:half] == words[half:]:
        return " ".join(words[:half])
    return text


def _is_furniture(tag: Tag) -> bool:
    names = " ".join(tag.get("class") or []) + " " + (tag.get("id") or "")
    return bool(FURNITURE.search(names))


def _is_tab(button: Tag) -> bool:
    """A button that is one of a row of choices (tabs: S2's company types, S3's tax categories)
    carries content; a button on its own ("Close", "Search") does not."""
    if button.get("role") == "tab" or (button.parent and button.parent.get("role") == "tablist"):
        return True
    return button.parent is not None and len(button.parent.find_all("button", recursive=False)) >= 2


def _owner(string: NavigableString) -> Tag | None:
    """The nearest enclosing element that makes this text a block of its own. A heading always wins,
    even over a nearer <p> (S9 wraps some questions as <h4><p>...</p></h4>)."""
    nearest = None
    for parent in string.parents:
        if parent.name in HEADINGS:
            return parent
        if nearest is None and (parent.name == "table" or parent.name in TEXT_BLOCKS):
            nearest = parent
    return nearest


def _table_rows(table: Tag) -> list[list[str]]:
    rows = []
    for tr in table.find_all("tr"):
        cells = [clean(cell.get_text(" ")) for cell in tr.find_all(["td", "th"])]
        if any(cells):
            rows.append(cells)
    return rows


def read_web_page(path: Path) -> Document:
    data = path.read_bytes()
    if path.suffix.lower() == ".mhtml":
        data = mhtml_to_html(data)
    soup = BeautifulSoup(data, "html.parser")
    for tag in soup(DROP_TAGS):
        tag.decompose()
    root = soup.find("main") or soup.find("article") or soup.find(attrs={"role": "main"}) or soup.body or soup
    page_chars = len(root.get_text(strip=True))
    for tag in [t for t in root.find_all(True) if _is_furniture(t)]:
        if not tag.decomposed and len(tag.get_text(strip=True)) <= page_chars / 2:
            tag.decompose()
    for button in [b for b in root.find_all("button") if not _is_tab(b)]:
        button.decompose()

    blocks: list[Block] = []
    owner_of_last = None
    for string in root.find_all(string=True):
        # only page text: comments ("Close content-container"), doctypes and CDATA are not
        if type(string) is not NavigableString or string.parent is None or not string.strip():
            continue
        owner = _owner(string)
        table = string.find_parent("table")
        if table is not None:
            if owner_of_last is not table:
                rows = _table_rows(table)
                if len(rows) >= 2 and max(len(row) for row in rows) >= 2:
                    blocks.append(Block("table", rows=rows))
                else:   # a table used for layout: keep its text as paragraphs
                    blocks += [Block("paragraph", " ".join(cell for cell in row if cell)) for row in rows]
                owner_of_last = table
            continue
        text = clean(str(string))
        if owner is owner_of_last and blocks and blocks[-1].kind != "table":
            blocks[-1].text = clean(f"{blocks[-1].text} {text}")
            continue
        name = owner.name if owner is not None else ""
        if name in HEADINGS:
            blocks.append(Block("heading", text, level=int(name[1])))
        elif name in ("li", "button"):
            blocks.append(Block("item", text))
        else:
            blocks.append(Block("paragraph", text))
        owner_of_last = owner

    tidy: list[Block] = []
    for block in blocks:
        if block.kind == "heading":
            block.text = _undouble(block.text)
            question, mark, answer = block.text.partition("?")
            if mark and len(answer.strip()) >= MIN_ANSWER_CHARS and len(question) < MAX_HEADING_CHARS:
                tidy += [Block("heading", question + mark, level=block.level), Block("paragraph", answer.strip())]
                continue
            if len(block.text) > MAX_HEADING_CHARS:
                block.kind, block.level = "paragraph", 0
        tidy.append(block)
    return Document(blocks=[b for b in tidy if b.kind == "table" or b.text])
