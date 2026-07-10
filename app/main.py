"""
CaloriAI — FastAPI Application Factory
=========================================
Minimal app: image in → AI analysis → result out.
No database, no Celery, no Redis.
"""

from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging, get_logger

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application lifespan manager."""
    configure_logging()
    logger.info(
        "calori_ai_starting",
        app_name=settings.APP_NAME,
        environment=settings.APP_ENV,
        version="1.0.0",
    )
    logger.info("calori_ai_ready", host=settings.APP_HOST, port=settings.APP_PORT)

    yield  # Application runs here

    logger.info("calori_ai_shutdown_complete")


def create_app() -> FastAPI:
    """Creates and configures the FastAPI instance."""
    app = FastAPI(
        title="CaloriAI API",
        description="""
## 🥗 CaloriAI — AI-Powered Food Calorie Analysis

Upload a food image and receive an **instant** nutritional breakdown powered by:
- **GPT-4o Vision** — identifies every food item, counts pieces, estimates portions
- **USDA FoodData Central** — scientifically verified nutritional data
- **Confidence intervals** — honest uncertainty communication

### How it works
`POST /api/v1/analyze` with your food image → receive full calorie breakdown immediately.
        """,
        version="1.0.0",
        docs_url="/docs" if not settings.is_production else None,
        redoc_url="/redoc" if not settings.is_production else None,
        openapi_url="/openapi.json" if not settings.is_production else None,
        lifespan=lifespan,
    )

    # ── CORS ──────────────────────────────────────────────────
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )

    # ── Gzip Compression ──────────────────────────────────────
    app.add_middleware(GZipMiddleware, minimum_size=1000)

    # ── Exception Handlers ────────────────────────────────────
    register_exception_handlers(app)

    # ── Routers ───────────────────────────────────────────────
    app.include_router(api_router)

    # ── Root endpoint ─────────────────────────────────────────
    @app.get("/", include_in_schema=False)
    async def root():
        import os
        from fastapi.responses import HTMLResponse
        if os.path.exists("test_frontend.html"):
            with open("test_frontend.html", "r", encoding="utf-8") as f:
                return HTMLResponse(content=f.read())
        return {
            "service": settings.APP_NAME,
            "version": "1.0.0",
            "status": "running",
            "docs": "/docs",
            "analyze": "POST /api/v1/analyze",
        }

    return app


# Create the application instance
app = create_app()
