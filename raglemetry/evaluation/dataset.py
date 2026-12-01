from dataclasses import dataclass
from typing import List
import yaml

from raglemetry.config import EVALUATION_FILE


@dataclass
class EvalQuery:
    id: str
    text: str
    gold_evidence_ids: List[str]
    expected_answer: str = ""


EVALUATION_DATA = """
queries:
  - id: "query_1"
    text: "What caused the database connection pool to saturate?"
    gold_evidence_ids: ["metric_001", "log_001", "runbook_001"]
    expected_answer: |
      The database connection pool became saturated due to a full table scan on 
      the users table when querying by status. Query p99 latency spiked from 50ms 
      to 5000ms, exhausting all 500 available connections.

  - id: "query_2"
    text: "What code change caused the CPU spike in the cache layer?"
    gold_evidence_ids: ["commit_002", "metric_002"]
    expected_answer: |
      The aggressive cache eviction policy (commit 5e2c8a1f) triggered by 80% 
      memory threshold caused CPU to spike from 20% to 85%. The fix was to 
      revert to conservative eviction (commit 7a3b2f9e).

  - id: "query_3"
    text: "How do I fix slow database queries?"
    gold_evidence_ids: ["commit_003", "runbook_003"]
    expected_answer: |
      Add an index on the WHERE clause column. For example, the index on 
      users(status) reduced query p99 latency from 5000ms to 50ms.

  - id: "query_4"
    text: "What are the symptoms of database connection pool saturation?"
    gold_evidence_ids: ["log_001", "metric_001"]
    expected_answer: |
      Connection pool saturation manifests as: (1) API error rate spikes, 
      (2) database timeout errors in logs, (3) p99 latency exceeds 5 seconds, 
      (4) waiting connections queue up.

  - id: "query_5"
    text: "What is the incident response process?"
    gold_evidence_ids: ["runbook_004"]
    expected_answer: |
      The incident response process has 4 phases: Detection & Triage (5 min), 
      Diagnosis (10 min), Mitigation (5 min), and Resolution & Post-Incident.

  - id: "query_6"
    text: "How do I diagnose cache layer CPU issues?"
    gold_evidence_ids: ["metric_002", "runbook_002"]
    expected_answer: |
      Check metrics for CPU baseline vs current, identify hot processes, 
      review recent deployments for cache-related changes.

  - id: "query_7"
    text: "What was the root cause of the cache eviction problem?"
    gold_evidence_ids: ["commit_002", "log_003"]
    expected_answer: |
      Aggressive cache eviction was triggered when memory exceeded 80%, 
      causing excessive churn and CPU spike.

  - id: "query_8"
    text: "How do I check PostgreSQL connection status?"
    gold_evidence_ids: ["runbook_001"]
    expected_answer: |
      Connect to PostgreSQL and run: SELECT sum(numbackends) FROM pg_stat_database; 
      or SELECT pid, query, duration FROM pg_stat_activity;

  - id: "query_9"
    text: "What was the architecture of the incident response system?"
    gold_evidence_ids: ["doc_001"]
    expected_answer: |
      The system has 4 components: API Server (backed by PostgreSQL), 
      Cache Layer (Redis), Database (PostgreSQL primary + replicas), 
      and Monitoring (Prometheus + Grafana).

  - id: "query_10"
    text: "How do I mitigate a critical incident?"
    gold_evidence_ids: ["runbook_004"]
    expected_answer: |
      Phase 3: Mitigation involves scaling up the affected service, 
      restarting services, or reverting recent changes.
"""


def load_evaluation_dataset() -> List[EvalQuery]:
    if not EVALUATION_FILE.exists():
        EVALUATION_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(EVALUATION_FILE, "w") as f:
            f.write(EVALUATION_DATA)
    
    with open(EVALUATION_FILE, "r") as f:
        data = yaml.safe_load(f)
    
    queries = []
    for item in data.get("queries", []):
        query = EvalQuery(
            id=item["id"],
            text=item["text"],
            gold_evidence_ids=item.get("gold_evidence_ids", []),
            expected_answer=item.get("expected_answer", "")
        )
        queries.append(query)
    
    return queries
