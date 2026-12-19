from datetime import datetime, timezone

from raglemetry.prompt.prompt import (
    normalize_citations,
    verify_grounded_response,
)
from raglemetry.types import EvidenceDoc


def _doc(
    doc_id: str,
    content: str,
    source_type: str = "log",
    ts: datetime | None = None,
) -> EvidenceDoc:
    return EvidenceDoc(
        id=doc_id,
        source_type=source_type,
        timestamp=ts or datetime(2026, 12, 19, 8, 0, tzinfo=timezone.utc),
        content=content,
        metadata={},
    )


def test_normalize_citations_expands_grouped_numeric_and_post_period():
    raw = "Pool saturated. [1, evidence_2] Next line [3]."
    normalized = normalize_citations(raw)
    assert normalized == "Pool saturated [evidence_1][evidence_2]. Next line [evidence_3]."


def test_verify_grounded_response_accepts_inline_and_decimals():
    evidence_map = {"evidence_1": "doc_1", "evidence_2": "doc_2"}
    answer = (
        "Connection pool hit 99.5% utilization [evidence_1]. "
        "Latency rose from 1.2ms to 45.0ms [evidence_2]."
    )
    result = verify_grounded_response(answer, evidence_map)
    assert result.ok is True
    assert result.missing_citation_sentences == []
    assert result.unknown_ids == []


def test_verify_grounded_response_flags_batch_end_citations():
    evidence_map = {
        "evidence_1": "doc_1",
        "evidence_2": "doc_2",
        "evidence_3": "doc_3",
    }
    answer = (
        "Pool saturated due to active connections. "
        "A full table scan caused latency. [evidence_1] [evidence_2] [evidence_3]"
    )
    result = verify_grounded_response(answer, evidence_map)
    assert result.ok is False
    assert result.missing_citation_sentences == [
        "Pool saturated due to active connections."
    ]


def test_verify_grounded_response_flags_unknown_ids():
    evidence_map = {"evidence_1": "doc_1"}
    result = verify_grounded_response(
        "Pool saturated [evidence_1][evidence_9].",
        evidence_map,
    )
    assert result.ok is False
    assert result.unknown_ids == ["evidence_9"]


def test_verify_grounded_response_halt_bypasses_citation_checks():
    result = verify_grounded_response(
        "HALT: missing commit SHA for the earlier migration",
        evidence_map={},
    )
    assert result.ok is True
    assert result.missing_citation_sentences == []
    assert result.unknown_ids == []
    assert result.warnings == []


def test_verify_grounded_response_emits_revert_runbook_and_root_cause_warnings():
    docs = [
        _doc("doc_1", "Revert \"Enable new pooler\" (reverts commit abc123)", source_type="git"),
        _doc("doc_2", "Check max_connections and lock waits", source_type="runbook"),
        _doc("doc_3", "Observed full table scan on users table", source_type="telemetry"),
    ]
    evidence_map = {"evidence_1": "doc_1", "evidence_2": "doc_2", "evidence_3": "doc_3"}

    result = verify_grounded_response(
        "Pool saturated due to active connections [evidence_1].",
        evidence_map,
        evidence_docs=docs,
        query="Why did the database connection pool saturate?",
    )

    assert result.ok is True
    assert result.missing_citation_sentences == []
    assert result.unknown_ids == []
    assert any(w.startswith("revert_commit_present:") for w in result.warnings)
    assert any(w.startswith("runbook_present:") for w in result.warnings)
    assert any(w.startswith("missing_root_cause_hint:") for w in result.warnings)