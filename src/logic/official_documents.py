"""The official documents themselves, for detail the summaries leave out (plan step 5).

The summaries stay the first layer: short, checked, and the source of the graph. Every fact in them
cites the official page it came from, e.g. "[S7 p.8, 3.2]", and every official-document chunk
(step 9, (:SourceChunk) nodes) carries the same source id, pages and section. So a summary's citation
is a link the agent can follow:

- read_official_source(source, page, section): the passages on that page (or in that section, for
  web pages, which have no pages) of that official document. An exact lookup, no search: the detail
  always belongs to the rule the summary was written from. The main way into the documents.
- search_official_documents(query, source): similarity search over the official documents, for
  questions the summaries say nothing about. The last resort.

Every passage is official text that no person checked: it carries checked = False, and the result
says that amounts (fees, penalties, deadlines) must not be quoted from it (plan guard 1).
"""

import re

from .search import DOCUMENTS, _db, similar

SOURCE_ID = re.compile(r"^S\d{1,2}$")
UNCHECKED = ("Official text, not checked by a person. Use it to explain details. Never state an amount, fee, "
             "penalty or deadline from it: take amounts only from the summaries (vector_search). If an amount "
             "appears only here, say what the document seems to say, give its page, and tell the user to "
             "confirm with the regulator.")


def _passage(node: dict) -> dict:
    found = {field: node.get(field) for field in DOCUMENTS.fields}
    found["text"] = found.pop("body")
    return found


def read_official_source(source: str, page: int | None = None, section: str | None = None, k: int = 4) -> dict:
    """The passages of official document `source` on `page`, or whose section contains `section`."""
    source = (source or "").strip().upper()
    if not SOURCE_ID.match(source):
        return {"error": f"'{source}' is not a source id. Use the id from a summary's citation, e.g. S7 in [S7 p.8, 3.2]."}
    if page is None and not (section and section.strip()):
        return {"error": "Give the page from the citation (e.g. 8 for [S7 p.8]) or, for a web page, part of the "
                         "section title."}
    driver, database = _db()
    records = driver.execute_query(
        """MATCH (c:SourceChunk {source: $source})
           WHERE ($page IS NULL OR $page IN c.pages)
             AND ($section IS NULL OR toLower(c.section) CONTAINS toLower($section))
           RETURN c ORDER BY c.id LIMIT $k""",
        {"source": source, "page": page, "section": section.strip() if section else None, "k": max(1, min(k, 8))},
        database_=database).records
    passages = [_passage(r["c"]) for r in records]
    if not passages:
        return {"source": source, "passages": [],
                "message": f"No passage of {source} on that page or section. Try search_official_documents with "
                           f"source='{source}'."}
    return {"source": source, "passages": passages, "note": UNCHECKED}


def search_official_documents(query: str, k: int = 5, source: str | None = None) -> dict:
    """The k official-document passages most similar to the query, optionally in one source only."""
    source = source.strip().upper() if source else None
    if source and not SOURCE_ID.match(source):
        return {"error": f"'{source}' is not a source id, e.g. S7."}
    found = similar(DOCUMENTS, query, max(1, min(k, 10)), "source", source)
    if isinstance(found, dict):
        return found
    passages = [{**{key: value for key, value in hit.items() if key != "body"}, "text": hit["body"]} for hit in found]
    return {"passages": passages, "note": UNCHECKED}
