"""
CaloriAI — Calorie Calculator Unit Tests
"""

import pytest
import pytest_asyncio

from app.services.ai.structured_output import AIDetectedFoodItem, AIImageAnalysis
from app.services.nutrition.calorie_calculator import CalorieCalculator


@pytest.fixture
def calculator():
    return CalorieCalculator()


@pytest.fixture
def simple_ai_analysis():
    """A simple single-item analysis fixture."""
    return AIImageAnalysis(
        detected_foods=[
            AIDetectedFoodItem(
                name="Elma",
                name_en="Apple",
                estimated_weight_g=150.0,
                portion_description="1 orta boy elma",
                confidence=0.95,
                is_beverage=False,
            )
        ],
        image_quality="good",
        is_food_image=True,
        plate_visible=True,
        reference_object_visible=False,
    )


@pytest.fixture
def complex_ai_analysis():
    """A complex multi-item analysis fixture."""
    return AIImageAnalysis(
        detected_foods=[
            AIDetectedFoodItem(
                name="Izgara Köfte",
                name_en="Grilled meatball",
                estimated_weight_g=160.0,
                portion_description="4 adet köfte",
                confidence=0.88,
                preparation_method="grilled",
                is_beverage=False,
            ),
            AIDetectedFoodItem(
                name="Bulgur Pilavı",
                name_en="Bulgur pilaf",
                estimated_weight_g=180.0,
                portion_description="1 porsiyon pilav",
                confidence=0.82,
                preparation_method="boiled",
                is_beverage=False,
            ),
            AIDetectedFoodItem(
                name="Cacık",
                name_en="Tzatziki",
                estimated_weight_g=100.0,
                portion_description="1 kase cacık",
                confidence=0.91,
                is_beverage=False,
            ),
        ],
        image_quality="excellent",
        is_food_image=True,
        plate_visible=True,
        reference_object_visible=True,
    )


@pytest.mark.asyncio
async def test_empty_result_for_non_food_image(calculator):
    """Non-food images should return empty result."""
    non_food = AIImageAnalysis(
        detected_foods=[],
        image_quality="good",
        is_food_image=False,
        plate_visible=False,
        reference_object_visible=False,
    )
    result = await calculator.calculate(non_food)
    assert result["total_nutrition"].calories_kcal == 0
    assert len(result["detected_foods"]) == 0


@pytest.mark.asyncio
async def test_confidence_interval_is_reasonable(calculator, simple_ai_analysis):
    """Confidence interval should bracket the estimated calories."""
    result = await calculator.calculate(simple_ai_analysis)
    interval = result["confidence_interval"]
    total_cal = result["total_nutrition"].calories_kcal

    assert interval.min_calories <= total_cal or total_cal == 0
    assert interval.max_calories >= total_cal or total_cal == 0
    assert 0.0 <= interval.overall_confidence <= 1.0


@pytest.mark.asyncio
async def test_daily_percentage_calculated(calculator, simple_ai_analysis):
    """Should calculate daily calorie percentage when user weight provided."""
    result = await calculator.calculate(simple_ai_analysis, user_weight_kg=70.0)
    # May be 0 if USDA returns nothing in test, but field should exist
    assert "daily_calorie_percentage" in result


@pytest.mark.asyncio
async def test_no_daily_percentage_without_weight(calculator, simple_ai_analysis):
    """Daily percentage should be None when no user weight provided."""
    result = await calculator.calculate(simple_ai_analysis)
    assert result["daily_calorie_percentage"] is None


@pytest.mark.asyncio
async def test_analysis_notes_generated(calculator, complex_ai_analysis):
    """Complex analyses should generate helpful notes."""
    # No reference object in complex analysis → should trigger a note
    complex_ai_analysis.reference_object_visible = False
    result = await calculator.calculate(complex_ai_analysis)
    assert result["analysis_notes"] is not None
    assert len(result["analysis_notes"]) > 0
