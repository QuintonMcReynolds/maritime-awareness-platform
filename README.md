# Maritime Domain Awareness platform

[![ci](https://github.com/QuintonMcReynolds/maritime-awareness-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/QuintonMcReynolds/maritime-awareness-platform/actions/workflows/ci.yml)

This platform ingests AIS vessel-position feeds and blocks bad data with an auditable quality gate. It detects suspicious behavior (transponders going
dark, spoofed positions, restricted-zone entries) and serves the results through a REST API and a React dashboard. It is built to run on
**AWS EKS + RDS PostgreSQL** with **DevSecOps CI**, **Terraform/Ansible**, **Splunk** monitoring, and **NIST SP 800-53** evidence
generated on every build. All data is synthetic.

![Dashboard](docs/img/dashboard.png)

## Architecture

```mermaid
flowchart LR
  P[Partner AIS drops] --> S3L[(S3 raw<br/>landing/)]
  S3L -- EventBridge --> AF[Airflow DAG<br/>ais_ingest]
  AF -- "extract → validate → detect → load<br/>DQ gate (reject rate ≤ 5%)" --> RDS[(RDS PostgreSQL 16<br/>Multi-AZ in prod)]
  AF -- archive --> S3A[(S3 raw<br/>archive/)] --> GL[Glue crawler + Catalog] --> ATH[Athena]
  subgraph EKS["EKS (private endpoint)"]
    API[mda-api<br/>FastAPI · HPA 2–10 · IRSA]
  end
  RDS --> API --> UI[React dashboard] & DS[Downstream REST consumers]
  SM[Secrets Manager] -. CSI file mount .-> API
  KMS[KMS CMK] -. encrypts .-> S3L & RDS & EKS
  API -- JSON stdout --> OT[Splunk OTel Collector] --> SPL[Splunk<br/>alerts + dashboards]
```

Design rationale and the alternatives considered (Glue ETL, DynamoDB, MWAA, Lambda, ECS) are in **[RFC-001](docs/rfc-001-architecture.md)**.

## Map to the role

| Requirement | Where it's shown |
|---|---|
| Python with modern engineering practice | `mda/`. Typed, pure functions for rules and detections. 29 tests including Postgres integration. Ruff with security rules. |
| Distributed systems on AWS | `infra/`: VPC across 3 AZs, EKS, RDS Multi-AZ, S3, Glue, KMS, Secrets Manager, IRSA, EventBridge |
| Docker and Kubernetes | Multi-stage non-root `Dockerfile`. Kustomize base plus dev/prod overlays with HPA, PDB, NetworkPolicy, Pod Security `restricted`, and CSI secrets. |
| DevSecOps and CI/CD | `.github/workflows/ci.yml` runs lint, tests, bandit, pip-audit, npm audit, Trivy, SBOM, Checkov, gitleaks, and the evidence bundle. `release.yml` handles cosign signing, digest pinning, and manual prod approval. |
| REST APIs and data pipelines (ETL, Airflow) | `mda/api/main.py` and `mda/pipeline/`. `dags/ais_ingest.py` uses dynamic task mapping and a DQ gate. |
| PostgreSQL, migrations, data quality | `mda/db.py`. Idempotent loads with natural keys. Ten named DQ rules with per-batch metrics. |
| Linux and IaC (Terraform, Ansible) | Reusable modules (`kms`, `network`, `data-platform`, `eks-cluster`) promoted dev → prod. `ansible/` hardens hosts. |
| React, JavaScript, HTML/CSS | `web/`: Vite and React with a CSP meta tag. Vitest. |
| Docs, RFCs, runbooks, incident response | `docs/rfc-001-architecture.md`, `docs/runbook.md`, `docs/postmortem-2026-12-drill.md` |
| NIST 800-53 / audit-ready evidence | `compliance/control-matrix.md` (29 controls), `compliance/poam.md`, CI artifact `compliance-evidence-<sha>` |
| Splunk onboarding, parsing, dashboards, alerting | `observability/splunk/` (OTel values, props.conf, saved searches, dashboard XML) |

## Run it locally

```bash
pip install -e ".[dev]"
pytest -q                                   # unit tests (Postgres tests run when TEST_DATABASE_URL is set)

cp .env.example .env                        # set two random values
docker compose up --build                   # Postgres + API + seed job
open http://localhost:8080/docs             # OpenAPI

cd web && npm ci && npm run dev             # dashboard at http://localhost:5173 (proxies /v1 to the API)
```

## How the data quality gate works

Every record is checked by ten named rules: MMSI format and MID range, timestamp parse and not-in-future, numeric parse, coordinate range,
null island, SOG ≤ 102.2 kn, COG < 360, and duplicates. Rejects are counted **by rule** per batch, stored in `quality_runs`, logged to
Splunk, and shown on the dashboard. If a batch's reject rate exceeds the threshold, the Airflow task fails, the file stays in
`landing/`, and Splunk alerts. Nothing loads partially. Loads are idempotent on `(mmsi, ts)`, so retries and replays are safe.

## Repository map

```
mda/               Python package: API, ETL, quality rules, detections, logging, config
dags/              Airflow DAG
tests/             pytest (SQLite unit + Postgres integration)
web/               React dashboard
deploy/k8s/        Kustomize base + overlays
infra/             Terraform modules + envs/dev, envs/prod
ansible/           Host hardening role
observability/     Splunk configs
compliance/        NIST 800-53 matrix, POA&M, evidence builder
docs/              RFC, runbook, post-incident review
```
