"""
CaloriAI — Pydantic Schemas (Request/Response Models)
=======================================================
Response format is designed to match exactly what the web client expects.
Flat structure, no nested nutrition objects.
"""

from datetime import datetime, timezone
from typing import List, Optional

from pydantic import BaseModel, Field


# ──────────────────────────────────────────────────────────────
# Internal Calculation Schemas (used by calorie_calculator.py)
# ──────────────────────────────────────────────────────────────

class MacroNutrients(BaseModel):
    """Core macronutrient breakdown — used internally for USDA enrichment."""
    calories_kcal: float = Field(..., ge=0)
    protein_g: float = Field(..., ge=0)
    carbs_g: float = Field(..., ge=0)
    fat_g: float = Field(..., ge=0)
    fiber_g: Optional[float] = Field(None, ge=0)
    sugar_g: Optional[float] = Field(None, ge=0)
    sodium_mg: Optional[float] = Field(None, ge=0)
    saturated_fat_g: Optional[float] = Field(None, ge=0)


class ConfidenceInterval(BaseModel):
    """Calorie estimation confidence range — used internally."""
    min_calories: float = Field(..., ge=0)
    max_calories: float = Field(..., ge=0)
    overall_confidence: float = Field(..., ge=0.0, le=1.0)
    confidence_label: str


class DetectedFoodItemSchema(BaseModel):
    """Internal schema after USDA enrichment (not sent to client directly)."""
    food_name: str
    food_name_en: Optional[str] = None
    estimated_weight_g: Optional[float] = None
    portion_description: Optional[str] = None
    confidence: float
    usda_fdc_id: Optional[int] = None
    usda_verified: bool = False
    nutrition: Optional[MacroNutrients] = None


# ──────────────────────────────────────────────────────────────
# API Response Schemas — exactly what the website receives
# ──────────────────────────────────────────────────────────────

class FoodItemResponse(BaseModel):
    """
    A single food item in the final API response.
    Flat structure — nutrition values are top-level (not nested).
    Matches exactly what the web client expects.
    """
    name: str = Field(..., description="Food name in requested language")
    name_en: Optional[str] = Field(None, description="English name")
    count: Optional[int] = Field(None, description="Number of pieces/units visible")
    size_category: Optional[str] = Field(None, description="small / medium / large / extra-large")
    plate_fill_percentage: Optional[float] = Field(None, description="% of plate area this item occupies")
    estimated_weight_g: Optional[float] = Field(None, description="Estimated total weight in grams")
    portion_description: str = Field("", description="Human-readable portion (e.g. '2 medium meatballs ~40g each')")
    confidence: float = Field(..., description="Detection confidence 0-1")
    preparation_method: Optional[str] = Field(None, description="grilled / fried / boiled / raw etc.")
    is_beverage: bool = Field(default=False)
    usda_verified: bool = Field(default=False, description="Whether the nutritional data is verified by USDA")
    # Flat nutrition values (USDA-verified or AI fallback)
    calories_kcal: float = Field(..., ge=0, description="Total calories for this portion")
    protein_g: float = Field(..., ge=0, description="Protein in grams")
    carbs_g: float = Field(..., ge=0, description="Carbohydrates in grams")
    fat_g: float = Field(..., ge=0, description="Fat in grams")


class AnalysisResponse(BaseModel):
    """
    Final API response — sent directly to the website.
    Structure mirrors the AI output with USDA-enriched nutrition values.
    """
    detected_foods: List[FoodItemResponse] = Field(
        default_factory=list,
        description="All food items detected in the image",
    )
    total_nutrition: Optional[MacroNutrients] = Field(
        None,
        description="Aggregated macronutrients across all detected food items",
    )
    confidence_interval: Optional[ConfidenceInterval] = Field(
        None,
        description="Uncertainty bounds and confidence metrics for calorie calculation",
    )
    daily_calorie_percentage: Optional[float] = Field(
        None,
        description="Percentage of user's daily calorie needs this meal represents",
    )
    image_quality: str = Field(
        default="good",
        description="excellent / good / fair / poor",
    )
    is_food_image: bool = Field(
        default=True,
        description="False if no food was detected",
    )
    plate_visible: bool = Field(
        default=True,
        description="Whether a plate/bowl was visible",
    )
    reference_object_visible: bool = Field(
        default=False,
        description="True if scale reference (fork, spoon, hand) was visible",
    )
    overall_meal_type: Optional[str] = Field(
        None,
        description="breakfast / lunch / dinner / snack",
    )
    analysis_notes: Optional[str] = Field(
        None,
        description="Caveats about portion estimation method used",
    )


# ──────────────────────────────────────────────────────────────
# Health Check Schema
# ──────────────────────────────────────────────────────────────

class ServiceHealth(BaseModel):
    name: str
    status: str
    latency_ms: Optional[float] = None
    detail: Optional[str] = None


class HealthCheckResponse(BaseModel):
    status: str
    version: str
    environment: str
    services: List[ServiceHealth]
    timestamp: datetime
