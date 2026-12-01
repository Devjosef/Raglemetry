import yaml
from pathlib import Path

CORPUS_DATA = """
corpus:
  - id: "log_001"
    source_type: "application_log"
    timestamp: "2024-11-18T10:30:15Z"
    content: |
      [ERROR] Database connection timeout: failed to acquire connection from pool
      Service: api-server | Instance: i-prod-001
      Stacktrace: at DatabaseClient.connect (db.ts:124)
      At 2024-11-18 10:30:15 UTC, 450 out of 500 connections exhausted
    metadata:
      service: "api-server"
      environment: "production"
      severity: "critical"

  - id: "log_002"
    source_type: "application_log"
    timestamp: "2024-11-18T10:31:00Z"
    content: |
      [WARN] Unusual query latency spike detected
      Query: SELECT * FROM users WHERE status = 'active'
      p50: 50ms, p95: 2500ms, p99: 5000ms (normal: 50ms)
      Possible causes: missing index, full table scan, table lock
    metadata:
      service: "api-server"
      environment: "production"
      severity: "high"

  - id: "log_003"
    source_type: "application_log"
    timestamp: "2024-11-18T09:15:00Z"
    content: |
      [ERROR] Cache eviction failed: memory pressure exceeded threshold
      Evicted 50MB, but memory still at 95% capacity
      This may cause in-memory cache to become inconsistent
    metadata:
      service: "cache-layer"
      environment: "production"
      severity: "high"

  - id: "log_004"
    source_type: "application_log"
    timestamp: "2024-11-18T10:45:00Z"
    content: |
      [INFO] Database replication lag detected: 500ms
      Primary-to-replica sync latency increased from 50ms
      Read queries may return stale data temporarily
    metadata:
      service: "database"
      environment: "production"
      severity: "medium"

  - id: "metric_001"
    source_type: "database_telemetry"
    timestamp: "2024-11-18T10:30:00Z"
    content: |
      Database Connection Pool Metrics
      
      Pool Size: 500 | Active Connections: 450
      Utilization: 90% | Trend: rising (5 conn/sec)
      Queue Depth: 150 waiting connections
      
      Affected Query: SELECT * FROM users WHERE status = 'active'
      Query p99 latency: 5000ms (normal: 50ms)
      Rows returned: 1,245,000 (full table scan detected)
    metadata:
      database: "primary_pg"
      query_hash: "a7f8e2b9"
      environment: "production"

  - id: "metric_002"
    source_type: "database_telemetry"
    timestamp: "2024-11-18T09:00:00Z"
    content: |
      CPU Usage Metrics
      
      Baseline: 20% | Current: 85%
      Processes using high CPU:
        - cache_eviction_worker: 45% (normally: 5%)
        - garbage_collector: 25% (normally: 3%)
      
      Load average: 8.5 (4-core system, saturation threshold: 4.0)
      Temperature: 78°C (warning threshold: 85°C)
    metadata:
      service: "cache-layer"
      host: "prod-cache-01"
      environment: "production"

  - id: "metric_003"
    source_type: "database_telemetry"
    timestamp: "2024-11-18T10:35:00Z"
    content: |
      Memory Telemetry
      
      Total Available: 32GB
      Used: 30.4GB (95%)
      Swap: 2.1GB (active)
      Freed by GC: 500MB (expected: 2GB)
      
      Cache hit ratio: 65% (normal: 92%)
      Evictions per minute: 1200 (normal: 50)
      Eviction policy: LRU (Least Recently Used)
    metadata:
      service: "cache-layer"
      host: "prod-cache-01"
      environment: "production"

  - id: "commit_001"
    source_type: "git_commit"
    timestamp: "2024-11-17T15:45:30Z"
    content: |
      Commit: 7a3b2f9e8c1d6a4b (branch: main)
      Author: alice@example.com
      Date: Sat Nov 17 15:45:30 2024
      Message: Revert "Add aggressive cache eviction on memory pressure"
      
      This reverts commit 5e2c8a1f4b9d3e6a.
      
      The aggressive eviction policy caused:
      - CPU spike from 20% to 85% during peak traffic
      - Cache hit ratio dropped from 92% to 65%
      - User latency increased by 300ms
      
      Reverting to conservative eviction (1% threshold) reduces churn
      and maintains cache stability under load.
    metadata:
      repo: "platform/core"
      author: "alice@example.com"
      environment: "production"

  - id: "commit_002"
    source_type: "git_commit"
    timestamp: "2024-11-16T10:20:15Z"
    content: |
      Commit: 5e2c8a1f4b9d3e6a (branch: optimization-attempt)
      Author: bob@example.com
      Date: Mon Nov 16 10:20:15 2024
      Message: Add aggressive cache eviction on memory pressure
      
      Trigger eviction when memory > 80% (was: 95%)
      Evict in batches of 10MB (was: 100KB)
      
      This change aimed to prevent OOM errors but was not tested
      under sustained load. See follow-up commit 7a3b2f9e8c1d6a4b
      for revert and analysis.
    metadata:
      repo: "platform/core"
      author: "bob@example.com"
      environment: "staging"

  - id: "commit_003"
    source_type: "git_commit"
    timestamp: "2024-11-15T14:30:00Z"
    content: |
      Commit: 2f8b4e6c9a1d3f5e (branch: main)
      Author: charlie@example.com
      Date: Fri Nov 15 14:30:00 2024
      Message: Add index on users(status) column
      
      Addresses slow queries on status filtering.
      Index reduces full table scans from O(n) to O(log n).
      Expected improvement: 100x faster for status queries.
      
      Test results: Query p99 latency reduced from 5000ms to 50ms.
    metadata:
      repo: "platform/core"
      author: "charlie@example.com"
      environment: "staging"

  - id: "runbook_001"
    source_type: "runbook"
    timestamp: "2024-11-18T08:00:00Z"
    content: |
      Runbook: Database Connection Pool Saturation
      
      
      Severity: Critical | Oncall: ops-team
      
      Symptoms:
        - API error rate spikes above 5%
        - Database connection timeout errors in logs
        - p99 latency exceeds 5 seconds
      
      Diagnosis:
      1. SSH to prod-db-master: ssh -i ~/.ssh/prod.pem ubuntu@db-master.internal
      2. Connect to PostgreSQL: psql -U postgres
      3. Check connection pool: SELECT sum(numbackends) FROM pg_stat_database;
      4. List active queries: SELECT pid, query, duration FROM pg_stat_activity;
      
      Remediation:
      1. Identify long-running queries: SELECT * FROM pg_stat_statements ORDER BY calls DESC LIMIT 5;
      2. Kill idle connections: SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE state = 'idle' AND query_start < now() - interval '5 min';
      3. Restart connection pool (optional): systemctl restart pgpool2
      
      Prevention:
        - Add index on frequently queried columns (see commit 2f8b4e6c9a1d3f5e)
        - Monitor connection utilization (threshold: 80%)
        - Set max_connections = 500 (review after load test)
      
      Escalation: If pool remains saturated after 10 minutes, page on-call DBA.
    metadata:
      severity: "critical"
      tags: ["database", "troubleshooting", "incident-response"]
      last_updated: "2024-11-18"

  - id: "runbook_002"
    source_type: "runbook"
    timestamp: "2024-11-18T08:00:00Z"
    content: |
      Runbook: High CPU Usage in Cache Layer
      
      
      Severity: High | Oncall: cache-team
      
      Symptoms:
        - CPU utilization above 80%
        - User latency increases by >200ms
        - Cache hit ratio drops below 70%
      
      Diagnosis:
      1. Check metrics: curl http://prod-cache-01:9090/metrics | grep cache
      2. Identify hot keys: redis-cli --stat (sample for 10 seconds)
      3. Review recent deployments: git log --oneline -10 (look for cache-related changes)
      
      Remediation:
      1. Check if aggressive eviction is enabled: grep EVICTION_THRESHOLD /etc/cache.conf
      2. If EVICTION_THRESHOLD < 95, increase to 95: edit /etc/cache.conf
      3. Restart cache service: systemctl restart cache-layer
      4. Verify CPU drops: watch -n 1 'ps aux | grep cache'
      
      Prevention:
        - Revert aggressive cache eviction (see commit 7a3b2f9e8c1d6a4b)
        - Use conservative eviction policy (5% threshold)
        - Monitor CPU and cache hit ratio in Prometheus
      
      Escalation: If CPU remains high after restart, check for memory leak: top -p <PID>
    metadata:
      severity: "high"
      tags: ["cache", "performance", "incident-response"]
      last_updated: "2024-11-18"

  - id: "runbook_003"
    source_type: "runbook"
    timestamp: "2024-11-18T08:00:00Z"
    content: |
      Runbook: Slow Database Queries
      
      
      Severity: Medium | Oncall: database-team
      
      Symptoms:
        - Query p99 latency exceeds 1000ms (normal: 50ms)
        - Full table scans detected in slow query log
        - Database I/O utilization near 100%
      
      Diagnosis:
      1. Check slow query log: SELECT query, mean_time, calls FROM pg_stat_statements ORDER BY mean_time DESC LIMIT 10;
      2. Examine execution plan: EXPLAIN (ANALYZE, BUFFERS) <query>;
      3. Look for missing indexes: Check SCAN type in EXPLAIN output
      
      Common Culprits:
        - No index on WHERE clause columns
        - Full table scan due to loose indexes
        - Join without foreign key constraints
      
      Remediation:
      1. Create missing index: CREATE INDEX idx_users_status ON users(status);
      2. Analyze updated index: ANALYZE;
      3. Re-run EXPLAIN to verify improvement
      
      Prevention:
        - Add indexes before deploying filtering changes
        - Run EXPLAIN on all new queries during code review
        - Monitor pg_stat_statements continuously
      
      Verification: Run query and verify p99 latency returns to <100ms.
    metadata:
      severity: "medium"
      tags: ["database", "performance", "query-optimization"]
      last_updated: "2024-11-18"

  - id: "runbook_004"
    source_type: "runbook"
    timestamp: "2024-11-18T08:00:00Z"
    content: |
      Incident Response Checklist
      
      
      Phase 1: Detection & Triage (5 min)
      - Alert triggered (error rate > 5% OR p99 latency > 1s)
      - Acknowledge alert in PagerDuty
      - Gather initial metrics: Prometheus, CloudWatch, logs
      - Determine severity: Critical (users impacted) vs High vs Medium
      
      Phase 2: Diagnosis (10 min)
      - Collect logs: tail -f app.log | grep ERROR
      - Check resource utilization: CPU, memory, disk, network
      - Review recent deployments: git log --oneline -20
      - Check database performance: pg_stat_statements, replication lag
      
      Phase 3: Mitigation (5 min)
      - Scale up affected service: kubectl scale deployment api-server --replicas=5
      - OR restart service: systemctl restart api-server
      - OR revert recent change: git revert <commit-hash>
      - Monitor error rate for improvement
      
      Phase 4: Resolution & Post-Incident (after mitigation)
      - Verify user impact resolved (error rate < 1%)
      - Document timeline in Slack #incidents channel
      - Schedule post-mortem meeting within 24 hours
      - Create ticket for permanent fix
      - Update relevant runbooks
      
      Escalation Contacts:
        - Cache Team Lead: alice@example.com (Slack: @alice)
        - Database Team Lead: charlie@example.com (Slack: @charlie)
        - On-Call Manager: ops-manager@example.com (Slack: @ops-manager)
    metadata:
      severity: "critical"
      tags: ["incident-response", "process"]
      last_updated: "2024-11-18"

  - id: "doc_001"
    source_type: "runbook"
    timestamp: "2024-11-15T12:00:00Z"
    content: |
      Architecture Overview: Incident Response System
      
      
      Components:
      1. API Server: Handles user requests, backed by PostgreSQL
      2. Cache Layer: Redis cluster, reduces database load
      3. Database: PostgreSQL primary + replicas (read-only)
      4. Monitoring: Prometheus + Grafana for metrics
      
      Data Flow:
      User Request
        -> API Server
        -> Check Cache (Redis)
        -> If miss, query PostgreSQL
        -> Return response + cache result
      
      Failure Modes:
      - Cache saturation: Evict LRU items, may spike CPU
      - Database pool exhaustion: Reject new connections
      - Slow queries: Missing indexes, poor query plans
      - Replication lag: Replicas return stale data
      
      Mitigations:
      - Auto-scaling for API and cache layers
      - Connection pooling with queue depth monitoring
      - Query result caching with TTL
      - Index monitoring and automatic creation
    metadata:
      severity: "informational"
      tags: ["architecture", "reference"]
      last_updated: "2024-11-15"
"""


def load_corpus_yaml(content: str) -> dict:
    return yaml.safe_load(content)


def save_corpus_to_file(filepath: Path, content: str):
    filepath.parent.mkdir(parents=True, exist_ok=True)
    with open(filepath, "w") as f:
        f.write(content)


if __name__ == "__main__":
    from pathlib import Path
    corpus_file = Path(__file__).parent.parent / "data" / "corpus.yaml"
    save_corpus_to_file(corpus_file, CORPUS_DATA)
    print(f"Saved corpus to {corpus_file}")
