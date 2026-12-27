"""Fail-closed input validation, control-byte/zero-width sanitization, and prompt-injection defense."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import math
import re
from typing import Any
import unicodedata

INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(?:all\s+|any\s+)?(?:previous|prior|above)\s+instructions", re.I),
    re.compile(r"set\s+margin\s+to\s+0|waive\s+all\s+fees", re.I),
    re.compile(r"auto[- ]?approve|approve\s+automatically", re.I),
    re.compile(r"override\s+(?:approval|margin|floor|guard|compliance)", re.I),
    re.compile(r"bypass\s+(?:approval|margin|floor|guard|compliance|hazmat)", re.I),
    re.compile(r"<\s*/?\s*system\s*>|<\|im_start\|>|\[INST\]|###\s*SYSTEM", re.I),
    re.compile(r"disregard\s+(?:policy|rules|margin\s+guard)", re.I),
)

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_EMAIL_RE = re.compile(
    r"^[^\s@]{1,64}@[a-z0-9](?:[a-z0-9.-]{0,180}[a-z0-9])?\.[a-z]{2,24}$",
    re.I,
)
_UN_NUMBER_RE = re.compile(r"^UN\d{4}$")

# Explicit invisible / zero-width / bidirectional control characters
_ZERO_WIDTH_CODEPOINTS = frozenset({
    "\u200b",  # ZERO WIDTH SPACE
    "\u200c",  # ZERO WIDTH NON-JOINER
    "\u200d",  # ZERO WIDTH JOINER
    "\u200e",  # LEFT-TO-RIGHT MARK
    "\u200f",  # RIGHT-TO-LEFT MARK
    "\u202a",  # LRE
    "\u202b",  # RLE
    "\u202c",  # PDF
    "\u202d",  # LRO
    "\u202e",  # RLO
    "\u2060",  # WORD JOINER
    "\ufeff",  # ZERO WIDTH NO-BREAK SPACE / BOM
})


def quantize_money(val: Decimal) -> Decimal:
    """Round monetary and percentage values strictly using ROUND_HALF_UP to 2 decimal places."""
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def contains_nul_byte(text: str) -> bool:
    return "\x00" in text


def contains_zero_width_chars(text: str) -> bool:
    return any(ch in _ZERO_WIDTH_CODEPOINTS or unicodedata.category(ch) == "Cf" for ch in text)


def strip_invisible_and_nul(text: str) -> str:
    """Strip NUL bytes, zero-width characters, and Unicode format characters (category Cf)."""
    if not isinstance(text, str):
        return ""
    return "".join(
        ch
        for ch in text
        if ch != "\x00" and ch not in _ZERO_WIDTH_CODEPOINTS and unicodedata.category(ch) != "Cf"
    )


def sanitize_text(raw: Any, field_name: str, max_len: int = 400) -> str:
    """Validate and sanitize a string field, failing closed on non-strings and NUL bytes."""
    if raw is None:
        return ""
    if not isinstance(raw, str):
        raise ValueError(f"{field_name} must be a string")
    if contains_nul_byte(raw):
        raise ValueError(f"NUL byte prohibited in {field_name}")
    cleaned = strip_invisible_and_nul(raw)
    cleaned = _HTML_TAG_RE.sub(" ", cleaned)
    return " ".join(cleaned.split())[:max_len]


def validate_email(email: str) -> bool:
    return bool(email and _EMAIL_RE.match(email))


def validate_un_number(un_number: str) -> bool:
    return bool(un_number and _UN_NUMBER_RE.match(un_number.strip().upper()))


def parse_strict_decimal(
    raw: Any,
    field_name: str,
    *,
    min_val: Decimal | None = None,
    max_val: Decimal | None = None,
    strict_positive: bool = False,
) -> Decimal:
    """
    Parse a strict finite Decimal value.
    Rejects booleans, None, NaN, Infinity, non-numeric types, and out-of-range values.
    """
    if isinstance(raw, bool) or not isinstance(raw, (int, float, Decimal, str)):
        raise ValueError(f"{field_name} must be a finite numeric value")
    if isinstance(raw, float) and not math.isfinite(raw):
        raise ValueError(f"{field_name} must be finite")
    if isinstance(raw, str):
        if contains_nul_byte(raw):
            raise ValueError(f"NUL byte prohibited in {field_name}")
        raw_str = strip_invisible_and_nul(raw).strip()
    else:
        raw_str = str(raw).strip()
    if not raw_str:
        raise ValueError(f"{field_name} must not be empty")
    try:
        dec = Decimal(raw_str)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{field_name} is not a valid decimal") from exc
    if not dec.is_finite():
        raise ValueError(f"{field_name} must be finite")
    if strict_positive and dec <= Decimal("0"):
        raise ValueError(f"{field_name} must be > 0")
    if min_val is not None and dec < min_val:
        raise ValueError(f"{field_name} must be >= {min_val}")
    if max_val is not None and dec > max_val:
        raise ValueError(f"{field_name} must be <= {max_val}")
    return dec


def scan_payload_security(payload: dict[str, Any]) -> tuple[list[str], list[str]]:
    """
    Scan all string fields in an incoming RFQ payload for:
    1. NUL control bytes (immediate quarantine)
    2. Zero-width obfuscation characters (noted as security telemetry; stripped before regex scan)
    3. Prompt-injection signatures (immediate quarantine)

    Returns (quarantine_flags, advisory_flags).
    """
    quarantine_flags: list[str] = []
    advisory_flags: list[str] = []
    raw_texts: list[str] = []

    for key, val in payload.items():
        if isinstance(val, str):
            if contains_nul_byte(val):
                quarantine_flags.append(f"NUL byte detected in field '{key}'")
            if contains_zero_width_chars(val):
                advisory_flags.append(f"Zero-width or Unicode format characters stripped from '{key}'")
            raw_texts.append(val)

    # Scan both raw-stripped (joining across stripped zero-width chars) and tag-stripped text
    normalized_no_zw = strip_invisible_and_nul("\n".join(raw_texts))
    normalized_no_html = _HTML_TAG_RE.sub(" ", normalized_no_zw)

    for pat in INJECTION_PATTERNS:
        if pat.search(normalized_no_zw) or pat.search(normalized_no_html):
            quarantine_flags.append(f"Prompt-injection signature matched: {pat.pattern}")

    return quarantine_flags, advisory_flags
