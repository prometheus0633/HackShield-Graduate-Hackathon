import json
import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api import contract, extraction, health
from app.config import Settings
from app.dependencies import Services
from app.schemas.agent_result import RequestError
from app.schemas.errors import ServiceError


class BoundedBody:
    """Bound body bytes before multipart parsing, including chunked uploads."""

    def __init__(self, app, limit):
        self.app, self.limit = app, limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        chunks, size = [], 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            size += len(chunk)
            if size > self.limit:
                response = JSONResponse(
                    status_code=413,
                    content={
                        "error": {
                            "code": "invalid_input",
                            "message": "Request exceeds byte limit.",
                            "attachment_id": None,
                            "retryable": False,
                        }
                    },
                )
                return await response(scope, receive, send)
            chunks.append(chunk)
            if not message.get("more_body"):
                break
        delivered = False

        async def replay():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": b"".join(chunks), "more_body": False}
            return await receive()

        await self.app(scope, replay, send)


def create_app(settings=None, provider=None):
    settings = settings or Settings()
    logging.basicConfig(level=settings.log_level, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    resources = Services(settings, provider)

    @asynccontextmanager
    async def lifespan(app):
        yield
        resources.provider.close()

    app = FastAPI(
        title="VeriClaim AI",
        version="0.1.0",
        lifespan=lifespan,
        description="Stateless evidence extraction. Java owns EvidenceStore and decisions.",
        responses={code: {"model": RequestError} for code in (413, 415, 422, 404)},
    )
    app.state.services = resources
    app.add_middleware(BoundedBody, limit=(settings.max_upload_size_mb + 1) * 1024 * 1024)

    @app.exception_handler(ServiceError)
    async def service_error(request: Request, exc: ServiceError):
        return JSONResponse(
            status_code=exc.status_code or 500,
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "attachment_id": None,
                    "retryable": exc.retryable,
                }
            },
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "invalid_input",
                    "message": "Request fields do not match the API schema.",
                    "attachment_id": None,
                    "retryable": False,
                }
            },
        )

    @app.middleware("http")
    async def log_request(request, call_next):
        started = time.perf_counter()
        response = await call_next(request)
        logging.getLogger("vericlaim").info(
            json.dumps(
                {
                    "event": "http_request",
                    "method": request.method,
                    "route": request.scope.get("route").path
                    if request.scope.get("route")
                    else "unmatched",
                    "status_code": response.status_code,
                    "processing_time_ms": round((time.perf_counter() - started) * 1000, 3),
                }
            )
        )
        return response

    for router in (health.router, extraction.router, contract.router):
        app.include_router(router)
    return app


app = create_app()
