"""
CaloriAI — Pydantic Schemas (Request/Response Models)
=======================================================
Minimal schema set: only what's needed for the direct
image → AI analysis → response pipeline.

No history, no auth, no task polling — just the result.
"""

from datetime import datetime, timezone
from typing import List, Optional

from pydantic import BaseModel, Field


# ──────────────────────────────────────────────────────────────
# Nutrition Schemas
# ──────────────────────────────────────────────────────────────

class MacroNutrients(BaseModel):
    """Core macronutrient breakdown."""
    calories_kcal: float = Field(..., ge=0, description="Total kilocalories")
    protein_g: float = Field(..., ge=0, description="Protein in grams")
    carbs_g: float = Field(..., ge=0, description="Total carbohydrates in grams")
    fat_g: float = Field(..., ge=0, description="Total fat in grams")
    fiber_g: Optional[float] = Field(None, ge=0, description="Dietary fiber in grams")
    sugar_g: Optional[float] = Field(None, ge=0, description="Total sugar in grams")
    sodium_mg: Optional[float] = Field(None, ge=0, description="Sodium in milligrams")
    saturated_fat_g: Optional[float] = Field(None, ge=0, description="Saturated fat in grams")


class ConfidenceInterval(BaseModel):
    """Calorie estimation confidence range."""
    min_calories: float = Field(..., ge=0)
    max_calories: float = Field(..., ge=0)
    overall_confidence: float = Field(..., ge=0.0, le=1.0, description="0.0 = low, 1.0 = high")
    confidence_label: str = Field(..., description="'Yüksek', 'Orta', or 'Düşük'")


class DetectedFoodItemSchema(BaseModel):
    """A single detected food item with its nutritional data."""
    food_name: str = Field(..., description="Localized food name")
    food_name_en: Optional[str] = Field(None, description="English food name")
    estimated_weight_g: Optional[float] = Field(None, ge=0, description="Estimated weight in grams")
    portion_description: Optional[str] = Field(None, description="Human-readable portion (e.g. '2 medium meatballs ~40g each')")
    confidence: float = Field(..., ge=0.0, le=1.0, description="AI detection confidence score")
    usda_fdc_id: Optional[int] = Field(None, description="USDA FoodData Central ID if matched")
    usda_verified: bool = Field(default=False, description="Whether nutrition data is USDA-verified")
    nutrition: Optional[MacroNutrients] = None


# ──────────────────────────────────────────────────────────────
# Analysis Response Schema — the ONLY response from the API
# ──────────────────────────────────────────────────────────────

class NutritionAnalysisResult(BaseModel):
    """
    Full nutrition analysis result returned directly in the POST response.
    No polling required — the result is synchronous.
    """
    # Detected food items
    detected_foods: List[DetectedFoodItemSchema] = Field(
        default_factory=list,
        description="All detected food items in the image",
    )

    # Aggregated totals
    total_nutrition: MacroNutrients
    confidence_interval: ConfidenceInterval

    # Analysis metadata
    model_used: str = Field(..., description="AI model that performed the analysis")
    processing_time_ms: int
    analysis_notes: Optional[str] = Field(
        None,
        description="Caveats about this analysis (e.g. portion estimation method used)",
    )

    analyzed_at: datetime = Field(
        default_factory=lambda: datetime.now(tz=timezone.utc),
        description="UTC timestamp of the analysis",
    )


# ──────────────────────────────────────────────────────────────
# Health Check Schema
# ──────────────────────────────────────────────────────────────

class ServiceHealth(BaseModel):
    name: str
    status: str  # "healthy" | "degraded" | "unhealthy"
    latency_ms: Optional[float] = None
    detail: Optional[str] = None


class HealthCheckResponse(BaseModel):
    status: str
    version: str
    environment: str
    services: List[ServiceHealth]
    timestamp: datetime
