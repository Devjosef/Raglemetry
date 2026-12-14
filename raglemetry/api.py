from collections import defaultdict, deque
from contextlib import asynccontextmanager
import json
import time
from typing import Deque, Dict, Iterator, List, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from raglemetry.citation import validate_citations
from raglemetry.config import CORS_ORIGINS, PROJECT_ROOT
from raglemetry.pipeline import RAGPipeline
from raglemetry.prompt import build_grounded_prompt

WEB_DIR = PROJECT_ROOT / "web"
DOCS_DIR = PROJECT_ROOT / "docs"
DOC_PAGES = [
    ("start-here", "start-here.md"),
    ("how-it-works", "how-it-works.md"),
    ("why", "why.md"),
    ("your-data", "your-data.md"),
    ("running-it", "running-it.md"),
]
NO_ANSWER_MODELS = {"error", "retrieval-only"}

# Per-IP rate limit for /api/chat (requests per window_seconds)
RATE_LIMIT_MAX_REQUESTS = 20
RATE_LIMIT_WINDOW_SECONDS = 60


class RateLimiter:
    def __init__(self, max_requests: int, window_seconds: int):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        q = self._hits[key]
        while q and q[0] <= cutoff:
            q.popleft()
        if len(q) >= self.max_requests:
            raise HTTPException(
                status_code=429,
                detail="Rate limit exceeded. Please wait a moment and try again.",
            )
        q.append(now)


chat_limiter = RateLimiter(RATE_LIMIT_MAX_REQUESTS, RATE_LIMIT_WINDOW_SECONDS)


class RevalidatingStaticFiles(StaticFiles):
    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    stream: bool = False


class EvidenceItem(BaseModel):
    label: str
    id: str
    source_type: str
    timestamp: str
    summary: str
    content: str
    score: float


class CitationInfo(BaseModel):
    valid: List[str]
    hallucinated: List[str]


class ChatResponse(BaseModel):
    answer: str
    ok: bool
    model: str
    latency_ms: float
    citations: CitationInfo
    evidence: List[EvidenceItem]


class HealthResponse(BaseModel):
    provider: str
    model: Optional[str]


class DocPage(BaseModel):
    slug: str
    title: str
    file: str


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        # Leftmost IP is the original client when behind a trusted reverse proxy
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _build_evidence_items(retrieved_docs) -> List[EvidenceItem]:
    return [
        EvidenceItem(
            label=f"evidence_{index}",
            id=doc.id,
            source_type=doc.source_type,
            timestamp=doc.timestamp.isoformat(),
            summary=doc.summary,
            content=doc.content,
            score=round(score, 4),
        )
        for index, (doc, score) in enumerate(
            zip(retrieved_docs.documents, retrieved_docs.scores), start=1
        )
    ]


def _stream_chat_ndjson(
    pipeline: RAGPipeline,
    question: str,
    start_time: float,
) -> Iterator[str]:
    provider = getattr(pipeline, "provider", None)
    try:
        retrieval_result = pipeline.retriever.retrieve(question)
        evidence = _build_evidence_items(retrieval_result)
        prompt, evidence_map = build_grounded_prompt(question, retrieval_result.documents)

        chunks: List[str] = []
        for delta in provider.generate_stream(prompt):
            chunks.append(delta)
            yield json.dumps({"type": "delta", "text": delta}) + "\n"

        full_answer = "".join(chunks).strip()
        citation_report = validate_citations(full_answer, evidence_map)
        latency_ms = round((time.perf_counter() - start_time) * 1000, 1)

        yield (
            json.dumps(
                {
                    "type": "done",
                    "answer": full_answer,
                    "ok": provider.model not in NO_ANSWER_MODELS,
                    "model": provider.model,
                    "latency_ms": latency_ms,
                    "citations": {
                        "valid": sorted(set(citation_report.valid_citations)),
                        "hallucinated": sorted(set(citation_report.hallucinated_citations)),
                    },
                    "evidence": [item.model_dump() for item in evidence],
                }
            )
            + "\n"
        )
    except Exception as exc:
        yield json.dumps({"type": "error", "error": str(exc)}) + "\n"


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.pipeline = RAGPipeline()
    yield


app = FastAPI(
    title="Raglemetry",
    lifespan=lifespan,
    docs_url="/api/reference",
    redoc_url=None,
    openapi_url="/api/openapi.json",
)

if CORS_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=CORS_ORIGINS,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )


@app.get("/api/health", response_model=HealthResponse)
def health() -> HealthResponse:
    provider = app.state.pipeline.provider
    if provider is None:
        return HealthResponse(provider="none", model=None)
    return HealthResponse(
        provider=type(provider).__name__.removesuffix("Provider").lower(),
        model=provider.model,
    )


@app.get("/api/docs", response_model=List[DocPage])
def docs_index() -> List[DocPage]:
    pages = []
    for slug, file in DOC_PAGES:
        path = DOCS_DIR / file
        if not path.is_file():
            continue
        lines = path.read_text(encoding="utf-8").splitlines()
        title = next((line[2:].strip() for line in lines if line.startswith("# ")), slug)
        pages.append(DocPage(slug=slug, title=title, file=file))
    return pages


@app.post("/api/chat", response_model=ChatResponse)
def chat(request_data: ChatRequest, request: Request):
    start_time = time.perf_counter()
    chat_limiter.check(_client_ip(request))
    question = request_data.question.strip()
    pipeline: RAGPipeline = app.state.pipeline
    provider = getattr(pipeline, "provider", None)

    if request_data.stream and provider is not None and hasattr(provider, "generate_stream"):
        return StreamingResponse(
            _stream_chat_ndjson(pipeline, question, start_time),
            media_type="application/x-ndjson",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    result = pipeline.query(question)
    evidence = _build_evidence_items(result.retrieved_docs)

    return ChatResponse(
        answer=result.answer,
        ok=result.generation_result.model not in NO_ANSWER_MODELS,
        model=result.generation_result.model,
        latency_ms=round(result.total_latency_ms, 1),
        citations=CitationInfo(
            valid=sorted(set(result.citations.valid_citations)),
            hallucinated=sorted(set(result.citations.hallucinated_citations)),
        ),
        evidence=evidence,
    )


if DOCS_DIR.is_dir():
    app.mount("/docs-src", RevalidatingStaticFiles(directory=DOCS_DIR), name="docs-src")

if WEB_DIR.is_dir():
    app.mount("/", RevalidatingStaticFiles(directory=WEB_DIR, html=True), name="web")