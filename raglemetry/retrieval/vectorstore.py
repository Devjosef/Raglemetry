import pickle
from typing import List, Tuple

from raglemetry.types import EvidenceDoc
from raglemetry.config import VECTORSTORE_DIR
from raglemetry.retrieval.embeddings import EmbeddingManager


class VectorStore:
    def __init__(self):
        self.vectorstore_dir = VECTORSTORE_DIR
        self.vectorstore_dir.mkdir(parents=True, exist_ok=True)
        
        self.embedding_manager = EmbeddingManager()
        self.embeddings = {}
        self.documents = {}
        self._load_from_disk()
    
    def _load_from_disk(self):
        embeddings_file = self.vectorstore_dir / "embeddings.pkl"
        docs_file = self.vectorstore_dir / "documents.pkl"
        
        if embeddings_file.exists() and docs_file.exists():
            try:
                with open(embeddings_file, "rb") as f:
                    self.embeddings = pickle.load(f)
                with open(docs_file, "rb") as f:
                    self.documents = pickle.load(f)
            except Exception:
                pass
    
    def _save_to_disk(self):
        embeddings_file = self.vectorstore_dir / "embeddings.pkl"
        docs_file = self.vectorstore_dir / "documents.pkl"
        
        with open(embeddings_file, "wb") as f:
            pickle.dump(self.embeddings, f)
        with open(docs_file, "wb") as f:
            pickle.dump(self.documents, f)
    
    def add_corpus(self, docs: List[EvidenceDoc]):
        if not docs:
            return
        
        self.embeddings.clear()
        self.documents.clear()
        
        texts = [doc.content for doc in docs]
        embeddings = self.embedding_manager.embed_many(texts)
        
        for doc, embedding in zip(docs, embeddings):
            self.embeddings[doc.id] = embedding
            self.documents[doc.id] = doc
        
        self._save_to_disk()
    
    def search(self, query: str, k: int = 5) -> Tuple[List[str], List[float]]:
        if not self.embeddings:
            return [], []
        
        query_embedding = self.embedding_manager.embed(query)
        
        import numpy as np
        scores = {}
        for doc_id, embedding in self.embeddings.items():
            sim = np.dot(query_embedding, embedding) / (
                np.linalg.norm(query_embedding) * np.linalg.norm(embedding) + 1e-8
            )
            scores[doc_id] = max(0, sim)
        
        sorted_results = sorted(scores.items(), key=lambda x: x[1], reverse=True)[:k]
        ids = [doc_id for doc_id, _ in sorted_results]
        result_scores = [score for _, score in sorted_results]
        
        return ids, result_scores

