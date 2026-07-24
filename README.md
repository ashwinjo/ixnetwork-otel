# IxNetwork RestPy — OpenTelemetry Observability Starter

Full three-pillar OTEL instrumentation for IxNetwork RestPy automation.

## Signal → Backend map

| Pillar  | What it tells you                         | Backend        | Port  |
|---------|-------------------------------------------|----------------|-------|
| Traces  | Which phase was slow, span tree per run   | Jaeger         | 16686 |
| Logs    | What happened, correlated to the trace    | Loki + Grafana | 3000  |
| Metrics | Trends across many runs (loss %, latency) | Prometheus + Grafana | 9090 / 3000 |

## Quick start

### 1. Start the backends
```bash
docker compose up -d
```

Verify everything is up:
- Jaeger UI   → http://localhost:16686
- Prometheus  → http://localhost:9090
- Grafana     → http://localhost:3000  (no login required)

### 2. Install Python dependencies
```bash
pip install -r requirements.txt
```

### 3. Configure IxNetwork targets

Edit `.env` (or export env vars) with your API server / chassis / ports:

```bash
IXNETWORK_API_SERVER=192.168.28.15
IXNETWORK_CHASSIS=192.168.28.5
IXNETWORK_PORT1_CARD=1
IXNETWORK_PORT1_PORT=1
IXNETWORK_PORT2_CARD=1
IXNETWORK_PORT2_PORT=2
```

### 4. Run the BGP NGPF example test
```bash
python tests/bgp_convergence_test.py
```

This runs the OpenIxia-style BGP NGPF back-2-back flow (two topologies, route ads,
traffic item, flow stats) with full OTEL spans / logs / metrics.

### 5. View your telemetry

**Traces** — open Jaeger UI, select service `ixnetwork-restpy`, click Find Traces.
You will see the full span tree (`bgp_ngpf_test` → connect / ports / topology /
protocols / traffic / stats / cleanup) with every RestPy HTTP call nested under its phase.

**Logs** — open Grafana → Explore → select Loki data source.
Query: `{service_name="ixnetwork-restpy"}` — every log line from the run.
Each line carries `trace_id` and `span_id` — click them to jump to the Jaeger trace.

**Metrics** — open Grafana → Explore → select Prometheus data source.
Useful queries:
```promql
# Test run count over time
rate(ixnetwork_test_runs_total[5m])

# p95 phase latency
histogram_quantile(0.95,
  rate(ixnetwork_phase_duration_seconds_bucket[5m])
)

# Current traffic loss
ixnetwork_traffic_loss_percent
```

## Project structure

```
ixnetwork-otel/
├── .env                        # OTEL endpoint / resource defaults (dotenv)
├── otel_setup.py               # init_telemetry() — wires all three pillars
├── ixnetwork_instruments.py    # all metric instrument definitions
├── requirements.txt
├── docker-compose.yml          # direct push: app → Jaeger / Loki / Prometheus
├── config/
│   ├── loki-config.yaml        # Loki OTLP ingestion config
│   ├── prometheus.yml          # Prometheus scrape config
│   └── grafana-datasources.yaml # auto-provisions Jaeger + Loki + Prometheus
├── tests/
│   └── bgp_convergence_test.py # BGP NGPF back-2-back test + all three pillars
└── with-collector/             # same workflow via OTEL Collector (see README there)
```

### Collector variant

To demo the same test with an OpenTelemetry Collector in the middle
(`app → Collector → backends`), see [`with-collector/`](with-collector/).
Stop this stack first (`docker compose down`) — UI/OTLP ports overlap.

## IxNetwork environment variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `IXNETWORK_API_SERVER` | `192.168.28.15` | RestPy API server IP |
| `IXNETWORK_CHASSIS` | `192.168.28.5` | Chassis IP for port mapping |
| `IXNETWORK_USERNAME` / `IXNETWORK_PASSWORD` | `admin` / `admin` | Linux / connection-manager auth |
| `IXNETWORK_FORCE_OWNERSHIP` | `true` | Take ports if owned by another user |
| `IXNETWORK_DEBUG_MODE` | `false` | Leave session alive after the run |
| `IXNETWORK_TRAFFIC_DURATION` | `10` | Seconds to run traffic before collecting stats |
| `IXNETWORK_LOSS_THRESHOLD` | `0.0` | Fail the test if loss % exceeds this |
| `IXNETWORK_PORT1_CARD` / `PORT` | `1` / `1` | First port (card, port) |
| `IXNETWORK_PORT2_CARD` / `PORT` | `1` / `2` | Second port (card, port) |


## Writing your own test

```python
from otel_setup import init_telemetry
from ixnetwork_instruments import test_runs_total, phase_duration, traffic_loss_percent

tracer, meter, log = init_telemetry("my-test")

with tracer.start_as_current_span("my_test"):
    log.info("Test started")
    test_runs_total.add(1, {"chassis": "10.x.x.x"})

    with tracer.start_as_current_span("my_phase"):
        log.info("Doing something")
        # ... your RestPy calls here ...
```

That is all you need. Auto-instrumentation handles the HTTP spans.
`otel_setup.py` handles the wiring. You write test logic.

## Environment variables

Defaults live in `.env` and are loaded automatically by `otel_setup.py` via `python-dotenv`.
They match the ports published by `docker-compose.yml` (app → backends directly, no Collector):

| Variable | Default | Compose service |
|----------|---------|-----------------|
| `OTEL_TRACE_ENDPOINT` | `localhost:4317` | Jaeger OTLP gRPC |
| `OTEL_LOG_ENDPOINT` | `localhost:3100` | Loki OTLP |
| `OTEL_METRICS_PORT` | `8000` | Host scrape target (Prometheus pulls this; not a compose publish port) |
| `SERVICE_VERSION` | `0.1.0` | Resource attribute |
| `DEPLOYMENT_ENV` | `dev` | Resource attribute |

```bash
# .env
OTEL_TRACE_ENDPOINT=localhost:4317
OTEL_LOG_ENDPOINT=localhost:3100
OTEL_METRICS_PORT=8000
SERVICE_VERSION=0.1.0
DEPLOYMENT_ENV=dev
```

UI ports (`16686` Jaeger, `9090` Prometheus, `3000` Grafana) are for browsers only — they do not belong in `.env`.

Shell `export` still works and takes precedence over `.env` values.

## Trace → Log correlation in Grafana

The `grafana-datasources.yaml` pre-configures this link for you.
In Jaeger, click any span → "Logs for this span" → opens Loki filtered to that exact `trace_id`.
Works because OTEL injects `trace_id` + `span_id` into every log record emitted
inside an active span — no manual work required.
