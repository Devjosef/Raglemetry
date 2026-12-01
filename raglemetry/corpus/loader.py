from datetime import datetime
from typing import List
import yaml

from raglemetry.types import EvidenceDoc
from raglemetry.config import CORPUS_FILE
from raglemetry.corpus import CORPUS_DATA, save_corpus_to_file


def load_corpus() -> List[EvidenceDoc]:
    if not CORPUS_FILE.exists():
        save_corpus_to_file(CORPUS_FILE, CORPUS_DATA)
    
    with open(CORPUS_FILE, "r") as f:
        data = yaml.safe_load(f)
    
    docs = []
    for item in data.get("corpus", []):
        doc = EvidenceDoc(
            id=item["id"],
            source_type=item["source_type"],
            timestamp=datetime.fromisoformat(item["timestamp"].replace("Z", "+00:00")),
            content=item["content"],
            metadata=item.get("metadata", {})
        )
        docs.append(doc)
    
    return docs


def get_corpus_index() -> dict:
    docs = load_corpus()
    return {doc.id: doc for doc in docs}
