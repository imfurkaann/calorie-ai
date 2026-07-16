"""Schema guards for model-produced quantities."""

import pytest
from pydantic import ValidationError

from app.services.ai.structured_output import AIDetectedFoodItem, AIImageAnalysis


def test_inverted_weight_range_is_rejected():
    with pytest.raises(ValidationError):
        AIDetectedFoodItem(
            name="Food",
            estimated_weight_g=100,
            estimated_weight_min_g=120,
            estimated_weight_max_g=150,
        )


def test_general_input_types_are_supported():
    for input_type in (
        "plated_food",
        "packaged_food",
        "nutrition_label",
        "menu_or_receipt",
        "recipe",
        "ingredient",
        "non_food",
        "unclear",
    ):
        assert AIImageAnalysis(input_type=input_type).input_type == input_type
