"""Telemetry for simulated services: JSON logs (stdout + OTLP to the collector → Loki), OTLP traces
(→ Tempo), Prometheus metrics on /metrics."""

import json
import logging
import os
import sys
from datetime import UTC, datetime

from prometheus_client import Counter, Gauge, Histogram

SERVICE = os.environ.get("SERVICE_NAME", "unknown")
OTLP = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")

REQUESTS = Counter("http_requests_total", "HTTP requests", ["service", "route", "status"])
LATENCY = Histogram(
    "http_request_duration_seconds",
    "HTTP latency",
    ["service", "route"],
    buckets=(0.025, 0.05, 0.1, 0.25, 0.5, 1, 2, 4, 8, 16),
)
POOL_IN_USE = Gauge("sim_db_pool_in_use", "DB pool connections in use", ["service"])
POOL_MAX = Gauge("sim_db_pool_max", "DB pool size", ["service"])
POOL_WAITING = Gauge("sim_db_pool_waiting", "Requests waiting for a DB connection", ["service"])
REDIS_UP = Gauge("sim_redis_up", "Redis reachable (1/0)", ["service"])
LEAK = Gauge("sim_memory_retained_bytes", "Memory retained by the service", ["service"])
DISK = Gauge("sim_disk_used_ratio", "Share of the data volume in use", ["service"])
AUTH_FAIL = Counter("sim_auth_failures_total", "Failed authentications", ["service", "client_ip"])
CLIENT_REQ = Counter("sim_client_requests_total", "Requests by client address", ["service", "client_ip"])
INFO = Gauge("sim_service_info", "Running version", ["service", "version"])


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname.lower(),
            "service": SERVICE,
            "msg": record.getMessage(),
        }
        for key in ("trace_id", "route", "status", "client_ip", "version"):
            if hasattr(record, key):
                out[key] = getattr(record, key)
        return json.dumps(out)


def setup() -> logging.Logger:
    root = logging.getLogger()
    root.handlers[:] = []
    stdout = logging.StreamHandler(sys.stdout)
    stdout.setFormatter(JsonFormatter())
    root.addHandler(stdout)
    root.setLevel(logging.INFO)
    logging.getLogger("uvicorn.access").disabled = True
    logging.getLogger("httpx").setLevel(logging.WARNING)  # the 2-second controller poll is not news
    if OTLP:
        from opentelemetry import trace
        from opentelemetry._logs import set_logger_provider
        from opentelemetry.exporter.otlp.proto.grpc._log_exporter import OTLPLogExporter
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
        from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        resource = Resource.create({"service.name": SERVICE, "deployment.environment": "simulation"})
        tp = TracerProvider(resource=resource)
        tp.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=OTLP, insecure=True)))
        trace.set_tracer_provider(tp)
        lp = LoggerProvider(resource=resource)
        lp.add_log_record_processor(BatchLogRecordProcessor(OTLPLogExporter(endpoint=OTLP, insecure=True)))
        set_logger_provider(lp)
        root.addHandler(LoggingHandler(level=logging.INFO, logger_provider=lp))
    return logging.getLogger(SERVICE)
