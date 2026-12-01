import pytest
from raglemetry.types import EvidenceDoc
from raglemetry.corpus.loader import load_corpus
from raglemetry.retrieval.hybrid import HybridRetriever
from raglemetry.prompt import build_grounded_prompt
from raglemetry.citation import validate_citations, extract_citations
from raglemetry.evaluation.dataset import load_evaluation_dataset
from raglemetry.evaluation.metrics import compute_hit_at_k, compute_mrr


class TestCorpusLoading:
    def test_load_corpus(self):
        docs = load_corpus()
        assert len(docs) > 0
        assert all(isinstance(doc, EvidenceDoc) for doc in docs)
    
    def test_corpus_has_required_fields(self):
        docs = load_corpus()
        for doc in docs:
            assert doc.id
            assert doc.source_type in ["application_log", "git_commit", "database_telemetry", "runbook"]
            assert doc.timestamp
            assert doc.content


class TestRetrieval:
    def test_hybrid_retriever_initialization(self):
        retriever = HybridRetriever()
        assert retriever.vectorstore is not None
        assert retriever.corpus is not None
    
    def test_hybrid_retriever_search(self):
        retriever = HybridRetriever()
        result = retriever.retrieve("database connection pool", k=5)
        
        assert len(result.documents) > 0
        assert len(result.scores) == len(result.documents)
        assert all(0 <= score <= 1 for score in result.scores)
        assert result.latency_ms > 0


class TestPromptBuilder:
    def test_build_grounded_prompt(self):
        docs = load_corpus()[:3]
        prompt, evidence_map = build_grounded_prompt("Test question", docs)
        
        assert len(prompt) > 0
        assert "Test question" in prompt
        assert len(evidence_map) == 3
        assert "evidence_1" in evidence_map
        assert "evidence_2" in evidence_map
        assert "evidence_3" in evidence_map


class TestCitationExtraction:
    def test_extract_citations(self):
        text = "The answer is [evidence_1] and [evidence_2] but not [evidence_3]."
        citations = extract_citations(text)
        
        assert len(citations) == 3
        assert "evidence_1" in citations
        assert "evidence_2" in citations
        assert "evidence_3" in citations

    def test_extract_grouped_and_bare_citations(self):
        text = "Cause [evidence_1, evidence_5], fix in evidence_3, again [Evidence_2][evidence_4]."

        assert extract_citations(text) == [
            "evidence_1", "evidence_5", "evidence_3", "evidence_2", "evidence_4",
        ]

    def test_extract_ignores_other_tokens(self):
        assert extract_citations("see evidence_ and evidence_12abc and my_evidence_1") == []
    
    def test_validate_citations(self):
        answer = "This is based on [evidence_1] and [evidence_2]."
        evidence_map = {
            "evidence_1": "doc_1",
            "evidence_2": "doc_2",
        }
        
        report = validate_citations(answer, evidence_map)
        assert report.precision == 1.0
        assert len(report.hallucinated_citations) == 0
    
    def test_hallucinated_citations(self):
        answer = "This is based on [evidence_1] and [evidence_5]."
        evidence_map = {
            "evidence_1": "doc_1",
            "evidence_2": "doc_2",
        }
        
        report = validate_citations(answer, evidence_map)
        assert report.precision < 1.0
        assert len(report.hallucinated_citations) > 0


class TestEvaluationDataset:
    def test_load_evaluation_dataset(self):
        queries = load_evaluation_dataset()
        assert len(queries) > 0
        
        for query in queries:
            assert query.id
            assert query.text
            assert isinstance(query.gold_evidence_ids, list)
            assert len(query.gold_evidence_ids) > 0


class TestEvaluationMetrics:
    def test_hit_at_k(self):
        gold_ids = ["doc_1", "doc_2", "doc_3"]
        retrieved_ids = ["doc_1", "doc_4", "doc_5"]
        
        assert compute_hit_at_k(gold_ids, retrieved_ids, k=1) is True
        assert compute_hit_at_k(gold_ids, ["doc_4", "doc_5"], k=2) is False
    
    def test_mrr(self):
        gold_ids = ["doc_1", "doc_2"]
        retrieved_ids = ["doc_4", "doc_1", "doc_5"]
        
        mrr = compute_mrr(gold_ids, retrieved_ids)
        assert mrr == 1.0 / 2
    
    def test_mrr_no_hit(self):
        gold_ids = ["doc_1", "doc_2"]
        retrieved_ids = ["doc_4", "doc_5"]
        
        mrr = compute_mrr(gold_ids, retrieved_ids)
        assert mrr == 0.0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
