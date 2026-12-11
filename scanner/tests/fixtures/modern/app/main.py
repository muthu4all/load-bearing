import uuid

import structlog
from fastapi import FastAPI, Request
from opentelemetry import trace
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

from app.settings import settings

log = structlog.get_logger()
tracer = trace.get_tracer("order-service")
app = FastAPI(title="Order service")
FastAPIInstrumentor.instrument_app(app)


@app.middleware("http")
async def request_id(request: Request, call_next):
    rid = request.headers.get("x-request-id") or str(uuid.uuid4())
    structlog.contextvars.bind_contextvars(request_id=rid)
    response = await call_next(request)
    response.headers["x-request-id"] = rid
    return response


@app.get("/orders/{order_id}")
async def get_order(order_id: str):
    with tracer.start_as_current_span("get_order"):
        log.info("order.read", order_id=order_id, region=settings.region)
        return {"id": order_id, "status": "packed"}
