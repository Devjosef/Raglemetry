import time
from typing import Optional

from raglemetry.types import RAGResult
from raglemetry.retrieval.hybrid import HybridRetriever
from raglemetry.prompt import build_grounded_prompt
from raglemetry.generation import get_provider
from raglemetry.generation.provider import LLMProvider
from raglemetry.citation import validate_citations
from raglemetry.config import RETRIEVAL_K


class RAGPipeline:
    def __init__(self):
        self.retriever = HybridRetriever()
        self.provider = get_provider()
    
    def query(
        self, question: str, k: int = RETRIEVAL_K, provider: Optional[LLMProvider] = None
    ) -> RAGResult:
        pipeline_start = time.time()
        
        retrieval_result = self.retriever.retrieve(question, k=k)
        
        prompt, evidence_map = build_grounded_prompt(question, retrieval_result.documents)
        
        active_provider = provider or self.provider

        if active_provider:
            try:
                generation_result = active_provider.generate(prompt)
                answer = generation_result.text
            except Exception as error:
                answer = f"Generation failed: {error}. Retrieval-only mode."
                from raglemetry.generation.provider import LLMResponse
                generation_result = LLMResponse(
                    text=answer,
                    model="error",
                    latency_ms=0.0
                )
        else:
            answer = "No LLM provider available. Retrieval-only mode."
            from raglemetry.generation.provider import LLMResponse
            generation_result = LLMResponse(
                text=answer,
                model="retrieval-only",
                latency_ms=0.0
            )
        
        citation_report = validate_citations(answer, evidence_map)
        
        total_latency_ms = (time.time() - pipeline_start) * 1000
        
        return RAGResult(
            query=question,
            answer=answer,
            retrieved_docs=retrieval_result,
            generation_result=generation_result,
            citations=citation_report,
            total_latency_ms=total_latency_ms
        )
    
    def is_provider_available(self) -> bool:
        return self.provider is not None
    
    def get_provider_name(self) -> str:
        if self.provider is None:
            return "none"
        return self.provider.model.split("/")[-1] if hasattr(self.provider, "model") else "unknown"
