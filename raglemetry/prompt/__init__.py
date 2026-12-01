from datetime import datetime, timezone
from typing import List, Dict
from raglemetry.types import EvidenceDoc


SYSTEM_PROMPT = """Answer using only the supplied evidence. You are given the current UTC date for reference, though the evidence corpus may contain historical records. Pay close attention to each evidence item's Timestamp when establishing sequence or causality—do not treat a change dated before an incident as caused by it, and note if a fix predates a later error.

Cite every factual claim—including timestamps, date ranges, or clarifications—with its evidence ID in square brackets, one ID per pair of brackets, for example [evidence_1][evidence_3]. Never omit citations, never cite without brackets, and never group IDs inside one pair of brackets. If the evidence is insufficient, say so."""


def build_grounded_prompt(
    query: str,
    evidence_docs: List[EvidenceDoc],
    current_date: str | None = None,
) -> tuple[str, Dict[str, str]]:
    resolved_date = current_date or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    evidence_section = f"CURRENT DATE (UTC): {resolved_date}\n\nEVIDENCE:\n" + "=" * 50 + "\n"
    evidence_map = {}

    for i, doc in enumerate(evidence_docs, start=1):
        evidence_id = f"evidence_{i}"
        evidence_map[evidence_id] = doc.id

        evidence_section += f"\n[{evidence_id}] (Type: {doc.source_type})\n"
        evidence_section += f"Timestamp: {doc.timestamp.isoformat()}\n"

        if doc.metadata:
            metadata_str = " | ".join([f"{k}: {v}" for k, v in doc.metadata.items()])
            evidence_section += f"Metadata: {metadata_str}\n"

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