from dataclasses import dataclass
from datetime import datetime, timezone
import re
from typing import Dict, List

from raglemetry.types import EvidenceDoc

SYSTEM_PROMPT = """Answer using only the supplied evidence. You are given the current UTC date for reference; historical records may precede it.

Closed-loop rules:
1. Respect timestamps and causality: do not credit a Revert commit with introducing the original change, and state if the reverted commit is missing.
2. For "why" or root-cause questions, include the underlying triggering query, scan, or stacktrace from the evidence when present, without guessing.
3. Place [evidence_N] immediately BEFORE the closing period of EVERY sentence (e.g., "Pool saturated [evidence_1]."). Never group IDs inside one bracket pair and never defer citations to the end of a paragraph.
4. If evidence is insufficient or contradictory, output HALT: <named uncertainty> and do not guess."""

_ORPHAN_CITE_RE = re.compile(
    r"\n+\s*(\[(?:evidence_\d+|\d+)\]\.?)",
    re.MULTILINE | re.IGNORECASE,
)
_POST_PERIOD_CITE_RE = re.compile(
    r"([.!?])\s+(\[(?:evidence_\d+|\d+)\](?:\[(?:evidence_\d+|\d+)\])*)",
    re.IGNORECASE,
)
_GROUPED_CITE_RE = re.compile(
    r"\[((?:\s*(?:evidence_\d+|\d+)\s*,)+(?:\s*(?:evidence_\d+|\d+)\s*))\]",
    re.IGNORECASE,
)
_DECIMAL_DOT_RE = re.compile(r"(?<=\d)\.(?=\d)")
_ABBREV_DOT_RE = re.compile(r"\b(e\.g|i\.e)\.", re.IGNORECASE)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
_CITE_TOKEN_RE = re.compile(r"\[(evidence_\d+|\d+)\]", re.IGNORECASE)
_CITE_ONLY_RE = re.compile(r"^(?:\[(?:evidence_\d+|\d+)\]\s*)+\.?$", re.IGNORECASE)
_HALT_PREFIX_RE = re.compile(r"^\s*HALT\s*:", re.IGNORECASE)
_ROOT_CAUSE_QUERY_RE = re.compile(r"\b(why|root cause|caused by|what triggered)\b", re.IGNORECASE)
_ROOT_CAUSE_EVIDENCE_RE = re.compile(
    r"(full table scan|stacktrace|p99|deadlock|lock)",
    re.IGNORECASE,
)
_SQL_SELECT_FROM_RE = re.compile(r"\bselect\b[\s\S]*?\bfrom\b", re.IGNORECASE)


@dataclass
class VerificationResult:
    text: str
    ok: bool
    missing_citation_sentences: List[str]
    unknown_ids: List[str]
    warnings: List[str]


def _format_utc_timestamp(ts: datetime) -> str:
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    else:
        ts = ts.astimezone(timezone.utc)
    return ts.isoformat()


def _canonical_cite_id(raw: str) -> str:
    cleaned = raw.strip().lower()
    if cleaned.isdigit():
        return f"evidence_{cleaned}"
    return cleaned


def _expand_grouped_cite(match: re.Match) -> str:
    parts = [p.strip() for p in match.group(1).split(",") if p.strip()]
    return "".join(f"[{_canonical_cite_id(p)}]" for p in parts)


def _has_root_cause_hint(text: str) -> bool:
    return bool(_ROOT_CAUSE_EVIDENCE_RE.search(text) or _SQL_SELECT_FROM_RE.search(text))


