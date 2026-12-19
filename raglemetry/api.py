from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import json
import time
from typing import Deque, Dict, Iterator, List, Literal, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from raglemetry.citation import validate_citations
from raglemetry.config import CORS_ORIGINS, PROJECT_ROOT
from raglemetry.pipeline import RAGPipeline
from raglemetry.prompt import SYSTEM_PROMPT, build_grounded_prompt, verify_grounded_response
from raglemetry.types import EvidenceDoc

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

EvidenceSourceType = Literal[
    "application_log",
    "git_commit",
    "database_telemetry",
    "runbook",
    "log",
    "git",
    "telemetry",
]

SOURCE_TYPE_ALIASES: Dict[str, str] = {
    "log": "application_log",
    "git": "git_commit",
    "telemetry": "database_telemetry",
}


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


class VerificationInfo(BaseModel):
    ok: bool
    missing_citation_sentences: List[str] = Field(default_factory=list)
    unknown_ids: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)


class ChatResponse(BaseModel):
    answer: str
    ok: bool
    model: str
    latency_ms: float
    citations: CitationInfo
    evidence: List[EvidenceItem]
    verification: Optional[VerificationInfo] = None


class HealthResponse(BaseModel):
    provider: str
    model: Optional[str]


class DocPage(BaseModel):
    slug: str
    title: str
    file: str


class EvidenceDocInput(BaseModel):
    id: str
    source_type: EvidenceSourceType
    timestamp: str = ""
    content: str = ""
    metadata: Dict[str, str] = Field(default_factory=dict)


class VerifyResponseRequest(BaseModel):
    answer: str
    evidence_map: Dict[str, str]
    query: Optional[str] = None
    evidence_docs: Optional[List[EvidenceDocInput]] = None


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        # Leftmost IP is the original client when behind a trusted reverse proxy
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _parse_timestamp(raw: str) -> datetime:
    if not raw:
        return datetime.now(timezone.utc)
    normalized = raw.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError:
        return datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _to_evidence_docs(inputs: Optional[List[EvidenceDocInput]]) -> Optional[List[EvidenceDoc]]:
    if not inputs:
        return None
    return [
        EvidenceDoc(
            id=item.id,
            source_type=SOURCE_TYPE_ALIASES.get(item.source_type, item.source_type),
            timestamp=_parse_timestamp(item.timestamp),
            content=item.content,
            metadata=item.metadata,
        )
        for item in inputs
    ]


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
    if provider is None or not hasattr(provider, "generate_stream"):
        yield json.dumps({"type": "error", "error": "Streaming provider unavailable"}) + "\n"
        return

    try:
        retrieval_result = pipeline.retriever.retrieve(question)
        evidence = _build_evidence_items(retrieval_result)
        prompt, evidence_map = build_grounded_prompt(question, retrieval_result.documents)

        chunks: List[str] = []
        for delta in provider.generate_stream(prompt):
            chunks.append(delta)
            yield json.dumps({"type": "delta", "text": delta}) + "\n"

        full_answer = "".join(chunks).strip()
        verification = verify_grounded_response(
            full_answer,
            evidence_map,
            evidence_docs=retrieval_result.documents,
            query=question,
        )
        citation_report = validate_citations(verification.text, evidence_map)
        latency_ms = round((time.perf_counter() - start_time) * 1000, 1)

        yield (
            json.dumps(
                {
                    "type": "done",
                    "answer": verification.text,
                    "ok": provider.model not in NO_ANSWER_MODELS,
                    "model": provider.model,
                    "latency_ms": latency_ms,
                    "citations": {
                        "valid": sorted(set(citation_report.valid_citations)),
                        "hallucinated": sorted(set(citation_report.hallucinated_citations)),
                    },
                    "verification": {
                        "ok": verification.ok,
                        "missing_citation_sentences": verification.missing_citation_sentences,
                        "unknown_ids": verification.unknown_ids,
                        "warnings": verification.warnings,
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


@app.get("/api/system-prompt")
def get_system_prompt():
    return {"system_prompt": SYSTEM_PROMPT}


@app.post("/api/verify-response")
def post_verify_response(req: VerifyResponseRequest):
    res = verify_grounded_response(
        req.answer,
        req.evidence_map,
        evidence_docs=_to_evidence_docs(req.evidence_docs),
        query=req.query,
    )
    return {
        "text": res.text,
        "ok": res.ok,
        "missing_citation_sentences": res.missing_citation_sentences,
        "unknown_ids": res.unknown_ids,
        "warnings": res.warnings,
    }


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
    evidence_map = {item.label: item.id for item in evidence}
    verification = verify_grounded_response(
        result.answer,
        evidence_map,
        evidence_docs=result.retrieved_docs.documents,
        query=question,
    )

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
        verification=VerificationInfo(
            ok=verification.ok,
            missing_citation_sentences=verification.missing_citation_sentences,
            unknown_ids=verification.unknown_ids,
            warnings=verification.warnings,
        ),
    )


if DOCS_DIR.is_dir():
    app.mount("/docs-src", RevalidatingStaticFiles(directory=DOCS_DIR), name="docs-src")

if WEB_DIR.is_dir():
    app.mount("/", RevalidatingStaticFiles(directory=WEB_DIR, html=True), name="web")