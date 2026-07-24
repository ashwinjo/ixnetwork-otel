"""
ixnetwork_instruments.py
------------------------
Defines all Prometheus/OTEL metric instruments for IxNetwork test automation.
Import this module after calling init_telemetry() — the meter is already set.

Keeping instrument definitions in one file means:
  - No duplicate instrument name errors across test files
  - One place to add/change metric labels (attributes)
  - Easy to document what each metric means for your SE team
"""

from opentelemetry import metrics

meter = metrics.get_meter("ixnetwork-restpy")

# ------------------------------------------------------------------ #
# Counters — monotonically increasing                                 #
# ------------------------------------------------------------------ #

test_runs_total = meter.create_counter(
    name="ixnetwork_test_runs_total",
    description="Total number of test runs executed",
    unit="1",
)
# Usage: test_runs_total.add(1, {"chassis": "10.x.x.x", "test": "bgp_convergence"})

protocol_starts_total = meter.create_counter(
    name="ixnetwork_protocol_starts_total",
    description="Number of times StartAllProtocols was called",
    unit="1",
)

test_failures_total = meter.create_counter(
    name="ixnetwork_test_failures_total",
    description="Number of test runs that ended with an error or loss > threshold",
    unit="1",
)

# ------------------------------------------------------------------ #
# Histograms — latency distributions per phase                        #
# ------------------------------------------------------------------ #

phase_duration = meter.create_histogram(
    name="ixnetwork_phase_duration_seconds",
    description="Duration of each test phase in seconds. Use p95/p99 in Grafana.",
    unit="s",
)
# Usage: phase_duration.record(elapsed, {"phase": "start_protocols", "chassis": "10.x.x.x"})
# Grafana query: histogram_quantile(0.95, rate(ixnetwork_phase_duration_seconds_bucket[5m]))

api_call_duration = meter.create_histogram(
    name="ixnetwork_api_call_duration_seconds",
    description="Duration of individual IxNetwork REST API calls",
    unit="s",
)

# ------------------------------------------------------------------ #
# Gauges — current value, reported at scrape time                     #
# ------------------------------------------------------------------ #

traffic_loss_percent = meter.create_gauge(
    name="ixnetwork_traffic_loss_percent",
    description="Current traffic loss percentage from the last stats collection",
    unit="%",
)
# Usage: traffic_loss_percent.set(loss, {"chassis": "10.x.x.x", "traffic_item": "Flow1"})

active_sessions = meter.create_gauge(
    name="ixnetwork_active_sessions",
    description="Number of currently active IxNetwork sessions",
    unit="1",
)

bgp_sessions_up = meter.create_gauge(
    name="ixnetwork_bgp_sessions_up",
    description="Number of BGP sessions currently in ESTABLISHED state",
    unit="1",
)
