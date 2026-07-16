"""Nutrition calculation grounded in source data and explicit uncertainty."""

import asyncio
from typing import List, Optional

from app.core.logging import get_logger
from app.schemas.analysis import ConfidenceInterval, DetectedFoodItemSchema, MacroNutrients
from app.services.ai.structured_output import AIDetectedFoodItem, AIImageAnalysis
from app.services.nutrition.usda_client import usda_client

logger = get_logger(__name__)


class CalorieCalculator:
    """Enrich vision output and propagate portion/source uncertainty."""

    async def calculate(
        self,
        ai_analysis: AIImageAnalysis,
        language: str = "tr",
        daily_calorie_target_kcal: Optional[float] = None,
        user_weight_kg: Optional[float] = None,
    ) -> dict:
        # Weight alone is intentionally not converted into a daily target; age,
        # sex, height, activity and goal are required for a responsible estimate.
        del user_weight_kg
        if not ai_analysis.is_food_image or not ai_analysis.detected_foods:
            return self._empty_result(language)

        enriched_items = await self._enrich_all_with_usda(ai_analysis.detected_foods)
        total_nutrition = self._sum_nutrition(enriched_items)
        confidence_interval = self._compute_confidence_interval(enriched_items, language)
        notes = self._build_analysis_notes(ai_analysis, enriched_items, language)

        daily_percentage = None
        if daily_calorie_target_kcal and daily_calorie_target_kcal > 0:
            daily_percentage = round(
                100 * total_nutrition.calories_kcal / daily_calorie_target_kcal,
                2,
            )

        return {
            "detected_foods": enriched_items,
            "total_nutrition": total_nutrition,
            "confidence_interval": confidence_interval,
            "analysis_notes": notes,
            "daily_calorie_percentage": daily_percentage,
        }

    async def _enrich_all_with_usda(
        self,
        foods: List[AIDetectedFoodItem],
    ) -> List[DetectedFoodItemSchema]:
        semaphore = asyncio.Semaphore(4)

        async def enrich(food: AIDetectedFoodItem) -> DetectedFoodItemSchema:
            async with semaphore:
                return await self._enrich_single_food(food)

        return await asyncio.gather(*(enrich(food) for food in foods))

    @staticmethod
    def _derive_weight_range(food: AIDetectedFoodItem) -> tuple[Optional[float], Optional[float]]:
        central = food.estimated_weight_g
        if central is None:
            return food.estimated_weight_min_g, food.estimated_weight_max_g
        if food.portion_confidence >= 0.8:
            low_factor, high_factor = 0.80, 1.30
        elif food.portion_confidence >= 0.55:
            low_factor, high_factor = 0.70, 1.45
        else:
            low_factor, high_factor = 0.55, 1.70
        if food.portion_method in {"counted_units", "reference_object", "nutrition_label", "user_provided"}:
            low_factor = max(low_factor, 0.85)
            high_factor = min(high_factor, 1.30)
        low = food.estimated_weight_min_g or round(central * low_factor, 1)
        high = food.estimated_weight_max_g or round(central * high_factor, 1)
        return min(low, central), max(high, central)

    async def _enrich_single_food(self, food: AIDetectedFoodItem) -> DetectedFoodItemSchema:
        central_weight = food.estimated_weight_g
        weight_min, weight_max = self._derive_weight_range(food)
        usda_data = None
        if central_weight and (food.name_en or food.name):
            try:
                usda_data = await usda_client.get_nutrients_for_food(
                    food_name_en=food.name_en or food.name,
                    weight_g=central_weight,
                )
            except Exception as exc:
                logger.warning(
                    "usda_enrichment_failed",
                    food_name=food.name_en or food.name,
                    error_type=type(exc).__name__,
                )

        if usda_data:
            nutrition_source = "usda_fdc"
            nutrition = MacroNutrients(
                calories_kcal=usda_data.get("calories_kcal", 0.0),
                protein_g=usda_data.get("protein_g", 0.0),
                carbs_g=usda_data.get("carbs_g", 0.0),
                fat_g=usda_data.get("fat_g", 0.0),
                fiber_g=usda_data.get("fiber_g"),
                sugar_g=usda_data.get("sugar_g"),
                sodium_mg=usda_data.get("sodium_mg"),
                saturated_fat_g=usda_data.get("saturated_fat_g"),
            )
        else:
            values = [food.calories_kcal, food.protein_g, food.carbs_g, food.fat_g]
            nutrition_source = "ai_estimate" if any(value is not None for value in values) else "unavailable"
            protein = food.protein_g or 0.0
            carbs = food.carbs_g or 0.0
            fat = food.fat_g or 0.0
            calories = food.calories_kcal
            if calories is None and any((protein, carbs, fat)):
                calories = (4 * protein) + (4 * carbs) + (9 * fat)
            nutrition = MacroNutrients(
                calories_kcal=round(calories or 0.0, 2),
                protein_g=round(protein, 2),
                carbs_g=round(carbs, 2),
                fat_g=round(fat, 2),
            )

        calorie_min, calorie_max = self._item_calorie_range(
            food=food,
            nutrition=nutrition,
            nutrition_source=nutrition_source,
            weight_min=weight_min,
            weight_max=weight_max,
        )
        return DetectedFoodItemSchema(
            food_name=food.name,
            food_name_en=food.name_en,
            estimated_weight_g=central_weight,
            estimated_weight_min_g=weight_min,
            estimated_weight_max_g=weight_max,
            portion_description=food.portion_description,
            confidence=food.confidence,
            identification_confidence=food.identification_confidence,
            portion_confidence=food.portion_confidence,
            portion_method=food.portion_method,
            usda_fdc_id=usda_data.get("usda_fdc_id") if usda_data else None,
            usda_verified=bool(usda_data),
            nutrition_source=nutrition_source,
            source_description=usda_data.get("source_description") if usda_data else None,
            source_match_score=usda_data.get("source_match_score") if usda_data else None,
            calories_min=calorie_min,
            calories_max=calorie_max,
            nutrition=nutrition,
        )

    @staticmethod
    def _item_calorie_range(
        food: AIDetectedFoodItem,
        nutrition: MacroNutrients,
        nutrition_source: str,
        weight_min: Optional[float],
        weight_max: Optional[float],
    ) -> tuple[float, float]:
        central_calories = nutrition.calories_kcal
        central_weight = food.estimated_weight_g
        if central_calories <= 0:
            return 0.0, 0.0

        if central_weight and weight_min and weight_max:
            low = central_calories * weight_min / central_weight
            high = central_calories * weight_max / central_weight
        else:
            low, high = central_calories * 0.55, central_calories * 1.70

        if nutrition_source == "ai_estimate":
            low *= 0.70
            high *= 1.45
        elif nutrition_source == "unavailable":
            low, high = 0.0, central_calories * 2.0
        elif food.hidden_ingredients_possible:
            low *= 0.85
            high *= 1.25
        return round(max(0.0, low), 1), round(max(central_calories, high), 1)

    @staticmethod
    def _sum_nutrition(items: List[DetectedFoodItemSchema]) -> MacroNutrients:
        required = {"calories_kcal": 0.0, "protein_g": 0.0, "carbs_g": 0.0, "fat_g": 0.0}
        optional = {"fiber_g": [], "sugar_g": [], "sodium_mg": [], "saturated_fat_g": []}
        for item in items:
            if not item.nutrition:
                continue
            for field in required:
                required[field] += getattr(item.nutrition, field)
            for field in optional:
                value = getattr(item.nutrition, field)
                if value is not None:
                    optional[field].append(value)
        values = {field: round(value, 2) for field, value in required.items()}
        values.update(
            {field: round(sum(parts), 2) if parts else None for field, parts in optional.items()}
        )
        return MacroNutrients(**values)

    @staticmethod
    def _compute_confidence_interval(
        items: List[DetectedFoodItemSchema],
        language: str,
    ) -> ConfidenceInterval:
        minimum = round(sum(item.calories_min for item in items), 1)
        maximum = round(sum(item.calories_max for item in items), 1)
        item_scores = []
        for item in items:
            source_score = (
                item.source_match_score or 0.85
                if item.nutrition_source == "usda_fdc"
                else 0.45 if item.nutrition_source == "ai_estimate" else 0.1
            )
            item_scores.append(item.identification_confidence * item.portion_confidence * source_score)
        score = round(sum(item_scores) / len(item_scores), 3) if item_scores else 0.0
        if score >= 0.65:
            label = "Yüksek" if language == "tr" else "High"
        elif score >= 0.35:
            label = "Orta" if language == "tr" else "Medium"
        else:
            label = "Düşük" if language == "tr" else "Low"
        return ConfidenceInterval(
            min_calories=minimum,
            max_calories=maximum,
            overall_confidence=score,
            confidence_label=label,
        )

    @staticmethod
    def _build_analysis_notes(
        analysis: AIImageAnalysis,
        items: List[DetectedFoodItemSchema],
        language: str,
    ) -> str:
        db_count = sum(item.nutrition_source == "usda_fdc" for item in items)
        ai_count = sum(item.nutrition_source == "ai_estimate" for item in items)
        unavailable_count = sum(item.nutrition_source == "unavailable" for item in items)
        if language == "tr":
            notes = [
                "Kalori aralığı porsiyon ve besin kaynağı belirsizliği birlikte düşünülerek hesaplandı; istatistiksel olarak kalibre edilmiş bir güven aralığı değildir."
            ]
            if not analysis.reference_object_visible:
                notes.append("Bilinen ölçüde bir ölçek referansı görülmedi; porsiyon aralığı bu nedenle geniş tutuldu.")
            if db_count:
                notes.append(f"{db_count} öğe güçlü USDA FoodData Central eşleşmesiyle hesaplandı.")
            if ai_count:
                notes.append(f"{ai_count} öğede yeterli veri tabanı eşleşmesi bulunamadığı için daha geniş aralıklı AI tahmini kullanıldı.")
            if unavailable_count:
                notes.append(f"{unavailable_count} öğe için güvenilir besin değeri üretilemedi.")
        else:
            notes = [
                "The calorie range combines portion and nutrition-source uncertainty; it is not a statistically calibrated confidence interval."
            ]
            if not analysis.reference_object_visible:
                notes.append("No known-size scale reference was visible, so the portion range was kept wide.")
            if db_count:
                notes.append(f"{db_count} item(s) used a strong USDA FoodData Central match.")
            if ai_count:
                notes.append(f"{ai_count} item(s) used a wider AI estimate because no strong database match was found.")
            if unavailable_count:
                notes.append(f"No reliable nutrition value was available for {unavailable_count} item(s).")
        if analysis.analysis_notes:
            notes.append(analysis.analysis_notes)
        return " | ".join(notes)

    @staticmethod
    def _empty_result(language: str) -> dict:
        message = (
            "Görselden güvenilir bir yiyecek ve porsiyon tahmini çıkarılamadı."
            if language == "tr"
            else "No reliable food and portion estimate could be extracted from the image."
        )
        return {
            "detected_foods": [],
            "total_nutrition": MacroNutrients(calories_kcal=0, protein_g=0, carbs_g=0, fat_g=0),
            "confidence_interval": ConfidenceInterval(
                min_calories=0,
                max_calories=0,
                overall_confidence=0,
                confidence_label="N/A",
            ),
            "analysis_notes": message,
            "daily_calorie_percentage": None,
        }


calorie_calculator = CalorieCalculator()
