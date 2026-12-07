"""Manifest record_type values. The gate enforces the type when present; entry-text regex is only for typeless legacy lines."""
from __future__ import annotations
import re

RECORD_TYPES = frozenset({
    "FROZEN", "CODE_FROZEN",
    "AUDITOR_FREEZE_OK", "AUDITOR_PHASE1_OK", "AUDITOR_SIGNOFF", "AUDITOR_RESULTS_OK",
    "ROUND_DECISION", "RESULTS", "HOLDOUT_SCORE", "HOLDOUT_RESULT", "FINAL",
    "OWNER_RUN_OK", "INFO",
})
RESTRICTED_TYPES = frozenset({
    "ROUND_DECISION", "RESULTS", "HOLDOUT_SCORE", "HOLDOUT_RESULT", "FINAL",
})
AUDITOR_TYPES = frozenset({
    "AUDITOR_FREEZE_OK", "AUDITOR_PHASE1_OK", "AUDITOR_SIGNOFF", "AUDITOR_RESULTS_OK",
})
RESTRICTED_ENTRY = re.compile(r"ROUND DECISION|\bRESULTS\b(?! REVIEW)|HOLDOUT (SCORE|RESULT)|FINAL (WEIGHTS|RESULT|RUN)")
FROZEN_ENTRY = re.compile(r"\bFROZEN\b")
CODE_FROZEN_ENTRY = re.compile(r"CODE FROZEN")
PHASE1_OK_ENTRY = re.compile(r"^AUDITOR PHASE1 OK")
FREEZE_OK_ENTRY = re.compile(r"^AUDITOR FREEZE OK|^AUDITOR SIGNOFF")
RESULTS_OK_ENTRY = re.compile(r"^AUDITOR RESULTS OK")
AUTHOR = "AV Auditor"
AUTHOR_PREFIX = AUTHOR  # kept for old imports; the match below is exact, not a prefix
AUTHOR_RX = re.compile(r"AV Auditor(?: \([^()\n]+\))?")


def author_is_auditor(author) -> bool:
    """B2: exactly 'AV Auditor' or 'AV Auditor (role)'. No prefix match ('AV Auditorium' fails)."""
    return isinstance(author, str) and AUTHOR_RX.fullmatch(author) is not None


def is_restricted(rec: dict) -> bool:
    rt = rec.get("record_type")
    if rt:
        return rt in RESTRICTED_TYPES
    return bool(RESTRICTED_ENTRY.search(str(rec.get("entry", ""))))


def is_effectively_restricted(rec: dict) -> bool:
    """Typed restricted, typeless restricted-entry, or a non-restricted type with restricted entry text (F7)."""
    if is_restricted(rec):
        return True
    return bool(rec.get("record_type") and RESTRICTED_ENTRY.search(str(rec.get("entry", ""))))


def is_type(rec: dict, typ: str) -> bool:
    """True if the record is this type: record_type wins; typeless lines fall back to the entry regex."""
    rt = rec.get("record_type")
    if rt:
        if typ == "AUDITOR_FREEZE_OK":
            return rt == "AUDITOR_FREEZE_OK" or (rt == "AUDITOR_SIGNOFF" and rec.get("scope") == "FREEZE")
        if typ == "AUDITOR_PHASE1_OK":
            return rt == "AUDITOR_PHASE1_OK" or (rt == "AUDITOR_SIGNOFF" and rec.get("scope") == "PHASE1")
        return rt == typ
    e = str(rec.get("entry", ""))
    if typ == "FROZEN":
        return bool(FROZEN_ENTRY.search(e) and "CODE FROZEN" not in e and not e.startswith("AUDITOR"))
    if typ == "CODE_FROZEN":
        return bool(CODE_FROZEN_ENTRY.search(e) and not e.startswith("AUDITOR"))
    if typ == "AUDITOR_PHASE1_OK":
        return bool(PHASE1_OK_ENTRY.search(e)) or (e.startswith("AUDITOR SIGNOFF") and rec.get("scope") == "PHASE1")
    if typ == "AUDITOR_FREEZE_OK":
        return bool(re.match(r"^AUDITOR FREEZE OK", e) or (e.startswith("AUDITOR SIGNOFF") and rec.get("scope") == "FREEZE"))
    if typ == "AUDITOR_RESULTS_OK":
        return bool(RESULTS_OK_ENTRY.search(e))
    if typ == "ROUND_DECISION":
        return "ROUND DECISION" in e
    if typ == "RESULTS":
        return bool(re.search(r"\bRESULTS\b(?! REVIEW)", e)) and "HOLDOUT" not in e
    if typ == "HOLDOUT_SCORE":
        return "HOLDOUT SCORE" in e
    if typ == "HOLDOUT_RESULT":
        return "HOLDOUT RESULT" in e
    if typ == "FINAL":
        return bool(re.search(r"FINAL (WEIGHTS|RESULT|RUN)", e))
    return False
