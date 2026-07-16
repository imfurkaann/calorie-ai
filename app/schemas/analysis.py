"""Public and internal API schemas for calorie analysis."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field


class MacroNutrients(BaseModel):
    calories_kcal: float = Field(..., ge=0)
    protein_g: float = Field(..., ge=0)
    carbs_g: float = Field(..., ge=0)
    fat_g: float = Field(..., ge=0)
    fiber_g: Optional[float] = Field(None, ge=0)
    sugar_g: Optional[float] = Field(None, ge=0)
    sodium_mg: Optional[float] = Field(None, ge=0)
    saturated_fat_g: Optional[float] = Field(None, ge=0)


class ConfidenceInterval(BaseModel):
    min_calories: float = Field(..., ge=0)
    max_calories: float = Field(..., ge=0)
    overall_confidence: float = Field(..., ge=0.0, le=1.0)
    confidence_label: str
    basis: str = "portion_and_source_uncertainty"
    is_statistically_calibrated: bool = False


class DetectedFoodItemSchema(BaseModel):
    food_name: str
    food_name_en: Optional[str] = None
    estimated_weight_g: Optional[float] = None
    estimated_weight_min_g: Optional[float] = None
    estimated_weight_max_g: Optional[float] = None
    portion_description: Optional[str] = None
    confidence: float
    identification_confidence: float = 0.5
    portion_confidence: float = 0.4
    portion_method: str = "unknown"
    usda_fdc_id: Optional[int] = None
    usda_verified: bool = False
    nutrition_source: str = "ai_estimate"
    source_description: Optional[str] = None
    source_match_score: Optional[float] = Field(None, ge=0, le=1)
    calories_min: float = Field(0, ge=0)
    calories_max: float = Field(0, ge=0)
    nutrition: Optional[MacroNutrients] = None


class FoodItemResponse(BaseModel):
    name: str
    name_en: Optional[str] = None
    count: Optional[int] = None
    size_category: Optional[str] = None
    plate_fill_percentage: Optional[float] = None
    estimated_weight_g: Optional[float] = None
    estimated_weight_min_g: Optional[float] = None
    estimated_weight_max_g: Optional[float] = None
    portion_description: str = ""
    confidence: float = Field(..., ge=0, le=1)
    identification_confidence: float = Field(0.5, ge=0, le=1)
    portion_confidence: float = Field(0.4, ge=0, le=1)
    portion_method: str = "unknown"
    preparation_method: Optional[str] = None
    is_beverage: bool = False
    hidden_ingredients_possible: bool = True
    usda_verified: bool = False
    nutrition_source: str = "ai_estimate"
    source_description: Optional[str] = None
    source_match_score: Optional[float] = Field(None, ge=0, le=1)
    calories_kcal: float = Field(..., ge=0)
    calories_min: float = Field(..., ge=0)
    calories_max: float = Field(..., ge=0)
    protein_g: float = Field(..., ge=0)
    carbs_g: float = Field(..., ge=0)
    fat_g: float = Field(..., ge=0)


class AnalysisResponse(BaseModel):
    detected_foods: List[FoodItemResponse] = Field(default_factory=list)
    total_nutrition: Optional[MacroNutrients] = None
    confidence_interval: Optional[ConfidenceInterval] = None
    daily_calorie_percentage: Optional[float] = None
    image_quality: str = "good"
    input_type: str = "plated_food"
    scene_confidence: float = Field(0.5, ge=0, le=1)
    is_food_image: bool = True
    plate_visible: bool = True
    reference_object_visible: bool = False
    needs_user_input: bool = False
    clarifying_questions: List[str] = Field(default_factory=list)
    overall_meal_type: Optional[str] = None
    analysis_notes: Optional[str] = None
    model_used: Optional[str] = None
    model_escalated: bool = False
    processing_time_ms: Optional[int] = Field(None, ge=0)
    prompt_tokens: int = Field(0, ge=0)
    completion_tokens: int = Field(0, ge=0)
    estimated_ai_cost_usd: Optional[float] = Field(None, ge=0)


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
