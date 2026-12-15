# Plan of Action and Milestones (POA&M)

Findings that are deliberately not fixed yet. Each one has a reason, a compensating control, and a target. Each is suppressed in the
scanner only with a comment pointing here, so an assessor can trace every skip.

| ID | Finding (scanner rule) | Risk | Compensating control | Target |
|---|---|---|---|---|
| POA&M-001 | Ingest token in Secrets Manager has no automatic rotation (CKV2_AWS_57) | Low | The token is only used inside the VPC. Every ingest call is logged with request id and client (AU-2) and alerted on in Splunk. Rotation is manual and documented in the runbook. | Add a rotation Lambda + dual-token acceptance window, next release |
| POA&M-002 | S3 buckets have no cross-region replication (CKV_AWS_144) | Low | Raw data is re-obtainable from the source feed. Versioning is on, and the RDS copy has automated backups (35 days in prod). | CRR to a second region when the DR RTO is defined |
| ACCEPTED-01 | Access-log bucket uses SSE-S3, not KMS (CKV_AWS_145) | None | AWS does not support SSE-KMS as a server access logging target | Not applicable |
| ACCEPTED-02 | Registry modules pinned by semver, not commit hash (CKV_TF_1) | Low | Exact versions locked in `.terraform.lock.hcl`. Dependabot PRs are reviewed. | Review quarterly |
| ACCEPTED-03 | Dev RDS is single-AZ without deletion protection (CKV_AWS_157, CKV_AWS_293) | None for prod | Both are environment inputs. `envs/prod` sets `db_multi_az = true` and `deletion_protection = true`. | Not applicable |
| ACCEPTED-04 | Base manifest image uses a tag, not a digest (CKV_K8S_43) | Low | The release workflow pins the image digest in the overlay at promotion, so prod never deploys a mutable tag | Not applicable |
