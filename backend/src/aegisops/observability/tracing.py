"""OpenTelemetry traces of the AegisOps API, exported to the collector (→ Tempo) when
AEGISOPS_OTEL_ENDPOINT is set (e.g. http://127.0.0.1:4319)."""

import os

from fastapi import FastAPI


def setup(app: FastAPI) -> bool:
    endpoint = os.environ.get("AEGISOPS_OTEL_ENDPOINT")
    if not endpoint:
        return False
    from opentelemetry import trace  # noqa: PLC0415
    from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter  # noqa: PLC0415
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor  # noqa: PLC0415
    from opentelemetry.sdk.resources import Resource  # noqa: PLC0415
    from opentelemetry.sdk.trace import TracerProvider  # noqa: PLC0415
    from opentelemetry.sdk.trace.export import BatchSpanProcessor  # noqa: PLC0415

    provider = TracerProvider(resource=Resource.create({"service.name": "aegisops-api"}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint, insecure=True)))
    trace.set_tracer_provider(provider)
    FastAPIInstrumentor.instrument_app(app, excluded_urls="metrics,health")
    return True
