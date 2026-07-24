"""
ixnetwork_instruments.py
------------------------
Same metric instruments as the root demo.
Import after calling init_telemetry() — the meter is already set.
"""

from opentelemetry import metrics

meter = metrics.get_meter("ixnetwork-restpy")

test_runs_total = meter.create_counter(
    name="ixnetwork_test_runs_total",
    description="Total number of test runs executed",
    unit="1",
)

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

phase_duration = meter.create_histogram(
    name="ixnetwork_phase_duration_seconds",
    description="Duration of each test phase in seconds. Use p95/p99 in Grafana.",
    unit="s",
)

api_call_duration = meter.create_histogram(
    name="ixnetwork_api_call_duration_seconds",
    description="Duration of individual IxNetwork REST API calls",
    unit="s",
)

traffic_loss_percent = meter.create_gauge(
    name="ixnetwork_traffic_loss_percent",
    description="Current traffic loss percentage from the last stats collection",
    unit="%",
)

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
