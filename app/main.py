"""FastAPI application factory for CaloriAI."""

from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncGenerator

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import HTMLResponse

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging, get_logger
from app.services.nutrition.usda_client import usda_client

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Configure services and release shared connections on shutdown."""
    configure_logging()
    logger.info(
        "calori_ai_starting",
        app_name=settings.APP_NAME,
        environment=settings.APP_ENV,
        version="1.1.0",
    )
    try:
        yield
    finally:
        await usda_client.close()
        logger.info("calori_ai_shutdown_complete")


def create_app() -> FastAPI:
    app = FastAPI(
        title="CaloriAI API",
        description=(
            "Görselden yiyecek tanıma, porsiyon aralığı tahmini ve güvenli "
            "besin-verisi eşleştirmesi yapan API. Sonuçlar yaklaşık değerlerdir; "
            "tıbbi veya klinik ölçüm yerine geçmez."
        ),
        version="1.1.0",
        docs_url="/docs" if not settings.is_production else None,
        redoc_url="/redoc" if not settings.is_production else None,
        openapi_url="/openapi.json" if not settings.is_production else None,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )
    app.add_middleware(GZipMiddleware, minimum_size=1000)
    register_exception_handlers(app)
    app.include_router(api_router)

    @app.get("/", include_in_schema=False)
    async def root() -> dict:
        return {
            "service": settings.APP_NAME,
            "version": "1.1.0",
            "status": "running",
            "docs": "/docs" if not settings.is_production else None,
            "analyze": "POST /api/v1/analyze",
            "demo": "/demo" if not settings.is_production else None,
        }

    @app.get("/demo", include_in_schema=False, response_class=HTMLResponse)
    async def demo() -> HTMLResponse:
        if settings.is_production:
            raise HTTPException(status_code=404, detail="Not found")
        demo_path = Path(__file__).resolve().parent.parent / "test_frontend.html"
        if not demo_path.exists():
            raise HTTPException(status_code=404, detail="Demo arayüzü bulunamadı")
        return HTMLResponse(content=demo_path.read_text(encoding="utf-8"))

    return app


app = create_app()
