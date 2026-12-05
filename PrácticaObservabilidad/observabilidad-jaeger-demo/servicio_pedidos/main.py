import json
import logging
import os
import time
import uuid
from datetime import datetime, timezone
import httpx
from fastapi import FastAPI, HTTPException
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

SERVICE_NAME = os.getenv("OTEL_SERVICE_NAME", "servicio-pedidos")
OTLP_ENDPOINT = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://jaeger:4317")
INVENTARIO_URL = os.getenv("INVENTARIO_URL", "http://servicio-inventario:8001")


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

HTTPXClientInstrumentor().instrument()

app = FastAPI(title="Servicio de Pedidos")
FastAPIInstrumentor.instrument_app(app)


@app.get("/health")
def health():
    return {"status": "ok", "service": SERVICE_NAME}


@app.post("/pedidos")
async def crear_pedido(item: str = "teclado-mecanico", cantidad: int = 1, escenario: str = "normal"):
    inicio = time.perf_counter()
    order_id = f"ORD-{uuid.uuid4().hex[:8].upper()}"

    with tracer.start_as_current_span("procesar_pedido") as span:
        span.set_attribute("order.id", order_id)
        span.set_attribute("item.sku", item)
        span.set_attribute("sim.escenario", escenario)

        logger.info(
            "Iniciando procesamiento de pedido",
            extra={
                "extra_data": {
                    "order_id": order_id,
                    "item": item,
                    "cantidad": cantidad,
                    "escenario": escenario,
                }
            },
        )

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    f"{INVENTARIO_URL}/reservar",
                    params={"item": item, "cantidad": cantidad, "escenario": escenario},
                    headers={"X-Correlation-ID": order_id},
                )
                resp.raise_for_status()
                datos_inventario = resp.json()

            latencia_ms = round((time.perf_counter() - inicio) * 1000, 2)
            nivel = "WARNING" if escenario == "lento" else "INFO"
            msg = (
                "Pedido procesado pero con demora en inventario"
                if escenario == "lento"
                else "Pedido confirmado exitosamente"
            )

            log_fn = logger.warning if nivel == "WARNING" else logger.info
            log_fn(
                msg,
                extra={
                    "extra_data": {
                        "order_id": order_id,
                        "item": item,
                        "cantidad": cantidad,
                        "escenario": escenario,
                        "latency_ms": latencia_ms,
                        "inventario_respuesta": datos_inventario,
                    }
                },
            )

            return {
                "order_id": order_id,
                "estado": "CONFIRMADO",
                "latency_ms": latencia_ms,
                "inventario": datos_inventario,
            }

        except httpx.HTTPError as exc:
            latencia_ms = round((time.perf_counter() - inicio) * 1000, 2)
            logger.error(
                "Error al comunicar con servicio-inventario",
                extra={
                    "extra_data": {
                        "order_id": order_id,
                        "item": item,
                        "cantidad": cantidad,
                        "escenario": escenario,
                        "latency_ms": latencia_ms,
                        "error": str(exc),
                    }
                },
            )
            span.record_exception(exc)
            raise HTTPException(
                status_code=502,
                detail={"order_id": order_id, "error": "Fallo al reservar inventario"},
            )