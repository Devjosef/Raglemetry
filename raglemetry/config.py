import os
from pathlib import Path
from typing import Literal

PROJECT_ROOT = Path(__file__).parent.parent
DATA_DIR = PROJECT_ROOT / "data"
VECTORSTORE_DIR = DATA_DIR / "vectorstore"
CORPUS_FILE = Path(os.getenv("RAGLEMETRY_CORPUS_FILE") or DATA_DIR / "corpus.yaml")
EVALUATION_FILE = DATA_DIR / "evaluation.yaml"

DATA_DIR.mkdir(exist_ok=True)
VECTORSTORE_DIR.mkdir(exist_ok=True)

ENV = os.getenv("RAGLEMETRY_ENV", "development").lower()
DEBUG = ENV == "development"

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
LLM_MODE = os.getenv("LLM_MODE", "auto")

OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5-coder:7b")

EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
EMBEDDING_DEVICE = os.getenv("EMBEDDING_DEVICE", "cpu")

RETRIEVAL_K = int(os.getenv("RETRIEVAL_K", "5"))
HYBRID_ALPHA = float(os.getenv("HYBRID_ALPHA", "0.7"))

LLM_TIMEOUT = int(os.getenv("LLM_TIMEOUT", "30000"))

CORS_ORIGINS = [o.strip() for o in os.getenv("RAGLEMETRY_CORS_ORIGINS", "").split(",") if o.strip()]


def get_llm_provider() -> Literal["openrouter", "ollama", "none"]:
    mode = os.getenv("LLM_MODE", LLM_MODE)
    api_key = os.getenv("OPENROUTER_API_KEY", OPENROUTER_API_KEY)

    if mode != "auto":
        if mode in ("openrouter", "ollama", "none"):
            return mode
        raise ValueError(f"Invalid LLM_MODE: {mode}")

    if api_key:
        return "openrouter"

    return "none"