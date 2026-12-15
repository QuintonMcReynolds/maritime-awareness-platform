# RFC-001: Maritime Domain Awareness platform architecture

| | |
|---|---|
| Status | Accepted |
| Author | Quinton McReynolds |
| Reviewers | Architecture, Security, Data, Ops (simulated review in this repo) |
| Date | 2026-12-15 |

## 1. Problem
Analysts need one trustworthy view of vessel positions and suspicious behavior. That means transponders going dark, spoofed positions, and entries into
restricted areas, assembled from AIS feeds that arrive as files from several partners. Today the files are hand-loaded into
spreadsheets. There is no record of what was dropped and why, and nothing alerts in near-real time.

## 2. Goals and non-goals
**Goals**
- Ingest partner AIS drops hourly, with **auditable data quality**: every rejected record has a named reason, and bad batches are blocked.
- Detect three behaviors (AIS gap, position jump, zone entry) and serve them to a REST API and a dashboard.
- Run on AWS GovCloud-compatible services with a NIST 800-53 moderate baseline in mind. Produce audit evidence on every build.
- The same code and modules in dev and prod, with promotion by artifact digest.

**Non-goals (v1)**
- Real-time streaming from terrestrial AIS receivers. See §7, Kafka in phase 2.
- Track fusion with radar or other sensors. Classified data sources.

## 3. Proposed design

```
partner SFTP/S3 ──► S3 raw (landing/) ──EventBridge──► Airflow (ais_ingest DAG)
                                                         │  extract → validate (10 rules) → detect → load
                                                         │  reject-rate gate (default 5%) → fail task, alert
                                                         ▼
                                               RDS PostgreSQL 16 (Multi-AZ in prod)
                                                         │
                         EKS (private) ── mda-api (FastAPI, 2–10 pods, HPA) ──► React dashboard, downstream REST consumers
                                                         │
                    stdout JSON ──► Splunk OTel Collector ──► Splunk (alerts, dashboards)
S3 raw (archive/) ──► Glue crawler ──► Glue Data Catalog ──► Athena (historical analysis)
```

### 3.1 Data model
`vessels` (one row per MMSI), `positions` (unique on mmsi+ts), `alerts` (unique on mmsi+kind+ts), and `quality_runs` (one row per batch).
The natural unique keys make every load **idempotent**, so an Airflow retry or a replayed file cannot duplicate data.

### 3.2 Data quality
The rules are explicit and named: MMSI format and MID range, timestamp parse and not-in-future, numeric parse, coordinate range,
null island, SOG ≤ 102.2 kn, COG < 360, and duplicates. Reject counts by rule are stored per batch and sent to Splunk. A batch over the
reject threshold **fails**. It stays in `landing/` for investigation instead of loading partially.

### 3.3 Detections
They run per vessel, in time order. Gap > 30 min means AIS_GAP. Implied speed between fixes > 60 kn means POSITION_JUMP. Crossing into a polygon means ZONE_ENTRY (fired once per
entry, not per fix). Thresholds are constants for v1. A per-zone and per-ship-type config table is a v2 item.

### 3.4 API
Read endpoints are paginated with bounded `limit`. The ingest endpoint uses a bearer token, constant-time compare, and caps the request at 10k records. It returns 422 when
the DQ gate blocks the batch. Every request is logged with a request id.

## 4. Alternatives considered
| Option | Why not (for v1) |
|---|---|
| **AWS Glue ETL jobs** instead of Python on Airflow | Each run is small (MBs). Glue's per-job startup and DPU minimum cost more than they buy. We keep Glue for the **catalog** and Athena. If volumes grow 100×, move `validate` and `detect` to Glue or EMR Spark. The functions are pure, so they port cleanly. |
| **DynamoDB** instead of Postgres | Access is relational: track by vessel and time range, alerts joined to vessels, ad-hoc analyst SQL. PostGIS is available later for spatial queries. |
| **MWAA** (managed Airflow) | Good choice for prod. The repo keeps the DAG portable, so it runs on MWAA or Airflow on EKS unchanged. |
| **Lambda per file** instead of Airflow | Retries, backfills, lineage, and the DQ gate are simpler with a scheduler. Lambda is still the right trigger if we move to event-driven ingestion. |
| **ECS Fargate** instead of EKS | Simpler for one service. EKS was chosen because the program's other services already run on Kubernetes, and the CSI and IRSA patterns are shared. |

## 5. Security
Private EKS endpoint. Isolated DB subnets with no internet route. One customer-managed KMS key for S3, RDS, EKS secrets, and logs. IRSA role per
workload. Secrets are mounted as files from Secrets Manager, never in env or etcd. Pod Security `restricted`. Default-deny NetworkPolicy. Images are signed (Sigstore),
digest-pinned, and verified before prod deploy. See `compliance/control-matrix.md`.

## 6. Operations
SLOs: API availability 99.9% monthly. p95 latency < 300 ms. Data freshness: 95% of partner files loaded within 70 minutes.
Alerts and runbooks: `observability/splunk/savedsearches.conf`, `docs/runbook.md`.

## 7. Rollout and future work
1. Dev environment and synthetic data (this repo).
2. One partner feed in prod behind the DQ gate. Analysts validate detections against known events.
3. Phase 2: Kafka (MSK) topic for streaming AIS. The same `validate` and `detect` functions run in a consumer. Alerts are published to a topic for
   mission-partner systems.
4. Per-zone thresholds, PostGIS, and track fusion.

## 8. Open questions
- Retention requirement for raw partner data (affects Glacier transition and CRR, POA&M-002).
- Whether partners can sign their files, which would let ingest verify provenance.
