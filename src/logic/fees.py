"""The checked fees table (plan section 5, step 5c).

Amounts are the numbers that hurt most when wrong, and search can return the wrong passage: the
Zone A, B and C rows of a fee table read almost the same to an embedding model. So the amounts that
matter are kept as rows, one per amount, copied (never typed) from the sources and checked in code:

- knowledge/fees/fees.csv holds every row with its source, page and quote, and whether it passed.
- build_knowledge/step10_check_fees.py drafts the rows (S12's fee table from its table cells; the
  NDPC and Lagos amounts from FROM_SUMMARIES below), checks them, writes results/reports/fees_check.md
  and, with --load, puts the checked rows in Neo4j as (:Fee) nodes linked (:Requirement)-[:HAS_FEE]->.
- look_up_fees (the agent's tool) returns checked rows only, looked up exactly, not by similarity.

A row is checked when (1) its amount and its quote both appear on the cited page, read by a second
library (pypdf) for PDFs and from step 1's saved text for web pages, and (2) no sense rule flags it,
or a person has accepted it in knowledge/fees/reviewed.csv. The sense rules: a renewal above its
registration; one zone more than ten times another for the same business; an amount that changed
since the last run.
"""

import csv
import re
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from .. import config
from ..connections.database import shared

FEES_DIR = config.KNOWLEDGE / "fees"
FEES_FILE = FEES_DIR / "fees.csv"
REVIEWED_FILE = FEES_DIR / "reviewed.csv"

ZONES = {"A": "Zone A (Ibadan)", "B": "Zone B (Oyo/Ogbomoso)", "C": "Zone C (Ibarapa/Oke-Ogun)"}
NOTE = ("Checked amounts, copied from the official source as printed. Quote them exactly, with the source "
        "and page, and remind the user to confirm with the regulator before paying. A row is the user's fee "
        "only if its business is the user's kind of business: if none is, do not call one the closest fit; "
        "give the rows that could apply and say the regulator decides which class applies.")


@dataclass
class Fee:
    id: str
    regulator: str
    state: str                  # "Oyo", "Lagos", or "" for a national fee
    requirement_id: str         # the graph Requirement the fee belongs to
    paid_for: str
    applies_to: str
    zone: str                   # "Zone B (Oyo/Ogbomoso)", "Urban areas", or "" when the same everywhere
    kind: str                   # registration, renewal, annual, processing
    amount: str                 # exactly as the source prints it, e.g. "100,000.00"
    currency: str
    effective_from: str
    source: str
    page: str                   # "" for web pages
    quote: str                  # source text the row was copied from
    note: str = ""
    checked: bool = False
    flags: str = ""             # why the row is not checked, "; " separated


# The amounts the summaries state outside S12's table, each with the exact source wording it was
# copied from (step 2 already checked these summaries against the same pages).
FROM_SUMMARIES = [
    Fee("ndpc-uhl-registration", "NDPC", "", "ndpc_registration", "NDPC registration",
        "Ultra-High Level (UHL) data controllers: banks, telecoms, insurers, fintechs, payment gateways, "
        "or over 5,000 data subjects in six months", "", "registration", "N250,000", "NGN", "", "S8", "3",
        "Ultra-High Level (UHL) – the amount payable is N250,000"),
    Fee("ndpc-ehl-registration", "NDPC", "", "ndpc_registration", "NDPC registration",
        "Extra-High Level (EHL) data controllers: government MDAs, microfinance banks, higher institutions, "
        "secondary and tertiary hospitals, mortgage banks, or over 1,000 but under 5,000 data subjects in six "
        "months", "", "registration", "N100,000", "NGN", "", "S8", "4",
        "Extra-High Level (EHL) – the amount payable is N100,000"),
    Fee("ndpc-ohl-registration", "NDPC", "", "ndpc_registration", "NDPC registration",
        "Ordinary-High Level (OHL) data controllers: schools, primary health centres, independent medical labs, "
        "hotels with under 50 suites, or over 200 but under 1,000 data subjects in six months", "",
        "registration", "N10,000", "NGN", "", "S8", "4",
        "Ordinary High Level (OHL) – the amount payable is N10,000"),
    Fee("ndpc-uhl-processor", "NDPC", "", "ndpc_registration", "data processing activities fee",
        "Ultra-High Level (UHL) data controllers, for each data processor they engage", "", "annual",
        "N5,000", "NGN", "", "S8", "5", "Thousand-naira (N5, 000) as data processing activities fee",
        "per processor, per twelve months"),
    Fee("lagos-premises-urban-registration", "LIRS", "Lagos", "lirs_business_premises",
        "business premises registration", "any business", "Urban areas", "registration", "N10,000", "NGN", "",
        "S9", "", "N10,000 for registration", "the maximum the Act allows"),
    Fee("lagos-premises-urban-renewal", "LIRS", "Lagos", "lirs_business_premises_renewal",
        "business premises renewal", "any business", "Urban areas", "renewal", "N5,000", "NGN", "",
        "S9", "", "N5,000 per annum for renewal of registration", "the maximum the Act allows; per year"),
    Fee("lagos-premises-rural-registration", "LIRS", "Lagos", "lirs_business_premises",
        "business premises registration", "any business", "Rural areas", "registration", "N2,000", "NGN", "",
        "S9", "", "N2,000 for registration"),
    Fee("lagos-premises-rural-renewal", "LIRS", "Lagos", "lirs_business_premises_renewal",
        "business premises renewal", "any business", "Rural areas", "renewal", "N1,000", "NGN", "",
        "S9", "", "N1,000 per annum for renewal of registration", "per year"),
]


