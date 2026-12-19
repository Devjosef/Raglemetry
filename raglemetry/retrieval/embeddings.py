import os
from pathlib import Path
from typing import List, Optional

import numpy as np
import onnxruntime as ort

from raglemetry.config import EMBEDDING_MODEL


def _resolve_onnx_model_path(model_name: Optional[str] = None) -> Path:
    env_path = os.getenv("ONNX_MODEL_PATH")
    if env_path:
        p = Path(env_path)
        return p / "model.onnx" if p.is_dir() else p

    candidate = Path(model_name) if model_name else Path(EMBEDDING_MODEL)
    if candidate.is_file() and candidate.suffix == ".onnx":
        return candidate
    if candidate.is_dir() and (candidate / "model.onnx").is_file():
        return candidate / "model.onnx"

    repo_model = Path(__file__).resolve().parents[2] / "models/onnx-minilm/model.onnx"
    if repo_model.is_file():
        return repo_model

    return Path("/tmp/onnx-minilm/model.onnx")


class _FastTokenizerAdapter:
    def __init__(self, tokenizer_json: Path, max_length: int = 256):
        from tokenizers import Tokenizer

        self.max_length = max_length
        self._tok = Tokenizer.from_file(str(tokenizer_json))
        if hasattr(self._tok, "enable_truncation"):
            try:
                self._tok.enable_truncation(max_length=max_length)
            except Exception:
                pass
        if hasattr(self._tok, "enable_padding"):
            try:
                self._tok.enable_padding(pad_id=0, pad_token="[PAD]")
            except Exception:
                pass

    def __call__(self, texts: List[str], max_length: int = 256):
        limit = max_length or self.max_length
        if hasattr(self._tok, "encode_batch"):
            encodings = self._tok.encode_batch(texts)
        else:
            encodings = [self._tok.encode(t) for t in texts]
        trimmed = [
            (
                list(e.ids[:limit]),
                list(e.attention_mask[:limit]),
                list(e.type_ids[:limit]),
            )
            for e in encodings
        ]
        max_len = max((len(ids) for ids, _, _ in trimmed), default=1)
        input_ids, attention_mask, token_type_ids = [], [], []
        for ids, mask, tids in trimmed:
            pad_len = max_len - len(ids)
            input_ids.append(ids + [0] * pad_len)
            attention_mask.append(mask + [0] * pad_len)
            token_type_ids.append(tids + [0] * pad_len)
        return {
            "input_ids": np.array(input_ids, dtype=np.int64),
            "attention_mask": np.array(attention_mask, dtype=np.int64),
            "token_type_ids": np.array(token_type_ids, dtype=np.int64),
        }
class EmbeddingManager:
    _instance = None
    _session = None
    _tokenizer = None
    _input_names = None
    _embedding_dim = None
    _model_path = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if self._session is None:
            model_path = _resolve_onnx_model_path()
            if not model_path.is_file():
                raise FileNotFoundError(f"ONNX model not found at {model_path}")

            tokenizer_dir = model_path.parent
            tokenizer_json = tokenizer_dir / "tokenizer.json"
            self._model_path = model_path

            if tokenizer_json.is_file():
                self._tokenizer = _FastTokenizerAdapter(tokenizer_json, max_length=256)
                self._use_fast = True
            else:
                from transformers import AutoTokenizer

                self._tokenizer = AutoTokenizer.from_pretrained(str(tokenizer_dir))
                self._use_fast = False

            self._session = ort.InferenceSession(
                str(model_path),
                providers=["CPUExecutionProvider"],
            )
            self._input_names = {i.name for i in self._session.get_inputs()}

            probe = self.embed_many(["dimension probe"])
            self._embedding_dim = int(probe.shape[1])

    @property
    def session(self) -> ort.InferenceSession:
        return self._session

    @property
    def embedding_dim(self) -> int:
        if self._embedding_dim is None:
            return 384
        return self._embedding_dim

    def _mean_pool_normalize(self, token_emb: np.ndarray, attention_mask: np.ndarray) -> np.ndarray:
        mask = np.expand_dims(attention_mask, axis=-1).astype(np.float32)
        pooled = np.sum(token_emb * mask, axis=1) / np.clip(np.sum(mask, axis=1), 1e-9, None)
        norms = np.linalg.norm(pooled, axis=1, keepdims=True)
        return (pooled / np.clip(norms, 1e-12, None)).astype(np.float32)

    def embed_many(self, texts: List[str], batch_size: int = 32) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.embedding_dim), dtype=np.float32)

        chunks = []
        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            if self._use_fast:
                enc = self._tokenizer(batch, max_length=256)
            else:
                enc = self._tokenizer(
                    batch,
                    padding=True,
                    truncation=True,
                    max_length=256,
                    return_tensors="np",
                )
            feeds = {k: enc[k] for k in self._input_names if k in enc}
            token_emb = self._session.run(None, feeds)[0]
            chunks.append(self._mean_pool_normalize(token_emb, enc["attention_mask"]))

        return np.vstack(chunks)

    def embed(self, text: str) -> np.ndarray:
        return self.embed_many([text])[0]
