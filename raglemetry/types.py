from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Literal, Optional


@dataclass
class EvidenceDoc:
    id: str
    source_type: Literal["application_log", "git_commit", "database_telemetry", "runbook"]
    timestamp: datetime
    content: str
    metadata: Dict[str, str]

    @property
    def summary(self) -> str:
        lines = self.content.split("\n")
        return lines[0][:100]


@dataclass
class RetrievalResult:
    documents: List[EvidenceDoc]
    scores: List[float]
    ids: List[str]
    latency_ms: float


@dataclass
class GenerationResult:
    answer: str
    model: str
    input_tokens: Optional[int]
    output_tokens: Optional[int]
    latency_ms: float


@dataclass
class CitationReport:
    extracted_citations: List[str]
    valid_citations: List[str]
    hallucinated_citations: List[str]
    precision: float

    @property
    def is_valid(self) -> bool:
        return len(self.hallucinated_citations) == 0


@dataclass
class RAGResult:
    query: str
    answer: str
    retrieved_docs: RetrievalResult
    generation_result: GenerationResult
    citations: CitationReport
    total_latency_ms: float
