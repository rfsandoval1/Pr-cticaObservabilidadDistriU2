import asyncio
import json
import logging
import os
import time
from datetime import datetime, timezone
from fastapi import FastAPI, HTTPException, Request
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

SERVICE_NAME = os.getenv("OTEL_SERVICE_NAME", "servicio-inventario")
OTLP_ENDPOINT = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://jaeger:4317")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        span = trace.get_current_span()
        ctx = span.get_span_context() if span else None
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "service": SERVICE_NAME,
            "message": record.getMessage(),
            "trace_id": format(ctx.trace_id, "032x") if ctx and ctx.is_valid else None,
            "span_id": format(ctx.span_id, "016x") if ctx and ctx.is_valid else None,
        }
        if hasattr(record, "extra_data") and isinstance(record.extra_data, dict):
            payload.update(record.extra_data)
        return json.dumps(payload, ensure_ascii=False)


logger = logging.getLogger(SERVICE_NAME)
logger.setLevel(logging.INFO)
logger.handlers.clear()
handler = logging.StreamHandler()
handler.setFormatter(JsonFormatter())
logger.addHandler(handler)
logger.propagate = False

resource = Resource.create({"service.name": SERVICE_NAME})
provider = TracerProvider(resource=resource)
provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=OTLP_ENDPOINT, insecure=True)))
trace.set_tracer_provider(provider)
tracer = trace.get_tracer(SERVICE_NAME)

app = FastAPI(title="Servicio de Inventario")
FastAPIInstrumentor.instrument_app(app)


@app.get("/health")
def health():
    return {"status": "ok", "service": SERVICE_NAME}


@app.post("/reservar")
async def reservar_stock(item: str, cantidad: int, escenario: str, request: Request):
    inicio = time.perf_counter()
    correlation_id = request.headers.get("X-Correlation-ID", "sin-id")

    with tracer.start_as_current_span("validar_y_reservar_stock") as span:
        span.set_attribute("item.sku", item)
        span.set_attribute("item.cantidad", cantidad)
        span.set_attribute("sim.escenario", escenario)
        span.set_attribute("correlation.id", correlation_id)

        if escenario == "lento":
            demora_seg = 2.5
            await asyncio.sleep(demora_seg)
            latencia_ms = round((time.perf_counter() - inicio) * 1000, 2)
            logger.warning(
                "Reserva completada con latencia elevada",
                extra={
                    "extra_data": {
                        "correlation_id": correlation_id,
                        "item": item,
                        "cantidad": cantidad,
                        "escenario": escenario,
                        "latency_ms": latencia_ms,
                    }
                },
            )
            return {
                "reservado": True,
                "item": item,
                "cantidad": cantidad,
                "latency_ms": latencia_ms,
                "aviso": "Latencia superior al umbral esperado",
            }

        if escenario == "error":
            latencia_ms = round((time.perf_counter() - inicio) * 1000, 2)
            logger.error(
                "Fallo al reservar stock: error de conexión con almacén",
                extra={
                    "extra_data": {
                        "correlation_id": correlation_id,
                        "item": item,
                        "cantidad": cantidad,
                        "escenario": escenario,
                        "latency_ms": latencia_ms,
                        "error_code": "WAREHOUSE_TIMEOUT",
                    }
                },
            )
            span.record_exception(RuntimeError("WAREHOUSE_TIMEOUT"))
            raise HTTPException(
                status_code=500,
                detail="Error interno en servicio-inventario al reservar el producto",
            )

        latencia_ms = round((time.perf_counter() - inicio) * 1000, 2)
        logger.info(
            "Stock reservado exitosamente",
            extra={
                "extra_data": {
                    "correlation_id": correlation_id,
                    "item": item,
                    "cantidad": cantidad,
                    "escenario": escenario,
                    "latency_ms": latencia_ms,
                }
            },
        )
        return {
            "reservado": True,
            "item": item,
            "cantidad": cantidad,
            "latency_ms": latencia_ms,
        }