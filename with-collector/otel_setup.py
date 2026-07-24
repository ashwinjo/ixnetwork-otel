"""
otel_setup.py  (with-collector variant)
---------------------------------------
Same three pillars as the root demo, but the app talks ONLY to the
OpenTelemetry Collector. The Collector fans out to backends:

  App  →  Collector (:4317 gRPC)
             ├── Traces  → Jaeger
             ├── Logs    → Loki
             └── Metrics → Prometheus (via Collector :8889 scrape)

Usage:
    from otel_setup import init_telemetry
    tracer, meter, log = init_telemetry("ixnetwork-restpy")
"""

import logging
import os
from pathlib import Path

from dotenv import load_dotenv

_HERE = Path(__file__).resolve().parent
# Local OTEL_* first, then parent .env for IxNetwork_* (does not override).
load_dotenv(_HERE / ".env")
load_dotenv(_HERE.parent / ".env", override=False)

from opentelemetry import trace, metrics
from opentelemetry.sdk.resources import Resource

from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter

from opentelemetry._logs import set_logger_provider
from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
from opentelemetry.exporter.otlp.proto.grpc._log_exporter import OTLPLogExporter

from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter

from opentelemetry.instrumentation.requests import RequestsInstrumentor


def init_telemetry(service_name: str = "ixnetwork-restpy"):
    """
    Call once at the top of your test script.
    Returns (tracer, meter, logger) — all pre-wired to the Collector.

    Env vars (via with-collector/.env):

        OTEL_EXPORTER_OTLP_ENDPOINT   default: localhost:4317  (Collector gRPC)
        OTEL_METRIC_EXPORT_INTERVAL_MS default: 5000
        SERVICE_VERSION               default: 0.1.0
        DEPLOYMENT_ENV                default: collector
    """

    resource = Resource.create({
        "service.name": service_name,
        "service.version": os.getenv("SERVICE_VERSION", "0.1.0"),
        "deployment.environment": os.getenv("DEPLOYMENT_ENV", "collector"),
        "telemetry.pipeline": "collector",
    })

    # Single Collector OTLP gRPC endpoint for all three pillars
    otlp_endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "localhost:4317")
    export_interval_ms = int(os.getenv("OTEL_METRIC_EXPORT_INTERVAL_MS", "5000"))

    # ------------------------------------------------------------------ #
    # PILLAR 1 — TRACES → Collector → Jaeger                               #
    # ------------------------------------------------------------------ #
    tracer_provider = TracerProvider(resource=resource)
    tracer_provider.add_span_processor(
        BatchSpanProcessor(
            OTLPSpanExporter(endpoint=otlp_endpoint, insecure=True)
        )
    )
    trace.set_tracer_provider(tracer_provider)
    RequestsInstrumentor().instrument()

    # ------------------------------------------------------------------ #
    # PILLAR 2 — LOGS → Collector → Loki                                   #
    # ------------------------------------------------------------------ #
    logger_provider = LoggerProvider(resource=resource)
    logger_provider.add_log_record_processor(
        BatchLogRecordProcessor(
            OTLPLogExporter(endpoint=otlp_endpoint, insecure=True)
        )
    )
    set_logger_provider(logger_provider)

    otel_handler = LoggingHandler(
        level=logging.DEBUG,
        logger_provider=logger_provider,
    )
    logging.basicConfig(
        level=logging.DEBUG,
        format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
        handlers=[
            logging.StreamHandler(),
            otel_handler,
        ],
    )

    # ------------------------------------------------------------------ #
    # PILLAR 3 — METRICS → Collector → Prometheus scrape                   #
    # Push via OTLP; Collector's prometheus exporter is scraped.           #
    # ------------------------------------------------------------------ #
    metric_reader = PeriodicExportingMetricReader(
        OTLPMetricExporter(endpoint=otlp_endpoint, insecure=True),
        export_interval_millis=export_interval_ms,
    )
    meter_provider = MeterProvider(resource=resource, metric_readers=[metric_reader])
    metrics.set_meter_provider(meter_provider)

    tracer = trace.get_tracer(service_name)
    meter = metrics.get_meter(service_name)
    logger = logging.getLogger(service_name)

    logger.info(
        "OTEL initialised (via Collector)",
        extra={
            "otlp_endpoint": otlp_endpoint,
            "metric_export_interval_ms": export_interval_ms,
        },
    )

    return tracer, meter, logger
