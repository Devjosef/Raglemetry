import re
from typing import List, Dict
from raglemetry.types import CitationReport


def extract_citations(text: str) -> List[str]:
    matches = re.findall(r'\bevidence_(\d+)\b', text, flags=re.IGNORECASE)
    return [f"evidence_{m}" for m in matches]


def validate_citations(answer: str, evidence_map: Dict[str, str]) -> CitationReport:
    extracted = extract_citations(answer)
    
    valid = []
    hallucinated = []
    
    for citation in extracted:
        if citation in evidence_map:
            valid.append(citation)
        else:
            hallucinated.append(citation)
    
    total = len(extracted)
    precision = len(valid) / total if total > 0 else 1.0
    
    return CitationReport(
        extracted_citations=extracted,
        valid_citations=valid,
        hallucinated_citations=hallucinated,
        precision=precision
    )


__all__ = ["extract_citations", "validate_citations"]