# --- Drafting S12's table --------------------------------------------------------------------

_SERIAL = re.compile(r"^(\d+)?\s*(\((?:[ivx]+|[a-z])\))?$", re.IGNORECASE)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _name(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().rstrip(":-").strip()


def draft_oyo_rows(table) -> list[Fee]:
    """One row per amount of S12's joined fee table: 6 per business (3 zones x registration and renewal).

    Rows without amounts ("HEALTH SECTOR", "HOTELS :") are group names for the (i), (ii)... rows below
    them, which keep the group's serial and name ("Health sector: hospitals & clinics", s8-ii).
    """
    rows, group, group_serial = [], "", ""
    for cells, page in zip(table.rows, table.row_pages):
        serial, name, amounts = cells[0].strip(), _name(cells[1]), [c.strip() for c in cells[2:8]]
        match = _SERIAL.match(serial.replace(" ", ""))
        number, sub = (match.group(1), match.group(2)) if match else (None, None)
        if not any(amounts):
            if name.upper() == "SCHOOLS":      # a heading over rows that carry their own serials
                continue
            group, group_serial = name, number or serial
            continue
        if number and not sub:
            group = group_serial = ""
        serial_id = f"{number or group_serial}-{(sub or '').strip('()')}".strip("-") if sub else (number or serial)
        applies_to = f"{group.capitalize()}: {name.lower()}" if sub and group else name.capitalize()
        for i, amount in enumerate(amounts):
            zone, kind = "ABC"[i // 2], ("registration", "renewal")[i % 2]
            requirement = "oyo_business_premises" if kind == "registration" else "oyo_business_premises_renewal"
            rows.append(Fee(
                f"oyo-premises-s{_slug(serial_id)}-{_slug(name)}-zone-{zone.lower()}-{kind}",
                "Oyo State Ministry of Trade, Industry, Investment and Cooperatives", "Oyo", requirement,
                f"business premises {kind}", applies_to, ZONES[zone], kind, amount, "NGN", "December 2022",
                "S12", str(page), name, "from the fee table of the December 2022 procedure"))
    return rows


# --- Checking --------------------------------------------------------------------------------

def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text or "").lower()


def on_page(fee: Fee, page_text: str) -> list[str]:
    """Rule 1: the amount and the quote must both be on the cited page (spaces ignored)."""
    page = _squash(page_text)
    problems = []
    # spaces inside the amount are allowed ("N5, 000"), but only whole numbers count: "50,000.00" must
    # not be found inside "150,000.00", nor "5,000" inside "5,000.50"
    amount = r"\s*".join(map(re.escape, _squash(fee.amount)))
    if not re.search(rf"(?<![\d,.]){amount}(?!\d|[.,]\d)", page_text or "", re.IGNORECASE):
        problems.append(f"amount {fee.amount} not on {fee.source} p.{fee.page or '-'}")
    if _squash(fee.quote) not in page:
        problems.append(f"quote not on {fee.source} p.{fee.page or '-'}")
    return problems


def _number(amount: str) -> float:
    return float(re.sub(r"[^\d.]", "", amount.replace(" ", "")) or 0)


def sense_flags(fees: list[Fee], previous: dict[str, str]) -> dict[str, list[str]]:
    """Rule 2: rows a person should look at before they are trusted."""
    flags: dict[str, list[str]] = {}
    by_business: dict[tuple, dict] = {}
    for fee in fees:
        if previous.get(fee.id) not in (None, fee.amount):
            flags.setdefault(fee.id, []).append(f"changed from {previous[fee.id]} since the last run")
        by_business.setdefault((fee.requirement_id.replace("_renewal", ""), fee.applies_to), {})[
            (fee.zone, fee.kind)] = fee
    for group in by_business.values():
        for (zone, kind), fee in group.items():
            registration = group.get((zone, "registration"))
            if kind == "renewal" and registration and _number(fee.amount) > _number(registration.amount):
                flags.setdefault(fee.id, []).append(
                    f"renewal {fee.amount} is more than registration {registration.amount}")
        for kind in ("registration", "renewal"):
            same = [f for (zone, k), f in group.items() if k == kind and zone]
            amounts = [_number(f.amount) for f in same if _number(f.amount)]
            if len(amounts) > 1 and max(amounts) > 10 * min(amounts):
                for fee in same:
                    flags.setdefault(fee.id, []).append("one zone is more than ten times another")
    return flags


def check(fees: list[Fee], pages: dict[tuple[str, str], str], previous: dict[str, str],
          accepted: set[str]) -> list[Fee]:
    """Mark each row checked or flagged. `pages` maps (source, page) to that page's text."""
    sense = sense_flags(fees, previous)
    for fee in fees:
        problems = on_page(fee, pages.get((fee.source, fee.page), ""))
        problems += [f for f in sense.get(fee.id, []) if fee.id not in accepted]
        fee.flags, fee.checked = "; ".join(problems), not problems
    return fees


# --- The file --------------------------------------------------------------------------------

def write(fees: list[Fee], path: Path = FEES_FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, [f.name for f in fields(Fee)])
        writer.writeheader()
        writer.writerows(asdict(fee) for fee in fees)


def read(path: Path = FEES_FILE) -> list[Fee]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as handle:
        return [Fee(**{**row, "checked": row["checked"] == "True"}) for row in csv.DictReader(handle)]


def accepted_ids(path: Path = REVIEWED_FILE) -> set[str]:
    """Rows a person looked at and accepted despite a sense flag (id,accepted_by,note)."""
    if not path.exists():
        return set()
    with path.open(encoding="utf-8", newline="") as handle:
        return {row["id"] for row in csv.DictReader(handle) if row.get("id")}


# --- Looking fees up (the agent's tool) ------------------------------------------------------

def _words(text: str) -> list[str]:
    """Search words: lower case, a trailing plural s dropped, so "supermarkets" finds "super markets"."""
    return [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in re.findall(r"[a-z0-9]+", (text or "").lower())]


def _matches(applies_to: str, query: str) -> bool:
    squashed = _squash(applies_to)
    return all(word in squashed for word in _words(query) if len(word) > 2)


def _zone_matches(fee_zone: str, zone: str) -> bool:
    """A zone letter ("b", "Zone B") names that zone only; any other text ("Ogbomoso", "rural") is looked
    for in the zone's name. As plain text, "b" would also be found in "Ibadan"."""
    wanted = _squash(zone)
    letter = re.fullmatch(r"(?:zone)?([abc])", wanted)
    if letter:
        return _squash(fee_zone).startswith(f"zone{letter.group(1)}")
    return wanted in _squash(fee_zone)


def _db():
    return shared()


def look_up_fees(requirement_id: str | None = None, state: str | None = None, business: str | None = None,
                 zone: str | None = None) -> dict:
    """The checked fees for a requirement or state, optionally for one kind of business and one zone."""
    if not (requirement_id or state):
        return {"error": "Give a requirement_id (e.g. oyo_business_premises) or a state."}
    driver, database = _db()
    records = driver.execute_query(
        """MATCH (r:Requirement)-[:HAS_FEE]->(f:Fee)
           WHERE ($requirement IS NULL OR r.id = $requirement OR r.id = $requirement + '_renewal')
             AND ($state IS NULL OR toLower(f.state) = toLower($state) OR f.state = '')
           RETURN f ORDER BY f.id""",
        {"requirement": requirement_id, "state": state}, database_=database).records
    rows = [dict(r["f"]) for r in records]
    if zone:
        rows = [f for f in rows if not f.get("zone") or _zone_matches(f["zone"], zone)]
    if not rows:
        return {"fees": [], "message": "No checked fee is recorded for this. Say the amount is not in the "
                                       "checked records and point the user to the regulator."}
    matched = [f for f in rows if _matches(f.get("applies_to", ""), business)] if business else rows
    if not matched:
        return {"fees": [], "businesses_listed": sorted({f["applies_to"] for f in rows}),
                "message": f"No checked fee row names '{business}'. These are the businesses the fee table "
                           f"lists: if one names the user's business, look it up; if none does, do not pick the "
                           f"closest class: the regulator decides which class applies."}
    keep = ("applies_to", "zone", "kind", "amount", "currency", "note", "regulator", "source", "page",
            "effective_from", "requirement_id")
    fees = [{k: f.get(k) for k in keep} for f in matched[:24]]
    result = {"fees": fees, "note": NOTE}
    if len(matched) > 24:
        result["more"] = f"{len(matched) - 24} more rows: narrow by business or zone."
    return result
