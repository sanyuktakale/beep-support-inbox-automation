"""Conservative bilingual (English and Hinglish) text normalization for classification."""

from __future__ import annotations

import re

# Word-boundary-aware spelling/typo aliases for known domain vocabulary.
_TYPO_ALIASES: dict[str, str] = {
    "paymet": "payment",
    "paymnt": "payment",
    "payemnt": "payment",
    "pyment": "payment",
    "pymnt": "payment",
    "refnd": "refund",
    "rfnd": "refund",
    "refud": "refund",
    "glti": "galti",
    "proces": "process",
    "proccess": "process",
    "certficate": "certificate",
    "certifcate": "certificate",
    "certi": "certificate",
    "cert": "certificate",
    "wrking": "working",
    "workng": "working",
    "studnt": "student",
    "studet": "student",
    "discunt": "discount",
    "discont": "discount",
    "discout": "discount",
    "logn": "login",
    "loging": "login",
    "pasword": "password",
    "passwrd": "password",
    "passwd": "password",
    "internshp": "internship",
    "intership": "internship",
    "unsubcribe": "unsubscribe",
    "unsubscibe": "unsubscribe",
    "unsub": "unsubscribe",
    "numbr": "number",
    "nmbr": "number",
    "vedios": "videos",
    "vedio": "video",
    "vdo": "video",
    "phle": "pehle",
    "kisto": "installment",
    "kisht": "installment",
    "kist": "installment",
    "guarante": "guarantee",
    "guarentee": "guarantee",
    "placment": "placement",
    "placemnt": "placement",
    "packge": "package",
    "cours": "course",
    "modle": "module",
    "msg": "message",
    "msgs": "messages",
    "pls": "please",
    "plz": "please",
    "acount": "account",
    "accnt": "account",
}

# Controlled Romanized Hindi / Hinglish shorthand variants (preserves negation).
_HINGLISH_VARIANTS: dict[str, str] = {
    "nhi": "nahi",
    "nai": "nahi",
    "ni": "nahi",
    "nahin": "nahi",
    "rha": "raha",
    "rhe": "rahe",
    "rhi": "rahi",
    "gya": "gaya",
    "gye": "gaye",
    "gyi": "gayi",
    "kyaa": "kya",
    "kyu": "kyun",
    "kyon": "kyun",
    "chahie": "chahiye",
    "chaiye": "chahiye",
    "chahiyei": "chahiye",
    "milga": "milega",
    "milegi": "milegi",
    "kr": "kar",
    "kro": "karo",
    "karna": "karna",
    "vapas": "wapas",
    "waapis": "wapas",
    "eksath": "ek saath",
    "katgaya": "kat gaya",
    "hogaya": "ho gaya",
}

_ALL_WORD_REPLACEMENTS: dict[str, str] = {**_TYPO_ALIASES, **_HINGLISH_VARIANTS}

_TOKEN_REPLACE_RE = re.compile(
    r"\b(" + "|".join(sorted(_ALL_WORD_REPLACEMENTS, key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)

# Contextual Hinglish shorthand where single tokens like 'h' or 'bad' are ambiguous in English.
_CONTEXTUAL_REPLACEMENTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bkya\s+h\b", re.IGNORECASE), "kya hai"),
    (re.compile(r"\b(scene|milta|aata|nahi)\s+h\b", re.IGNORECASE), r"\1 hai"),
    (re.compile(r"\bhai\s+na\b", re.IGNORECASE), "hai na"),
    (re.compile(r"\bke\s+bad\b", re.IGNORECASE), "ke baad"),
    (re.compile(r"\bcourse\s+bad\b", re.IGNORECASE), "course baad"),
    (re.compile(r"\bek\s+sath\b", re.IGNORECASE), "ek saath"),
    (re.compile(r"\bmt\s+bhejo\b", re.IGNORECASE), "mat bhejo"),
    (re.compile(r"\b(?:2|do)\s+bar\s+(buy|purchase|paid)\b", re.IGNORECASE), r"2 baar \1"),
    (re.compile(r"\batak\s+gaya\b", re.IGNORECASE), "stuck"),
    (re.compile(r"\bdon['’]t\b", re.IGNORECASE), "dont"),
    (re.compile(r"\bwon['’]t\b", re.IGNORECASE), "wont"),
    (re.compile(r"\bcan['’]t\b", re.IGNORECASE), "cant"),
    (re.compile(r"\bdidn['’]t\b", re.IGNORECASE), "didnt"),
)

# Collapse 3+ repeated alphabetical characters (e.g., "helloooo" -> "hello", "stooop" -> "stop"
# when 3+ repeats occur; keep legitimate doubles like "cannot", "free", "book", "baad").
_REPEATED_CHAR_RE = re.compile(r"([a-z])\1{2,}")


def collapse_repeated_chars(text: str) -> str:
    """Collapse runs of 3+ identical letters to a single letter while keeping normal doubles."""
    return _REPEATED_CHAR_RE.sub(r"\1", text)


def normalize_text(text: str) -> str:
    """Conservatively normalize English/Hinglish text without modifying the source string.

    Steps:
    1. Standardize curly quotes/apostrophes and lowercase.
    2. Collapse whitespace and runs of 3+ repeated characters.
    3. Expand contextual Hinglish shorthand ('kya h' -> 'kya hai', 'ke bad' -> 'ke baad').
    4. Apply word-boundary-aware typo and Hinglish vocabulary aliases.
    """
    normalized = (
        text.replace("’", "'")
        .replace("‘", "'")
        .replace("“", '"')
        .replace("”", '"')
        .lower()
    )
    normalized = re.sub(r"\s+", " ", normalized).strip()
    if not normalized:
        return ""

    normalized = collapse_repeated_chars(normalized)
    for pattern, replacement in _CONTEXTUAL_REPLACEMENTS:
        normalized = pattern.sub(replacement, normalized)

    normalized = _TOKEN_REPLACE_RE.sub(
        lambda match: _ALL_WORD_REPLACEMENTS[match.group(1).lower()],
        normalized,
    )
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return normalized
