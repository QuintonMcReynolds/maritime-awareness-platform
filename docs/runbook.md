# Runbook: MDA platform

On-call first steps for each Splunk alert. Every step is read-only unless marked **(change)**.

## Alert: Data quality gate failed
1. Splunk: `index=mda event=dq_gate_failed` gives the `batch_id` and `reject_rate`.
2. Find the top reasons: `index=mda event=etl_batch batch_id=<id> | table reject_reasons*`.
3. Pull the file: `aws s3 cp s3://<raw>/ais/landing/<key> .` and spot-check a few rejected lines.
4. Decide:
   - **Partner-side defect** (e.g. all MMSIs truncated): leave the file in landing and notify the partner POC. Nothing loads, by design.
   - **Rule is wrong** (e.g. a legitimate new MID range): fix the rule in a PR with a test. After merge, clear the failed task in Airflow **(change)**.
   - **One-off, acceptable** (approved by the data owner): rerun with `DQ_MAX_REJECT_RATE` raised for that run only **(change)**. Record the approval in the ticket.

## Alert: API 5xx rate above 2%
1. `kubectl -n mda get pods` and `kubectl -n mda describe deploy mda-api`. Look for CrashLoop or OOMKilled.
2. Splunk: `index=mda event=http_request status>=500 | stats count BY path` and look at the `exc` field.
3. Check `/readyz`. If it shows *database unavailable*, check RDS events and the connection count in Performance Insights.
4. If a deploy in the last hour caused it, roll back: `kubectl -n mda rollout undo deploy/mda-api` **(change)**.

## Alert: Repeated ingest auth failures
1. Identify the `client` IP. Is it inside the VPC? Cross-check the VPC flow logs.
2. If it's not a known producer, rotate the ingest token **(change)**:
   `aws secretsmanager put-secret-value --secret-id <arn> --secret-string '{"ingest_token":"...","database_url":"..."}'`,
   then `kubectl -n mda rollout restart deploy/mda-api` so the CSI driver remounts it. Notify the legitimate producers.
3. Open a security incident if the source is unexplained.

## Restore the database to a point in time
1. `aws rds restore-db-instance-to-point-in-time --source-db-instance-identifier <id> --target-db-instance-identifier mda-restore-<date> --restore-time <UTC>` **(change)**
2. Validate row counts against `quality_runs` for the window, then update `database_url` in the secret and restart the API.
3. Record the actual RTO in the DR log.

## Routine
- Weekly: review Dependabot PRs and the Trivy results on `main`.
- Monthly: restore drill (above), access review of EKS access entries and IAM roles, and POA&M review.
