# IxNetwork RestPy OTEL — with Collector

Same BGP NGPF workflow as the root demo, but the app talks **only** to the
OpenTelemetry Collector. The Collector fans signals out to backends.

```
Python app
    │  OTLP gRPC :4317
    ▼
OTEL Collector
    ├── traces  → Jaeger      (UI :16686)
    ├── logs    → Loki        (via Grafana :3000)
    └── metrics → :8889  ←── Prometheus scrapes  (UI :9090 / Grafana :3000)
```

## Why use a Collector?

| Direct push (root) | With Collector (this folder) |
|--------------------|------------------------------|
| App knows Jaeger + Loki + scrape port | App knows one OTLP endpoint |
| Swap a backend → change app config | Swap a backend → change Collector config only |
| Metrics via Prometheus scrape of the app | App pushes metrics; Prometheus scrapes Collector |

## Quick start

### 1. Stop the root (direct-push) stack if it is running
UI and OTLP ports overlap (`4317`, `3000`, `9090`, …):

```bash
cd .. && docker compose down
```

### 2. Start this stack
```bash
cd with-collector
docker compose up -d
```

Verify:
- Jaeger UI   → http://localhost:16686
- Prometheus  → http://localhost:9090  (target `otel-collector` should be UP)
- Grafana     → http://localhost:3000
- Collector metrics → http://localhost:8889/metrics

### 3. Install deps (same venv as root is fine)
```bash
pip install -r requirements.txt
```

IxNetwork targets are loaded from `../.env` when not set here.
Override in `with-collector/.env` if needed.

### 4. Run the test
```bash
python tests/bgp_convergence_test.py
```

### 5. View telemetry (same UIs / queries as root)

**Traces** — Jaeger → service `ixnetwork-restpy`  
Look for resource attribute `deployment.environment=collector` (or `telemetry.pipeline=collector`).

**Logs** — Grafana → Loki → `{service_name="ixnetwork-restpy"}`

**Metrics** — Grafana / Prometheus:
```promql
rate(ixnetwork_test_runs_total[5m])
ixnetwork_traffic_loss_percent
histogram_quantile(0.95, rate(ixnetwork_phase_duration_seconds_bucket[5m]))
```

## Project structure

```
with-collector/
├── .env                              # OTEL → Collector; IxNetwork from parent .env
├── otel_setup.py                     # all three pillars via OTLP gRPC → Collector
├── ixnetwork_instruments.py
├── requirements.txt
├── docker-compose.yml
├── config/
│   ├── otel-collector-config.yaml    # receive OTLP → export to backends
│   ├── loki-config.yaml
│   ├── prometheus.yml                # scrapes otel-collector:8889
│   └── grafana-datasources.yaml
└── tests/
    └── bgp_convergence_test.py
```

## Environment variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `localhost:4317` | Collector OTLP gRPC |
| `OTEL_METRIC_EXPORT_INTERVAL_MS` | `5000` | App → Collector metric push interval |
| `SERVICE_VERSION` | `0.1.0` | Resource attribute |
| `DEPLOYMENT_ENV` | `collector` | Distinguishes runs from the direct-push demo |

IxNetwork variables (`IXNETWORK_*`) match the root README; unset keys fall through to `../.env`.
