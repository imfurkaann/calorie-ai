"""
CaloriAI — API v1 Router
==========================
Two endpoints only:
- POST /api/v1/analyze  — Submit image, get result
- GET  /api/v1/health   — Liveness probe
"""

from fastapi import APIRouter

from app.api.v1.endpoints import analyze, health

api_router = APIRouter(prefix="/api/v1")

api_router.include_router(analyze.router)
api_router.include_router(health.router)
