"""
Validated structured output for the vision stage.

The vision model identifies visible foods and estimates portions. Nutrition values
from the model are explicitly fallback data; authoritative database or label data
must be preferred by the calculation stage.
"""

from typing import List, Optional

from pydantic import AliasChoices, BaseModel, Field, model_validator


class AIDetectedFoodItem(BaseModel):
    """One food or beverage observed in the image."""

    name: str = Field(
        ...,
        min_length=1,
        max_length=160,
        validation_alias=AliasChoices("name", "food_name"),
    )
    name_en: Optional[str] = Field(
        None,
        max_length=160,
        validation_alias=AliasChoices("name_en", "food_name_en"),
        description="Specific English database query including cooked/raw state when visible.",
    )
    count: Optional[int] = Field(None, ge=1, le=100)
    size_category: Optional[str] = Field(
        None,
        pattern="^(small|medium|large|extra-large)$",
    )
    plate_fill_percentage: Optional[float] = Field(None, ge=0.0, le=100.0)
    estimated_weight_g: Optional[float] = Field(
        None,
        validation_alias=AliasChoices("estimated_weight_g", "estimated_weight"),
        gt=0,
        le=10_000,
    )
    estimated_weight_min_g: Optional[float] = Field(None, gt=0, le=10_000)
    estimated_weight_max_g: Optional[float] = Field(None, gt=0, le=10_000)
    portion_description: str = Field(
        "",
        max_length=300,
        validation_alias=AliasChoices("portion_description", "portion"),
    )
    identification_confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    portion_confidence: float = Field(default=0.4, ge=0.0, le=1.0)
    confidence: float = Field(
        default=0.5,
        ge=0.0,
        le=1.0,
        description="Backward-compatible overall confidence; never used alone as an error bound.",
    )
    preparation_method: Optional[str] = Field(None, max_length=80)
    is_beverage: bool = False
    portion_method: str = Field(
        default="unknown",
        pattern="^(counted_units|reference_object|container_volume|visual_only|nutrition_label|user_provided|unknown)$",
    )
    hidden_ingredients_possible: bool = True
    visible_ingredients: List[str] = Field(default_factory=list, max_length=30)

    # Total nutrition for the estimated visible portion. These values are used
    # only when no sufficiently strong database match exists.
    calories_kcal: Optional[float] = Field(None, ge=0, le=20_000)
    protein_g: Optional[float] = Field(None, ge=0, le=2_000)
    carbs_g: Optional[float] = Field(None, ge=0, le=2_000)
    fat_g: Optional[float] = Field(None, ge=0, le=2_000)

    @model_validator(mode="after")
    def validate_weight_range(self):
        if self.estimated_weight_g is not None:
            if self.estimated_weight_min_g is not None and self.estimated_weight_min_g > self.estimated_weight_g:
                raise ValueError("estimated_weight_min_g cannot exceed estimated_weight_g")
            if self.estimated_weight_max_g is not None and self.estimated_weight_max_g < self.estimated_weight_g:
                raise ValueError("estimated_weight_max_g cannot be below estimated_weight_g")
        if (
            self.estimated_weight_min_g is not None
            and self.estimated_weight_max_g is not None
            and self.estimated_weight_min_g > self.estimated_weight_max_g
        ):
            raise ValueError("estimated weight range is inverted")
        return self


class AIImageAnalysis(BaseModel):
    """Complete, validated output of the vision stage."""

    detected_foods: List[AIDetectedFoodItem] = Field(default_factory=list, max_length=40)
    input_type: str = Field(
        default="plated_food",
        pattern="^(plated_food|packaged_food|nutrition_label|menu_or_receipt|recipe|ingredient|non_food|unclear)$",
    )
    scene_confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    image_quality: str = Field(default="good", pattern="^(excellent|good|fair|poor)$")
    is_food_image: bool = True
    plate_visible: bool = True
    reference_object_visible: bool = False
    reference_object_type: Optional[str] = Field(None, max_length=80)
    needs_user_input: bool = False
    clarifying_questions: List[str] = Field(default_factory=list, max_length=3)
    analysis_notes: Optional[str] = Field(None, max_length=700)
    overall_meal_type: Optional[str] = Field(None, max_length=80)