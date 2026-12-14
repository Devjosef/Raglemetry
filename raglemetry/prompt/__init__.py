from datetime import datetime, timezone
from typing import List, Dict
from raglemetry.types import EvidenceDoc


SYSTEM_PROMPT = """Answer using only the supplied evidence. You are given the current UTC date for reference, though the evidence corpus may contain historical records. Pay close attention to each evidence item's Timestamp when establishing sequence or causality—do not treat a change dated before an incident as caused by it, and note if a fix predates a later error.

End every sentence—including summary or interpretation sentences—with one or more bracketed evidence IDs such as [evidence_1] or [evidence_1][evidence_2]. Never group multiple IDs inside one pair of brackets, never omit brackets at the end of a sentence, and never attribute a single request's latency to a metric series or vice versa unless stated in the evidence. Example: "Request req_8891x failed with OLLAMA_TIMEOUT_504 after 30012 ms [evidence_2], while queue_depth reached 64 [evidence_1]." If the evidence is insufficient, say so."""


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