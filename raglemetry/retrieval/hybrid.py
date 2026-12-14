import re
import time
from typing import Dict, Set

from rank_bm25 import BM25Okapi

from raglemetry.config import HYBRID_ALPHA, RETRIEVAL_K
from raglemetry.corpus.loader import get_corpus_index, load_corpus
from raglemetry.retrieval.vectorstore import VectorStore
from raglemetry.types import RetrievalResult

_EXACT_TOKEN_RE = re.compile(
    r"\b(?:[A-Z]{2,}[_-][A-Z0-9_-]+|[A-Z][a-zA-Z0-9_]*[A-Z][a-zA-Z0-9_]*|[a-z0-9]+(?:[._-][a-z0-9]+)+|[0-9a-f]{7,40}|\d{3})\b"
)
_BARE_DIGITS_RE = re.compile(r"^\d{3}$")


def _extract_exact_tokens(query: str) -> Set[str]:
    tokens = {m.group(0) for m in _EXACT_TOKEN_RE.finditer(query)}
    for lit in re.findall(r"[`\"']([^`\"']+)[`\"']", query):
        cleaned = lit.strip()
        if cleaned:
            tokens.add(cleaned)
    return tokens


def _doc_searchable_text(doc) -> str:
    meta = " ".join(f"{k} {v}" for k, v in (doc.metadata or {}).items())
    return f"{doc.id} {doc.source_type} {doc.content} {meta}"


def _token_in_haystack(tok: str, haystack: str) -> bool:
    if not tok or not haystack:
        return False
    if _BARE_DIGITS_RE.match(tok):
        return re.search(rf"(?<!\d){re.escape(tok)}(?!\d)", haystack) is not None
    if re.match(r"^[A-Za-z0-9_.-]+$", tok):
        pattern = rf"(?<![A-Za-z0-9_.-]){re.escape(tok)}(?![A-Za-z0-9_.-])"
        return re.search(pattern, haystack) is not None
    return tok in haystack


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
        start_time = time.time()

        search_k = min(len(self.corpus), max(k * 4, 20)) if self.corpus else 0
        semantic_ids, semantic_scores = (
            self.vectorstore.search(query, k=search_k) if search_k > 0 else ([], [])
        )
        semantic_map: Dict[str, float] = {
            doc_id: semantic_scores[i]
            for i, doc_id in enumerate(semantic_ids)
            if i < len(semantic_scores)
        }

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

        exact_tokens = _extract_exact_tokens(query)
        exact_bonus_weight = 0.2

        combined_scores: Dict[str, float] = {}
        for idx, doc in enumerate(self.corpus):
            sem_score = semantic_map.get(doc.id, 0.0)
            bm25_score = float(bm25_scores_norm[idx]) if idx < len(bm25_scores_norm) else 0.0
            base_score = HYBRID_ALPHA * sem_score + (1.0 - HYBRID_ALPHA) * bm25_score

            exact_score = 0.0
            if exact_tokens:
                haystack = _doc_searchable_text(doc)
                matched = sum(1 for tok in exact_tokens if _token_in_haystack(tok, haystack))
                if matched:
                    exact_score = exact_bonus_weight * (matched / len(exact_tokens))

            combined_scores[doc.id] = base_score + exact_score

        sorted_results = sorted(combined_scores.items(), key=lambda x: x[1], reverse=True)[:k]
        result_ids = [doc_id for doc_id, _ in sorted_results]
        result_scores = [score for _, score in sorted_results]
        result_docs = [self.corpus_index[doc_id] for doc_id in result_ids if doc_id in self.corpus_index]

        latency_ms = (time.time() - start_time) * 1000

        return RetrievalResult(
            documents=result_docs,
            scores=result_scores,
            ids=result_ids,
            latency_ms=latency_ms,
        )