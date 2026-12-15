# Splunk integration

**Path:** the app writes JSON to stdout. The Splunk OpenTelemetry Collector for Kubernetes (Helm chart `splunk-otel-collector`)
tails container logs and forwards them to Splunk HEC. The app never holds a Splunk token.

```bash
helm repo add splunk-otel-collector-chart https://signalfx.github.io/splunk-otel-collector-chart
helm install splunk-otel splunk-otel-collector-chart/splunk-otel-collector -n observability --create-namespace \
  -f observability/splunk/otel-values.yaml --set splunkPlatform.token="$HEC_TOKEN"   # token from Secrets Manager in CI
```

Files:

- `otel-values.yaml`: collector config. It sends only the `mda` namespace to index `mda` with sourcetype `mda:json`.
- `props.conf`: JSON field extraction and timestamp parsing for `mda:json`.
- `savedsearches.conf`: alerts for brute-force tokens, data-quality gate failures, 5xx spikes, and restricted-zone entries.
- `mda_overview.xml`: Simple XML dashboard (request volume, latency p95, DQ reject rate, alerts by kind).
