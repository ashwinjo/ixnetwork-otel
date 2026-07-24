"""
otel_setup.py
-------------
Initializes all three OTEL pillars for IxNetwork RestPy automation:
  - Traces  → Jaeger   (via OTLP gRPC :4317)
  - Logs    → Loki     (via OTLP HTTP :3100/otlp/v1/logs)
  - Metrics → Prometheus (scraped from this app at :8000)

Usage:
    from otel_setup import init_telemetry
    tracer, meter, log = init_telemetry("my-test-service")
"""

import logging
import os

from dotenv import load_dotenv

load_dotenv()  # load .env from project root into os.environ

# --- OTEL core ---
from opentelemetry import trace, metrics
from opentelemetry.sdk.resources import Resource

# --- Traces ---
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter

# --- Logs ---
# Loki accepts OTLP over HTTP only (not gRPC) at /otlp/v1/logs.
from opentelemetry._logs import set_logger_provider
from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter


# --- Metrics ---
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.exporter.prometheus import PrometheusMetricReader
from prometheus_client import start_http_server

# --- Auto-instrumentation: captures every RestPy HTTP call as a span ---
from opentelemetry.instrumentation.requests import RequestsInstrumentor


def init_telemetry(service_name: str = "ixnetwork-restpy"):
    """
    Call once at the top of your test script.
    Returns (tracer, meter, logger) — all pre-wired to their backends.

    Backend endpoints are read from environment variables (via .env / dotenv).
    Defaults match docker-compose (direct to Jaeger + Loki, no Collector):

        OTEL_TRACE_ENDPOINT   default: localhost:4317   (Jaeger OTLP)
        OTEL_LOG_ENDPOINT     default: http://localhost:3100/otlp/v1/logs  (Loki OTLP HTTP)

        OTEL_METRICS_PORT     default: 8000             (Prometheus scrape port)
        SERVICE_VERSION       default: 0.1.0
        DEPLOYMENT_ENV        default: dev
    """

    # ------------------------------------------------------------------ #
    # Shared resource — identifies this service in every backend UI       #
    # ------------------------------------------------------------------ #
    resource = Resource.create({
        "service.name": service_name,
        "service.version": os.getenv("SERVICE_VERSION", "0.1.0"),
        "deployment.environment": os.getenv("DEPLOYMENT_ENV", "dev"),
    })

    # ------------------------------------------------------------------ #
    # PILLAR 1 — TRACES → Jaeger                                          #
    # ------------------------------------------------------------------ #
    trace_endpoint = os.getenv("OTEL_TRACE_ENDPOINT", "localhost:4317")

    tracer_provider = TracerProvider(resource=resource)
    tracer_provider.add_span_processor(
        BatchSpanProcessor(
            OTLPSpanExporter(endpoint=trace_endpoint, insecure=True)
        )
    )
    trace.set_tracer_provider(tracer_provider)

    # Auto-instrument the `requests` library:
    # Every HTTP call RestPy makes becomes a child span automatically.
    RequestsInstrumentor().instrument()

    # ------------------------------------------------------------------ #
    # PILLAR 2 — LOGS → Loki (via OTLP HTTP)                              #
    # ------------------------------------------------------------------ #
    log_endpoint = os.getenv(
        "OTEL_LOG_ENDPOINT",
        "http://localhost:3100/otlp/v1/logs",
    )

    logger_provider = LoggerProvider(resource=resource)
    logger_provider.add_log_record_processor(
        BatchLogRecordProcessor(
            OTLPLogExporter(endpoint=log_endpoint)
        )
    )

    set_logger_provider(logger_provider)

    # Bridge: attach OTEL handler to Python's root logger.
    # Your existing log.info() / log.error() calls are unchanged.
    # OTEL automatically injects trace_id + span_id into every record
    # emitted inside an active span — enabling Grafana trace→log correlation.
    otel_handler = LoggingHandler(
        level=logging.DEBUG,
        logger_provider=logger_provider
    )
    logging.basicConfig(
        level=logging.DEBUG,
        format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
        handlers=[
            logging.StreamHandler(),   # still prints to console
            otel_handler,              # AND ships to Loki
        ]
    )

    # ------------------------------------------------------------------ #
    # PILLAR 3 — METRICS → Prometheus                                     #
    # ------------------------------------------------------------------ #
    metrics_port = int(os.getenv("OTEL_METRICS_PORT", "8000"))

    # Start the scrape endpoint — Prometheus polls this for metric values.
    start_http_server(port=metrics_port)

    reader = PrometheusMetricReader()
    meter_provider = MeterProvider(resource=resource, metric_readers=[reader])
    metrics.set_meter_provider(meter_provider)

    # ------------------------------------------------------------------ #
    # Return all three handles                                            #
    # ------------------------------------------------------------------ #
    tracer = trace.get_tracer(service_name)
    meter  = metrics.get_meter(service_name)
    logger = logging.getLogger(service_name)

    logger.info(
        "OTEL initialised",
        extra={
            "trace_endpoint": trace_endpoint,
            "log_endpoint": log_endpoint,
            "metrics_port": metrics_port,
        }
    )

    return tracer, meter, logger
