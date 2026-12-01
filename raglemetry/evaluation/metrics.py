from dataclasses import dataclass
from typing import List
from raglemetry.types import RetrievalResult, CitationReport


@dataclass
class RetrievalMetrics:
    query_id: str
    hit_at_1: bool
    hit_at_5: bool
    mrr: float
    retrieved_ids: List[str]
    gold_ids: List[str]
    citation_precision: float
    citation_valid_count: int
    citation_total_count: int


def compute_hit_at_k(gold_ids: List[str], retrieved_ids: List[str], k: int) -> bool:
    return any(doc_id in gold_ids for doc_id in retrieved_ids[:k])


def compute_mrr(gold_ids: List[str], retrieved_ids: List[str]) -> float:
    for rank, doc_id in enumerate(retrieved_ids, start=1):
        if doc_id in gold_ids:
            return 1.0 / rank
    return 0.0


def evaluate_retrieval(
    gold_ids: List[str],
    retrieval_result: RetrievalResult,
    citation_report: CitationReport
) -> RetrievalMetrics:
    retrieved_ids = retrieval_result.ids
    
    hit_at_1 = compute_hit_at_k(gold_ids, retrieved_ids, k=1)
    hit_at_5 = compute_hit_at_k(gold_ids, retrieved_ids, k=5)
    mrr = compute_mrr(gold_ids, retrieved_ids)
    
    return RetrievalMetrics(
        query_id="",
        hit_at_1=hit_at_1,
        hit_at_5=hit_at_5,
        mrr=mrr,
        retrieved_ids=retrieved_ids,
        gold_ids=gold_ids,
        citation_precision=citation_report.precision,
        citation_valid_count=len(citation_report.valid_citations),
        citation_total_count=len(citation_report.extracted_citations)
    )


@dataclass
class EvaluationResults:
    total_queries: int
    hit_at_1_rate: float
    hit_at_5_rate: float
    mean_mrr: float
    citation_precision: float
    per_query_metrics: List[RetrievalMetrics]
    
    def summary(self) -> str:
        return "\n".join([
            f"Queries: {self.total_queries}",
            f"Hit@1: {self.hit_at_1_rate:.1%}",
            f"Hit@5: {self.hit_at_5_rate:.1%}",
            f"MRR: {self.mean_mrr:.3f}",
            f"Citation fixture precision: {self.citation_precision:.1%}",
        ])


def aggregate_metrics(metrics_list: List[RetrievalMetrics]) -> EvaluationResults:
    if not metrics_list:
        return EvaluationResults(
            total_queries=0,
            hit_at_1_rate=0.0,
            hit_at_5_rate=0.0,
            mean_mrr=0.0,
            citation_precision=0.0,
            per_query_metrics=[]
        )
    
    hit_at_1_count = sum(1 for m in metrics_list if m.hit_at_1)
    hit_at_5_count = sum(1 for m in metrics_list if m.hit_at_5)
    total_mrr = sum(m.mrr for m in metrics_list)
    total_cit_prec = sum(m.citation_precision for m in metrics_list)
    
    n = len(metrics_list)
    
    return EvaluationResults(
        total_queries=n,
        hit_at_1_rate=hit_at_1_count / n,
        hit_at_5_rate=hit_at_5_count / n,
        mean_mrr=total_mrr / n,
        citation_precision=total_cit_prec / n,
        per_query_metrics=metrics_list
    )