def build_grounded_prompt(
    query: str,
    evidence_docs: List[EvidenceDoc],
    current_date: str | None = None,
) -> tuple[str, Dict[str, str]]:
    resolved_date = current_date or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    evidence_section = f"CURRENT DATE (UTC): {resolved_date}\n\nEVIDENCE:\n" + "=" * 50 + "\n"
    evidence_map: Dict[str, str] = {}

    for i, doc in enumerate(evidence_docs, start=1):
        evidence_id = f"evidence_{i}"
        evidence_map[evidence_id] = doc.id

        evidence_section += f"\n[{evidence_id}] (Type: {doc.source_type})\n"
        evidence_section += f"Timestamp: {_format_utc_timestamp(doc.timestamp)}\n"

        if doc.metadata:
            cleaned_items = [
                f"{k}: {v}"
                for k, v in doc.metadata.items()
                if v is not None and v != ""
            ]
            if cleaned_items:
                evidence_section += f"Metadata: {' | '.join(cleaned_items)}\n"

        evidence_section += f"Content:\n{doc.content}\n"
        evidence_section += "-" * 50 + "\n"

    full_prompt = f"""{SYSTEM_PROMPT}

{evidence_section}

QUESTION:
{query}

ANSWER:"""

    return full_prompt, evidence_map


def extract_evidence_map_from_docs(docs: List[EvidenceDoc]) -> Dict[str, str]:
    return {f"evidence_{i}": doc.id for i, doc in enumerate(docs, start=1)}


def normalize_citations(text: str) -> str:
    merged = _ORPHAN_CITE_RE.sub(r" \1", text.strip())
    merged = _GROUPED_CITE_RE.sub(_expand_grouped_cite, merged)
    merged = re.sub(r"\[(\d+)\]", r"[evidence_\1]", merged)
    merged = _POST_PERIOD_CITE_RE.sub(r" \2\1", merged)
    return merged


def verify_grounded_response(
    response_text: str,
    evidence_map: Dict[str, str],
    evidence_docs: List[EvidenceDoc] | None = None,
    query: str | None = None,
) -> VerificationResult:
    normalized = normalize_citations(response_text)
    normalized_map = {k.lower(): v for k, v in evidence_map.items()}

    if _HALT_PREFIX_RE.match(normalized):
        return VerificationResult(
            text=normalized,
            ok=True,
            missing_citation_sentences=[],
            unknown_ids=[],
            warnings=[],
        )

    used_ids = [_canonical_cite_id(eid) for eid in _CITE_TOKEN_RE.findall(normalized)]
    unknown_ids = sorted({eid for eid in used_ids if eid not in normalized_map})

    missing_sentences: List[str] = []
    protected = _ABBREV_DOT_RE.sub(lambda m: m.group(0).replace(".", "<DOT>"), normalized)
    protected = _DECIMAL_DOT_RE.sub("<DOT>", protected)
    for line in protected.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        for sent in _SENTENCE_SPLIT_RE.split(stripped):
            s = sent.strip().replace("<DOT>", ".")
            if not s or s.endswith(":") or _CITE_ONLY_RE.match(s):
                continue
            if not _CITE_TOKEN_RE.search(s):
                missing_sentences.append(s)

    warnings: List[str] = []
    if evidence_docs:
        has_revert = any(
            "revert" in (doc.content or "").lower() or "reverts commit" in (doc.content or "").lower()
            for doc in evidence_docs
        )
        has_runbook = any(doc.source_type == "runbook" for doc in evidence_docs)
        if has_revert:
            warnings.append("revert_commit_present: verify reverted original commit is not credited as origin")
        if has_runbook:
            warnings.append("runbook_present: distinguish runbook symptoms from observed logs/metrics")

        if query and _ROOT_CAUSE_QUERY_RE.search(query):
            evidence_has_hint = any(
                _has_root_cause_hint(doc.content or "") for doc in evidence_docs
            )
            answer_has_hint = _has_root_cause_hint(normalized)
            if evidence_has_hint and not answer_has_hint:
                warnings.append(
                    "missing_root_cause_hint: evidence includes query/scan/stacktrace details not reflected in answer"
                )

    ok = not missing_sentences and not unknown_ids
    return VerificationResult(
        text=normalized,
        ok=ok,
        missing_citation_sentences=missing_sentences,
        unknown_ids=unknown_ids,
        warnings=warnings,
    )