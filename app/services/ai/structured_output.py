"""
CaloriAI — AI Structured Output Schemas
=========================================
Pydantic models that define the EXACT JSON structure
the AI model must return. Using OpenAI's structured outputs
feature ensures we never get malformed responses.

New fields added for visual portion estimation accuracy:
- count: exact piece/unit count from the image
- size_category: visual size classification (small/medium/large/extra-large)
- plate_fill_percentage: % of plate area occupied by this item
"""

from typing import List, Optional
from pydantic import BaseModel, Field, AliasChoices


class AIDetectedFoodItem(BaseModel):
    """
    A single food item as parsed from the AI vision model response.
    This is the raw AI output before USDA database enrichment.
    """
    name: str = Field(
        ...,
        # "name_tr": gpt-4o, Türkçe yanıt istendiğinde name_en'e simetri kurup
        # bu alanı üretebiliyor (json_object modu alan adlarını zorlamıyor)
        validation_alias=AliasChoices("name", "food_name", "name_tr", "food_name_tr"),
        description="Food name in the requested language",
    )
    name_en: Optional[str] = Field(
        None,
        validation_alias=AliasChoices("name_en", "food_name_en"),
        description="English name for USDA lookup (always provide if possible)",
    )

    # ── Visual Portion Fields (NEW) ────────────────────────────
    count: Optional[int] = Field(
        None,
        ge=0,
        description=(
            "Exact number of countable units visible (e.g. 2 meatballs, 3 shrimp). "
            "Use 1 for non-countable items like rice, soup, salad."
        ),
    )
    size_category: Optional[str] = Field(
        None,
        description=(
            "Visual size classification: 'small', 'medium', 'large', or 'extra-large'. "
            "Assessed relative to the reference objects in the image."
        ),
    )
    plate_fill_percentage: Optional[float] = Field(
        None,
        ge=0.0,
        le=100.0,
        description=(
            "Estimated percentage of the plate/bowl surface area occupied by this item. "
            "Helps cross-validate weight estimates. E.g. 1 tbsp rice on dinner plate ≈ 5%."
        ),
    )
    # ───────────────────────────────────────────────────────────

    estimated_weight_g: Optional[float] = Field(
        None,
        validation_alias=AliasChoices("estimated_weight_g", "estimated_weight"),
        ge=0,
        description=(
            "Estimated total weight in grams derived from visual count × size category. "
            "MUST be based on actual visual evidence, not textbook serving sizes."
        ),
    )
    portion_description: str = Field(
        "",
        validation_alias=AliasChoices("portion_description", "portion"),
        description=(
            "Human-readable portion description including count and size. "
            "Format: '[count] [size] [food] (~[weight_per_unit]g each)'. "
            "E.g. '2 medium meatballs (~40g each)' or '1 heaping tablespoon rice (~45g)'."
        ),
    )
    confidence: float = Field(
        1.0,
        ge=0.0,
        le=1.0,
        description="AI confidence in identifying AND correctly portioning this food item (0-1).",
    )
    preparation_method: Optional[str] = Field(
        None,
        description="Cooking method if detectable: 'fried', 'grilled', 'boiled', 'baked', 'steamed', 'raw'",
    )
    is_beverage: bool = Field(
        default=False,
        validation_alias=AliasChoices("is_beverage", "beverage"),
        description="True if this item is a drink",
    )

    # ── AI Fallback Nutrition Estimates ───────────────────────
    calories_kcal: Optional[float] = Field(
        None,
        ge=0,
        description="AI estimated total calories for the estimated_weight_g portion",
    )
    protein_g: Optional[float] = Field(
        None,
        ge=0,
        description="AI estimated protein in grams for the portion",
    )
    carbs_g: Optional[float] = Field(
        None,
        ge=0,
        description="AI estimated carbohydrates in grams for the portion",
    )
    fat_g: Optional[float] = Field(
        None,
        ge=0,
        description="AI estimated fat in grams for the portion",
    )


class AIImageAnalysis(BaseModel):
    """
    Complete structured output from the AI vision analysis.
    This schema is enforced via OpenAI Structured Outputs.
    """
    detected_foods: List[AIDetectedFoodItem] = Field(
        default_factory=list,
        description="All food and beverage items visible in the image, each with visual portion estimates",
    )
    image_quality: str = Field(
        default="good",
        pattern="^(excellent|good|fair|poor)$",
        description="Assessment of image quality for analysis confidence",
    )
    is_food_image: bool = Field(
        default=True,
        description="False if the image does not contain food",
    )
    plate_visible: bool = Field(
        default=True,
        description="Whether a plate/bowl is visible — enables plate-edge based portion estimation",
    )
    reference_object_visible: bool = Field(
        default=False,
        description="True if a reference object (fork, spoon, hand, glass) is visible for scale",
    )
    analysis_notes: Optional[str] = Field(
        None,
        max_length=500,
        description="Important caveats about this analysis: estimation confidence, missing references, etc.",
    )
    overall_meal_type: Optional[str] = Field(
        None,
        description="Detected meal type: 'breakfast', 'lunch', 'dinner', 'snack'",
    )
