import json
from pathlib import Path
import time

from raglemetry.evaluation.dataset import load_evaluation_dataset
from raglemetry.evaluation.metrics import evaluate_retrieval, aggregate_metrics
from raglemetry.retrieval.hybrid import HybridRetriever
from raglemetry.citation import validate_citations
from raglemetry.config import VECTORSTORE_DIR


def run_benchmark(output_file: Path = None):
    queries = load_evaluation_dataset()
    retriever = HybridRetriever()
    print(f"Evaluation: {len(queries)} queries, {len(retriever.corpus)} documents")

    all_metrics = []
    
    for i, query in enumerate(queries, 1):
        retrieval_result = retriever.retrieve(query.text, k=5)
        
        answer = " ".join(f"[evidence_{i+1}]" for i in range(len(retrieval_result.documents)))
        evidence_map = {f"evidence_{i+1}": doc.id for i, doc in enumerate(retrieval_result.documents)}
        citation_report = validate_citations(answer, evidence_map)
        
        metrics = evaluate_retrieval(query.gold_evidence_ids, retrieval_result, citation_report)
        metrics.query_id = query.id
        all_metrics.append(metrics)
        
        status = "hit" if metrics.hit_at_5 else "miss"
        print(
            f"{i}/{len(queries)} {query.text[:50]}: "
            f"Hit@5={status}, MRR={metrics.mrr:.3f}"
        )

    results = aggregate_metrics(all_metrics)
    
    print("\nSummary")
    print(results.summary())
    
    print("Per query")
    print(f"{'ID':<12} {'Hit@1':<8} {'Hit@5':<8} {'MRR':<8} {'Citation fixture':<18}")
    
    for metric in results.per_query_metrics:
        print(
            f"{metric.query_id:<12} "
            f"{str(metric.hit_at_1):<8} "
            f"{str(metric.hit_at_5):<8} "
            f"{metric.mrr:<8.3f} "
            f"{metric.citation_precision:<18.1%}"
        )
    
    if output_file is None:
        output_file = VECTORSTORE_DIR.parent / "evaluation_results.json"
    
    output_file.parent.mkdir(parents=True, exist_ok=True)
    
    results_dict = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "total_queries": results.total_queries,
        "hit_at_1_rate": results.hit_at_1_rate,
        "hit_at_5_rate": results.hit_at_5_rate,
        "mean_mrr": results.mean_mrr,
        "citation_precision": results.citation_precision,
        "per_query": [
            {
                "query_id": m.query_id,
                "hit_at_1": m.hit_at_1,
                "hit_at_5": m.hit_at_5,
                "mrr": m.mrr,
                "citation_precision": m.citation_precision,
            }
            for m in results.per_query_metrics
        ]
    }
    
    with open(output_file, "w") as f:
        json.dump(results_dict, f, indent=2)
    
    print(f"Results saved: {output_file}")


if __name__ == "__main__":
    run_benchmark()
