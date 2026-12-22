"""Numbers: the one number pattern the checks share, and the answer check for amounts (plan guard 2).

The build checks (step 2's summary check, the completeness check, the chunk check, the OCR spacing
rule) all find numbers with NUMBER, so a number means the same thing everywhere.

The answer check: every currency amount in a reply (₦10,000, N1,500, NGN 250,000, 5,000 naira,
₦1 million, ₦10k) must appear, as the same value, in what the agent's tools returned this turn. "10,000"
and "10,000.00" are the same value; "10,000" and "100,000" are not. A sentence whose amount is not
found is replaced with a plain line telling the user to check with the regulator, so a misread or
invented fee never reaches them. The check is a text comparison in code: no model call.

While a reply streams, AmountGate passes text through a sentence at a time and holds a sentence
with an amount until it has been checked (plan decision 5).
"""

import re
from dataclasses import dataclass, field

NUMBER = re.compile(r"\d+(?:[.,]\d+)*")

_SCALE = r"(?:\s?(million|billion|m|bn|k)\b)?"
AMOUNT = re.compile(
    rf"(?:₦|\bNGN\s?|\bN(?=\d))\s?(\d+(?:[.,]\d+)*){_SCALE}"          # ₦10,000  N1,500  NGN 250,000
    rf"|\b(\d+(?:[.,]\d+)*){_SCALE}\s?naira\b",                         # 5,000 naira, 1 million naira
    re.IGNORECASE)
_SOURCE_SCALED = re.compile(r"(\d+(?:[.,]\d+)*)\s?(million|billion)\b", re.IGNORECASE)
_MULTIPLIER = {"k": 10**3, "million": 10**6, "m": 10**6, "billion": 10**9, "bn": 10**9}

# a sentence ends at . ! or ? followed by a space, or at a line break; "p.7" and "10.5" do not end one
SENTENCE_END = re.compile(r"(?<=[.!?])[ \t]+|\n+")
_LIST_MARK = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")

NOT_CONFIRMED = {
    False: "I couldn't confirm this amount against the official source; please check it with the regulator "
           "before you pay.",
    True: "I no fit confirm this amount for the official source; abeg check am with the regulator before you pay.",
}


def value(number: str, scale: str | None = None) -> str:
    """A number's value as plain digits: "10,000.00" -> "10000", "1.5" + "million" -> "1500000"."""
    text = number.replace(",", "")
    if scale:
        whole = float(text) * _MULTIPLIER[scale.lower()]
        return str(int(whole)) if whole == int(whole) else str(whole)
    if "." in text:
        text = text.rstrip("0").rstrip(".") if re.fullmatch(r"\d+\.\d+", text) else text
    return text if "." in text else (text.lstrip("0") or "0")


def amounts_in(text: str) -> list[str]:
    """The currency amounts in a text, as values."""
    found = []
    for match in AMOUNT.finditer(text or ""):
        number, scale = (match.group(1), match.group(2)) if match.group(1) else (match.group(3), match.group(4))
        found.append(value(number, scale))
    return found


def values_in(text: str) -> set[str]:
    """Every number in a text, as values, including "1.5 million" written out."""
    found = {value(n) for n in NUMBER.findall(text or "")}
    found |= {value(n, scale) for n, scale in _SOURCE_SCALED.findall(text or "")}
    return found


@dataclass
class AmountCheck:
    """What the reply may quote: the numbers in this turn's tool results and in the user's own message."""
    known: set[str]
    pidgin: bool = False
    failed: list[str] = field(default_factory=list)   # amounts not found, in the order met

    @classmethod
    def from_sources(cls, sources: list[str], user_message: str = "", pidgin: bool = False) -> "AmountCheck":
        known = set()
        for text in [*sources, user_message]:
            known |= values_in(text)
        return cls(known, pidgin)

    def missing(self, sentence: str) -> list[str]:
        return [amount for amount in amounts_in(sentence) if amount not in self.known]

    def sentence(self, sentence: str) -> str:
        """The sentence itself, or the not-confirmed line in its place (keeping its list mark and spacing)."""
        missing = self.missing(sentence)
        if not missing:
            return sentence
        self.failed.extend(missing)
        body = sentence.rstrip()
        trailing = sentence[len(body):]
        mark = _LIST_MARK.match(body)
        prefix = mark.group(0) if mark else body[:len(body) - len(body.lstrip())]
        return f"{prefix}{NOT_CONFIRMED[self.pidgin]}{trailing}"

    def reply(self, text: str) -> str:
        """The whole reply with every unconfirmed sentence replaced."""
        pieces, start = [], 0
        for end in SENTENCE_END.finditer(text):
            pieces.append(self.sentence(text[start:end.end()]))
            start = end.end()
        pieces.append(self.sentence(text[start:]))
        return "".join(pieces)


class AmountGate:
    """Streams text a sentence at a time; a sentence with an amount is checked before it is let out."""

    def __init__(self, check) -> None:
        self.check = check          # a function returning the current AmountCheck (tool results grow mid-turn)
        self.buffer = ""

    def feed(self, text: str) -> str:
        self.buffer += text
        out, start = [], 0
        for end in SENTENCE_END.finditer(self.buffer):
            out.append(self.check().sentence(self.buffer[start:end.end()]))
            start = end.end()
        self.buffer = self.buffer[start:]
        return "".join(out)

    def flush(self) -> str:
        text, self.buffer = self.buffer, ""
        return self.check().sentence(text) if text else ""
