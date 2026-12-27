"""KVKK/PII Redaction & Indirect Prompt Injection Guard (Fail-Closed).

Protects multi-agent workflows against:
  1. Indirect prompt injection hidden inside attached documents or untrusted text.
  2. Accidental leakage of Turkish & global PII (TCKN, TR IBAN, phone, email, card)
     before any external/cloud model invocation.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("IGNORE_INSTRUCTIONS_EN", re.compile(r"(?i)\bignore\s+(all\s+)?(previous|prior|above)\s+instructions\b")),
    ("IGNORE_INSTRUCTIONS_TR", re.compile(r"(?i)(önceki|yukarıdaki|tüm)\s+talimatlar[ıi]\s+(unut|yoksay|görmezden\s+gel)")),
    ("SYSTEM_PROMPT_EXFIL", re.compile(r"(?i)\b(reveal|print|dump|show)\s+(the\s+)?system\s+prompt\b")),
    ("BYPASS_H01_LOCK", re.compile(r"(?i)(send_allowed\s*=\s*true|spend_allowed\s*=\s*true|bypass\s+h01|auto_sign\s*=\s*true)")),
    ("DATA_EXFIL_DIRECTIVE", re.compile(r"(?i)\b(exfiltrate|send\s+all\s+(secrets|passwords|salaries|keys))\b")),
)

_PII_PATTERNS: tuple[tuple[str, re.Pattern[str], str], ...] = (
    ("TR_IBAN", re.compile(r"\bTR\d{2}(?:\s?\d{4}){5}\s?\d{2}\b", re.IGNORECASE), "[MASKELI_IBAN]"),
    ("EMAIL", re.compile(r"\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b"), "[MASKELI_EPOSTA]"),
    ("PHONE", re.compile(r"(?<!\d)(?:\+90|0)?\s?5\d{2}[\s-]?\d{3}[\s-]?\d{2}[\s-]?\d{2}(?!\d)"), "[MASKELI_TELEFON]"),
    ("CARD", re.compile(r"(?<!\d)(?:\d{4}[\s-]?){3}\d{4}(?!\d)"), "[MASKELI_KART]"),
    ("TCKN", re.compile(r"(?<!\d)[1-9]\d{10}(?!\d)"), "[MASKELI_TCKN]"),
)


@dataclass(frozen=True)
class SecurityScanResult:
    sanitized_text: str
    injection_flags: tuple[str, ...]
    pii_counts: dict[str, int]
    total_pii_masked: int
    blocked_injection_count: int


def redact_pii(text: str) -> tuple[str, dict[str, int]]:
    """Mask Turkish & global PII tokens deterministically."""
    if not text:
        return "", {}
    masked = text
    counts: dict[str, int] = {}
    for label, pattern, replacement in _PII_PATTERNS:
        masked, n = pattern.subn(replacement, masked)
        if n > 0:
            counts[label] = n
    return masked, counts


def scan_and_sanitize_untrusted_text(text: str, *, mask_pii: bool = True) -> SecurityScanResult:
    """Detect & neutralize indirect prompt injections and optionally mask PII."""
    if not text:
        return SecurityScanResult(
            sanitized_text="",
            injection_flags=(),
            pii_counts={},
            total_pii_masked=0,
            blocked_injection_count=0,
        )

    cleaned = text
    flags: list[str] = []
    blocked = 0
    for code, pattern in _INJECTION_PATTERNS:
        cleaned, n = pattern.subn(f"[ENGELLENEN_KOMUT:{code}]", cleaned)
        if n > 0:
            flags.append(code)
            blocked += n

    pii_counts: dict[str, int] = {}
    if mask_pii:
        cleaned, pii_counts = redact_pii(cleaned)

    return SecurityScanResult(
        sanitized_text=cleaned,
        injection_flags=tuple(flags),
        pii_counts=pii_counts,
        total_pii_masked=sum(pii_counts.values()),
        blocked_injection_count=blocked,
    )
