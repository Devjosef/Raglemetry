from typing import List, Tuple
from rank_bm25 import BM25Okapi

from raglemetry.types import EvidenceDoc, RetrievalResult
from raglemetry.config import HYBRID_ALPHA, RETRIEVAL_K
from raglemetry.retrieval.vectorstore import VectorStore
from raglemetry.corpus.loader import load_corpus, get_corpus_index


class HybridRetriever:
    def __init__(self):
        self.vectorstore = VectorStore()
        self.corpus = load_corpus()
        self.corpus_index = get_corpus_index()
        self._bm25_index = None
        self._initialize()
    
    def _initialize(self):
        self.vectorstore.add_corpus(self.corpus)
        
        tokenized_corpus = [doc.content.lower().split() for doc in self.corpus]
        self._bm25_index = BM25Okapi(tokenized_corpus)
    
    def retrieve(self, query: str, k: int = RETRIEVAL_K) -> RetrievalResult:
        import time
        start_time = time.time()
        
        semantic_ids, semantic_scores = self.vectorstore.search(query, k=k)
        
        query_tokens = query.lower().split()
        bm25_scores = self._bm25_index.get_scores(query_tokens)
        
        if bm25_scores.size > 0:
            max_bm25 = bm25_scores.max()
            if max_bm25 > 0:
                bm25_scores_norm = bm25_scores / max_bm25
            else:
                bm25_scores_norm = bm25_scores
        else:
            bm25_scores_norm = bm25_scores
        
        fused_scores = {}
        for i, doc_id in enumerate(semantic_ids):
            if 0 <= i < len(semantic_scores):
                semantic_score = semantic_scores[i]
                doc_idx = next((j for j, d in enumerate(self.corpus) if d.id == doc_id), None)
                bm25_score = bm25_scores_norm[doc_idx] if doc_idx is not None else 0.0
                
                fused_score = HYBRID_ALPHA * semantic_score + (1 - HYBRID_ALPHA) * bm25_score
                fused_scores[doc_id] = fused_score
        
        sorted_results = sorted(fused_scores.items(), key=lambda x: x[1], reverse=True)[:k]
        result_ids = [doc_id for doc_id, _ in sorted_results]
        result_scores = [score for _, score in sorted_results]
        
        result_docs = [self.corpus_index[doc_id] for doc_id in result_ids if doc_id in self.corpus_index]
        
        latency_ms = (time.time() - start_time) * 1000
        
        return RetrievalResult(
            documents=result_docs,
            scores=result_scores,
            ids=result_ids,
            latency_ms=latency_ms
        )
