from typing import List
import numpy as np
from sentence_transformers import SentenceTransformer

from raglemetry.config import EMBEDDING_MODEL, EMBEDDING_DEVICE


class EmbeddingManager:
    _instance = None
    _model = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance
    
    def __init__(self):
        if self._model is None:
            self._model = SentenceTransformer(EMBEDDING_MODEL, device=EMBEDDING_DEVICE)
    
    @property
    def model(self) -> SentenceTransformer:
        return self._model
    
    def embed(self, text: str) -> np.ndarray:
        return self._model.encode(text, convert_to_numpy=True)
    
    def embed_many(self, texts: List[str]) -> np.ndarray:
        return self._model.encode(texts, convert_to_numpy=True)
    
    @property
    def embedding_dim(self) -> int:
        return self._model.get_sentence_embedding_dimension()
