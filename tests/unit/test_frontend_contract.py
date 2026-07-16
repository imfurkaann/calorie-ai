"""Regression guard for the response fields consumed by test_frontend.html."""

from app.schemas.analysis import (
    AnalysisResponse,
    ConfidenceInterval,
    FoodItemResponse,
    MacroNutrients,
)


def test_legacy_frontend_response_contract_is_preserved():
    response = AnalysisResponse(
        detected_foods=[
            FoodItemResponse(
                name="Elma",
                name_en="Apple",
                count=1,
                size_category="medium",
                plate_fill_percentage=20,
                estimated_weight_g=150,
                portion_description="1 orta boy",
                confidence=0.9,
                preparation_method="raw",
                is_beverage=False,
                usda_verified=True,
                calories_kcal=78,
                calories_min=66,
                calories_max=101,
                protein_g=0.4,
                carbs_g=20.7,
                fat_g=0.3,
            )
        ],
        total_nutrition=MacroNutrients(
            calories_kcal=78,
            protein_g=0.4,
            carbs_g=20.7,
            fat_g=0.3,
        ),
        confidence_interval=ConfidenceInterval(
            min_calories=66,
            max_calories=101,
            overall_confidence=0.65,
            confidence_label="Orta",
        ),
    ).model_dump(mode="json")

    assert {
        "detected_foods",
        "total_nutrition",
        "confidence_interval",
        "daily_calorie_percentage",
        "image_quality",
        "is_food_image",
        "plate_visible",
        "reference_object_visible",
        "overall_meal_type",
        "analysis_notes",
    } <= response.keys()

    food = response["detected_foods"][0]
    assert {
        "name",
        "name_en",
        "count",
        "size_category",
        "plate_fill_percentage",
        "estimated_weight_g",
        "portion_description",
        "confidence",
        "preparation_method",
        "is_beverage",
        "usda_verified",
        "calories_kcal",
        "protein_g",
        "carbs_g",
        "fat_g",
    } <= food.keys()
