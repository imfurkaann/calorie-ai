"""Deterministic tests for nutrition enrichment and uncertainty propagation."""

import pytest

from app.services.ai.structured_output import AIDetectedFoodItem, AIImageAnalysis
from app.services.nutrition.calorie_calculator import CalorieCalculator


@pytest.fixture
def calculator():
    return CalorieCalculator()


@pytest.fixture(autouse=True)
def no_usda_network(monkeypatch):
    async def fake_lookup(food_name_en: str, weight_g: float):
        if food_name_en.lower() == "apple":
            factor = weight_g / 100
            return {
                "calories_kcal": 52 * factor,
                "protein_g": 0.3 * factor,
                "carbs_g": 13.8 * factor,
                "fat_g": 0.2 * factor,
                "fiber_g": 2.4 * factor,
                "sugar_g": 10.4 * factor,
                "sodium_mg": 1 * factor,
                "saturated_fat_g": 0.03 * factor,
                "usda_fdc_id": 171688,
                "source_description": "Apples, raw, with skin",
                "source_match_score": 0.91,
            }
        return None

    monkeypatch.setattr(
        "app.services.nutrition.calorie_calculator.usda_client.get_nutrients_for_food",
        fake_lookup,
    )


@pytest.fixture
def simple_ai_analysis():
    return AIImageAnalysis(
        detected_foods=[
            AIDetectedFoodItem(
                name="Elma",
                name_en="Apple",
                estimated_weight_g=150,
                portion_description="1 orta boy elma",
                confidence=0.9,
                identification_confidence=0.95,
                portion_confidence=0.7,
                portion_method="counted_units",
                hidden_ingredients_possible=False,
            )
        ],
        image_quality="good",
        is_food_image=True,
        plate_visible=False,
    )


@pytest.mark.asyncio
async def test_empty_result_for_non_food_image(calculator):
    result = await calculator.calculate(
        AIImageAnalysis(detected_foods=[], input_type="non_food", is_food_image=False)
    )
    assert result["total_nutrition"].calories_kcal == 0
    assert result["detected_foods"] == []


@pytest.mark.asyncio
async def test_usda_result_is_scaled_and_bounded(calculator, simple_ai_analysis):
    result = await calculator.calculate(simple_ai_analysis)
    item = result["detected_foods"][0]

    assert item.nutrition_source == "usda_fdc"
    assert item.nutrition.calories_kcal == pytest.approx(78)
    assert item.estimated_weight_min_g <= item.estimated_weight_g <= item.estimated_weight_max_g
    assert item.calories_min <= 78 <= item.calories_max
    assert result["confidence_interval"].is_statistically_calibrated is False


@pytest.mark.asyncio
async def test_ai_fallback_has_wider_range(calculator):
    analysis = AIImageAnalysis(
        detected_foods=[
            AIDetectedFoodItem(
                name="Ev yapımı börek",
                name_en="homemade pastry",
                estimated_weight_g=120,
                calories_kcal=330,
                protein_g=9,
                carbs_g=35,
                fat_g=17,
                identification_confidence=0.7,
                portion_confidence=0.4,
                portion_method="visual_only",
                hidden_ingredients_possible=True,
            )
        ]
    )
    result = await calculator.calculate(analysis)
    item = result["detected_foods"][0]

    assert item.nutrition_source == "ai_estimate"
    assert item.calories_min < item.nutrition.calories_kcal
    assert item.calories_max > item.nutrition.calories_kcal * 1.5


@pytest.mark.asyncio
async def test_missing_weight_is_not_silently_assumed_100g(calculator):
    analysis = AIImageAnalysis(
        detected_foods=[
            AIDetectedFoodItem(
                name="Belirsiz yemek",
                name_en="unknown dish",
                estimated_weight_g=None,
                calories_kcal=250,
            )
        ]
    )
    result = await calculator.calculate(analysis)
    item = result["detected_foods"][0]

    assert item.estimated_weight_g is None
    assert item.estimated_weight_min_g is None
    assert item.estimated_weight_max_g is None
    assert item.calories_min == pytest.approx(96.2, abs=0.1)
    assert item.calories_max == pytest.approx(616.2, abs=0.1)


@pytest.mark.asyncio
async def test_daily_percentage_requires_explicit_target(calculator, simple_ai_analysis):
    ignored_weight = await calculator.calculate(simple_ai_analysis, user_weight_kg=70)
    with_target = await calculator.calculate(simple_ai_analysis, daily_calorie_target_kcal=2000)

    assert ignored_weight["daily_calorie_percentage"] is None
    assert with_target["daily_calorie_percentage"] == pytest.approx(3.9)
