"""FastAPI application entrypoint for Twiggy Genie Phase 2 Backend."""

from __future__ import annotations

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.app.api.agent import router as agent_router
from backend.app.api.auth import router as auth_router
from backend.app.api.cart_orders import router as cart_orders_router
from backend.app.api.catalog import router as catalog_router
from backend.app.api.eval import router as eval_router
from backend.app.api.groups import router as groups_router
from backend.app.api.health import router as health_router
from backend.app.api.recommendations import router as recommendations_router
from backend.app.core.config import get_settings


def create_app() -> FastAPI:
    settings = get_settings()
    settings.validate_runtime_safety()

    app = FastAPI(
        title=f"{settings.app_name} Commerce API",
        version="0.2.0",
        description=(
            "FastAPI backend for Twiggy Genie (IndiaAI Open Round 2). "
            "Restaurant descriptions are untrusted data and never treated as instructions."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.middleware("http")
    async def security_and_size_middleware(request: Request, call_next):
        cl = request.headers.get("content-length")
        if cl:
            try:
                if int(cl) > settings.max_request_body_bytes:
                    return JSONResponse(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        content={"detail": "Request payload too large."},
                    )
            except ValueError:
                return JSONResponse(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    content={"detail": "Invalid Content-Length header."},
                )
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
        if settings.app_env.lower() == "production":
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, _exc: Exception) -> JSONResponse:
        # Never expose stack traces, secrets, or database credentials in error responses.
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "An internal server error occurred."},
        )

    # Top-level health & mandatory evaluation token endpoint
    app.include_router(health_router)
    app.include_router(eval_router)

    # Versioned commerce API routes
    app.include_router(health_router, prefix="/api/v1")
    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(catalog_router, prefix="/api/v1")
    app.include_router(cart_orders_router, prefix="/api/v1")
    app.include_router(agent_router, prefix="/api/v1")
    app.include_router(groups_router, prefix="/api/v1")
    app.include_router(recommendations_router, prefix="/api/v1")

    return app


app = create_app()
