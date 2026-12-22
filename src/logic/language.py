"""Language helpers: is a message Nigerian Pidgin, and is it a clear yes?

Both use word lists. They are deliberately strict:
- Pidgin is detected from strong markers, and from Pidgin grammar that English does not use:
  "na" as "is/it is" ("na me go own am"), "hin", "don" before a verb ("I don register"), "e fit",
  "no fit", a verb with "am" as its object ("own am", "do am"), "go" before a verb as the future
  ("me go own"), "how your side", and a closing "o". The grammar markers were added on 4 November
  after "na me go own am and na company" and "how your side?" were taken for English, so the hook
  told the model to reply in English. Calibrated before adding: of 270 user messages in the app log
  and test files they changed only those two; on 7,252 lines of English replies they matched nothing
  ("you go or" and "na is", as in "Na is sodium", are left out). "fit", "I go to" and "make you" stay
  out: they are ordinary English.
- A yes must be unambiguous; any no wins, except "no wahala" and "no problem", which mean yes.
"""

import re

_PIDGIN = re.compile(r"\b(abeg|wetin|una|dey|wey|oya|wahala|sabi|comot|abi|sef|pikin|dem|wan|"
                     r"make i|e don|no be|don finish|for inside|how far|na im|na wetin)\b", re.IGNORECASE)
_PIDGIN_GRAMMAR = re.compile(
    r"\bna\b(?!\s+is\b)|\bhin\b|\bdon (?!'|t\b)\w+|\be fit\b|\bno fit\b|\bhow your side\b|\bo[.!?]*\s*$"
    r"|\b(?:do|own|get|take|register|pay|open|carry|see|tell|give|use|find|collect|start|help) am\b"
    r"|\b(?:i|you|we|e|dem|una|me) go (?!to\b|through\b|ahead\b|back\b|online\b|in\b|into\b|over\b|further\b"
    r"|and\b|or\b|there\b|wrong\b|out\b|with\b|for\b|home\b|now\b|first\b|about\b)\w+",
    re.IGNORECASE)

_YES = re.compile(r"\b(yes|yeah|yep|yup|ok|okay|sure|confirm(ed)?|go ahead|do it|please do|proceed|"
                  r"correct|alright|i agree|that'?s fine|oya|na so|e correct|do am|abeg do am|"
                  r"make you do am|no wahala|no problem)\b", re.IGNORECASE)
_NO = re.compile(r"\b(no|nope|not|don'?t|do not|cancel|stop|wait|never|abeg no|no o|hold on)\b", re.IGNORECASE)


def looks_like_pidgin(message: str) -> bool:
    return bool(_PIDGIN.search(message) or _PIDGIN_GRAMMAR.search(message))


def is_clear_yes(message: str) -> bool:
    """A short, unambiguous agreement. "No wahala" / "no problem" count as yes; any other no wins."""
    text = message.strip()
    if not _YES.search(text):
        return False
    without_yes_phrases = re.sub(r"\bno (wahala|problem)\b", "", text, flags=re.IGNORECASE)
    return not _NO.search(without_yes_phrases)
