from contextlib import asynccontextmanager
from typing import List, Optional

from fastapi import FastAPI, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from raglemetry.config import CORS_ORIGINS, PROJECT_ROOT
from raglemetry.generation.openrouter import OpenRouterProvider
from raglemetry.pipeline import RAGPipeline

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


class RevalidatingStaticFiles(StaticFiles):
    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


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
        allow_headers=["Content-Type", "X-OpenRouter-Key"],
    )


@app.get("/api/health", response_model=HealthResponse)
def health() -> HealthResponse:
    provider = app.state.pipeline.provider
    if provider is None:
        return HealthResponse(provider="none", model=None)
    return HealthResponse(provider=type(provider).__name__.removesuffix("Provider").lower(), model=provider.model)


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
def chat(
    request: ChatRequest,
    x_openrouter_key: Optional[str] = Header(default=None, max_length=256),
) -> ChatResponse:
    provider = OpenRouterProvider(api_key=x_openrouter_key.strip()) if x_openrouter_key and x_openrouter_key.strip() else None
    result = app.state.pipeline.query(request.question.strip(), provider=provider)

    evidence = [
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
            zip(result.retrieved_docs.documents, result.retrieved_docs.scores), start=1
        )
    ]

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
