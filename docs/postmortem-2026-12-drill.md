# Post-incident review: DQ gate blocked a partner feed for 3 hours (game-day drill)

*A blameless review of a planned failure-injection exercise in dev. It is written in the format used for real incidents.*

## Summary
We injected a partner file with timestamps in local time without an offset, and 6% of rows were marked future-dated. The DQ gate blocked
the batch as designed, and Splunk raised the alert in 6 minutes. Time-to-diagnose was 2 h 40 m, because the reject reason
`timestamp_future` did not make the time-zone cause obvious.

## Timeline (UTC)
| Time | Event |
|---|---|
| 14:00 | Injected file lands in `ais/landing/` |
| 14:04 | `ais_ingest.etl` fails: reject rate 6.1% > 5% |
| 14:10 | Splunk alert *Data quality gate failed* pages on-call |
| 14:25 | On-call runs runbook steps 1–3. Top reason: `timestamp_future` |
| 16:44 | Root cause found: naive timestamps 5 h ahead of UTC are treated as UTC |
| 16:50 | Partner (simulated) re-sends with offsets. The batch loads clean. |

## What went well
- Nothing partial was loaded. Idempotent keys meant the re-sent file simply loaded.
- The alert, runbook, and evidence trail worked without improvisation.

## What we'll change
| Action | Owner | Status |
|---|---|---|
| Add a rule-level hint to the DQ log: share of rejects within ±14 h of now (suggests a time-zone issue) | data eng | open |
| Require ISO-8601 with offset in the partner interface agreement | program | open |
| Add a runbook entry: "timestamp_future spike means check the time zone first" | on-call | done |
