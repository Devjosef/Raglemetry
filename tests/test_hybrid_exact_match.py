from datetime import datetime, timezone

import numpy as np
import pytest

from raglemetry.retrieval import hybrid as hybrid_mod
from raglemetry.types import EvidenceDoc


class _FakeEmbeddingManager:
    def embed(self, text: str):
        return np.array([1.0, 0.0], dtype=np.float32)

    def embed_many(self, texts):
        return [np.array([1.0, 0.0], dtype=np.float32) for _ in texts]


class _FakeVectorStore:
    def __init__(self):
        self.embeddings = {}
        self.documents = {}

    def add_corpus(self, docs):
        self.embeddings = {doc.id: np.array([1.0, 0.0], dtype=np.float32) for doc in docs}
        self.documents = {doc.id: doc for doc in docs}

    def search(self, query: str, k: int = 5):
        doc_ids = list(self.embeddings.keys())[:k]
        return doc_ids, [0.5 for _ in doc_ids]


def _make_docs():
    ts = datetime(2024, 11, 18, 10, 30, tzinfo=timezone.utc)
    return [
        EvidenceDoc(
            id="commit_001",
            source_type="git_commit",
            timestamp=ts,
            content="Commit: 7a3b2f9e8c1d6a4b\nReverts aggressive eviction.",
            metadata={"repo": "cache-svc"},
        ),
        EvidenceDoc(
            id="commit_002",
            source_type="git_commit",
            timestamp=ts,
            content="Commit: 5e2c8a1f4b9d3e6a\nAggressive cache eviction policy.",
            metadata={"repo": "cache-svc"},
        ),
        EvidenceDoc(
            id="runbook_002",
            source_type="runbook",
            timestamp=ts,
            content="Runbook: Cache Tuning\ngrep EVICTION_THRESHOLD /etc/cache.conf",
            metadata={"file": "cache.md"},
        ),
    ]


def test_exact_token_matching_ranks_matching_docs_first(monkeypatch):
    docs = _make_docs()
    doc_index = {d.id: d for d in docs}

    monkeypatch.setattr(hybrid_mod, "VectorStore", _FakeVectorStore)
    monkeypatch.setattr(hybrid_mod, "load_corpus", lambda: docs)
    monkeypatch.setattr(hybrid_mod, "get_corpus_index", lambda: doc_index)

    retriever = hybrid_mod.HybridRetriever()

    sha_result = retriever.retrieve("5e2c8a1f4b9d3e6a", k=3)
    assert sha_result.ids[0] == "commit_002"

    env_result = retriever.retrieve("EVICTION_THRESHOLD", k=3)
    assert env_result.ids[0] == "runbook_002"