"""
CaloriAI — Calorie Calculation Engine
=======================================
Aggregates nutritional data from AI detection and USDA verification
to produce a final, scientifically grounded calorie estimate with
confidence intervals.

The calculation pipeline:
1. Take AI-detected food items with portion estimates
2. Look up each item in USDA FDC database
3. Scale nutrients to estimated portion size
4. Sum up totals across all items
5. Apply uncertainty adjustments for confidence intervals
"""

import asyncio
from typing import List, Optional

from app.core.logging import get_logger
from app.schemas.analysis import (
    ConfidenceInterval,
    DetectedFoodItemSchema,
    MacroNutrients,
)
from app.services.ai.structured_output import AIDetectedFoodItem, AIImageAnalysis
from app.services.nutrition.usda_client import usda_client

logger = get_logger(__name__)

# Uncertainty multipliers for confidence intervals
# Lower AI confidence = wider uncertainty band
_UNCERTAINTY_FACTORS = {
    "high": 0.10,   # ±10% for confidence > 0.85
    "medium": 0.20, # ±20% for confidence 0.60-0.85
    "low": 0.35,    # ±35% for confidence < 0.60
}

# Estimated daily calorie needs per kg body weight (general guideline)
# Based on moderate activity level
_KCAL_PER_KG = 33.0


class CalorieCalculator:
    """
    Orchestrates the full nutrition calculation pipeline.
    Combines AI vision output with USDA database verification.
    """

    async def calculate(
        self,
        ai_analysis: AIImageAnalysis,
        language: str = "tr",
        user_weight_kg: Optional[float] = None,
    ) -> dict:
        """
        Main calculation entry point.

        Args:
            ai_analysis: Structured output from the VisionService.
            language: Language for display names.
            user_weight_kg: Optional weight of the user in kg to calculate daily needs percentage.

        Returns:
            Dictionary containing all calculated nutrition data.
        """
        if not ai_analysis.is_food_image or not ai_analysis.detected_foods:
            return self._empty_result(language)

        # Concurrently look up all detected foods in USDA
        enriched_items = await self._enrich_all_with_usda(ai_analysis.detected_foods)

        # Aggregate totals
        total_nutrition = self._sum_nutrition(enriched_items)

        # Calculate confidence interval — pass visual quality signals
        avg_confidence = (
            sum(item.confidence for item in ai_analysis.detected_foods)
            / len(ai_analysis.detected_foods)
        )
        # Check if all items have explicit piece counts (better portion accuracy)
        all_items_have_count = all(
            getattr(food, "count", None) is not None
            for food in ai_analysis.detected_foods
        )
        confidence_interval = self._compute_confidence_interval(
            total_calories=total_nutrition.calories_kcal,
            overall_confidence=avg_confidence,
            image_quality=ai_analysis.image_quality,
            reference_object_visible=ai_analysis.reference_object_visible,
            all_items_have_count=all_items_have_count,
        )

        # Build analysis notes
        notes = self._build_analysis_notes(
            ai_analysis=ai_analysis,
            enriched_items=enriched_items,
            language=language,
        )

        # Calculate daily calorie percentage based on user weight
        daily_calorie_percentage = None
        if user_weight_kg and user_weight_kg > 0:
            daily_needs = user_weight_kg * _KCAL_PER_KG
            daily_calorie_percentage = round((total_nutrition.calories_kcal / daily_needs) * 100, 2)

        return {
            "detected_foods": enriched_items,
            "total_nutrition": total_nutrition,
            "confidence_interval": confidence_interval,
            "analysis_notes": notes,
            "daily_calorie_percentage": daily_calorie_percentage,
        }


    async def _enrich_all_with_usda(
        self,
        ai_foods: List[AIDetectedFoodItem],
    ) -> List[DetectedFoodItemSchema]:
        """
        Enrich all AI-detected food items with USDA data.
        Uses a semaphore to execute requests sequentially with a small delay,
        preventing USDA API / gateway concurrency and rate limit blocks (HTTP 400).
        """
        semaphore = asyncio.Semaphore(1)

        async def _enrich_with_sem_and_delay(food):
            async with semaphore:
                result = await self._enrich_single_food(food)
                # Wait 0.5 seconds between sequential requests to stay within WAF concurrency limits
                await asyncio.sleep(0.5)
                return result

        tasks = [_enrich_with_sem_and_delay(food) for food in ai_foods]
        return await asyncio.gather(*tasks)


    async def _enrich_single_food(
        self,
        ai_food: AIDetectedFoodItem,
    ) -> DetectedFoodItemSchema:
        """
        Enrich a single AI-detected food with USDA nutritional data.

        Key improvement: the AI now provides a visually-derived estimated_weight_g
        (based on piece count × size category × reference objects), so we pass that
        exact weight to USDA for accurate scaling rather than defaulting to 100g.

        Falls back to AI macro estimates if USDA lookup fails.
        """
        usda_data = None
        usda_verified = False

        # Use the AI's visually-estimated weight; fall back to 100g only if truly absent
        visual_weight_g = ai_food.estimated_weight_g or 100.0

        logger.debug(
            "enriching_food_item",
            food_name=ai_food.name,
            food_name_en=ai_food.name_en,
            count=ai_food.count,
            size_category=ai_food.size_category,
            visual_weight_g=visual_weight_g,
            plate_fill_pct=ai_food.plate_fill_percentage,
        )

        try:
            lookup_name = ai_food.name_en or ai_food.name
            usda_data = await usda_client.get_nutrients_for_food(
                food_name_en=lookup_name,
                weight_g=visual_weight_g,  # Use actual visual weight, not 100g
            )
            if usda_data:
                usda_verified = True
        except Exception as exc:
            logger.warning(
                "usda_enrichment_failed",
                food_name=ai_food.name_en,
                error=str(exc),
            )

        # Build nutrition: prefer USDA (scientifically verified), fall back to AI estimates
        if usda_data:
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
            # AI estimated macros (calculated by model based on visual portion)
            nutrition = MacroNutrients(
                calories_kcal=ai_food.calories_kcal if ai_food.calories_kcal is not None else 0.0,
                protein_g=ai_food.protein_g if ai_food.protein_g is not None else 0.0,
                carbs_g=ai_food.carbs_g if ai_food.carbs_g is not None else 0.0,
                fat_g=ai_food.fat_g if ai_food.fat_g is not None else 0.0,
                fiber_g=None,
                sugar_g=None,
                sodium_mg=None,
                saturated_fat_g=None,
            )

        return DetectedFoodItemSchema(
            food_name=ai_food.name,
            food_name_en=ai_food.name_en,
            estimated_weight_g=visual_weight_g,
            portion_description=ai_food.portion_description,
            confidence=ai_food.confidence,
            usda_fdc_id=usda_data.get("usda_fdc_id") if usda_data else None,
            usda_verified=usda_verified,
            nutrition=nutrition,
        )

    def _sum_nutrition(
        self,
        items: List[DetectedFoodItemSchema],
    ) -> MacroNutrients:
        """Sum all nutritional values across all detected food items."""
        totals = {
            "calories_kcal": 0.0,
            "protein_g": 0.0,
            "carbs_g": 0.0,
            "fat_g": 0.0,
            "fiber_g": 0.0,
            "sugar_g": 0.0,
            "sodium_mg": 0.0,
            "saturated_fat_g": 0.0,
        }

        for item in items:
            if item.nutrition:
                totals["calories_kcal"] += item.nutrition.calories_kcal
                totals["protein_g"] += item.nutrition.protein_g
                totals["carbs_g"] += item.nutrition.carbs_g
                totals["fat_g"] += item.nutrition.fat_g
                if item.nutrition.fiber_g:
                    totals["fiber_g"] += item.nutrition.fiber_g
                if item.nutrition.sugar_g:
                    totals["sugar_g"] += item.nutrition.sugar_g
                if item.nutrition.sodium_mg:
                    totals["sodium_mg"] += item.nutrition.sodium_mg
                if item.nutrition.saturated_fat_g:
                    totals["saturated_fat_g"] += item.nutrition.saturated_fat_g

        return MacroNutrients(**{k: round(v, 2) for k, v in totals.items()})

    def _compute_confidence_interval(
        self,
        total_calories: float,
        overall_confidence: float,
        image_quality: str,
        reference_object_visible: bool = False,
        all_items_have_count: bool = False,
    ) -> ConfidenceInterval:
        """
        Calculate the calorie confidence interval based on detection quality.

        Now accounts for:
        - Image quality (existing)
        - Whether reference objects were visible (new: helps portion accuracy)
        - Whether all items have explicit piece counts (new: direct counting = less uncertainty)
        """
        # Base quality modifier
        quality_modifier = {"excellent": 1.0, "good": 0.95, "fair": 0.85, "poor": 0.70}
        adjusted_confidence = overall_confidence * quality_modifier.get(image_quality, 0.85)

        # Boost confidence if reference objects were present (fork, spoon, etc.)
        # — model had scale references to work with
        if reference_object_visible:
            adjusted_confidence = min(1.0, adjusted_confidence * 1.05)

        # Boost confidence if all items had explicit piece counts
        # — counting is more reliable than volume estimation
        if all_items_have_count:
            adjusted_confidence = min(1.0, adjusted_confidence * 1.03)

        # Select uncertainty factor based on adjusted confidence
        if adjusted_confidence >= 0.85:
            uncertainty = _UNCERTAINTY_FACTORS["high"]
            label = "Yüksek"
        elif adjusted_confidence >= 0.60:
            uncertainty = _UNCERTAINTY_FACTORS["medium"]
            label = "Orta"
        else:
            uncertainty = _UNCERTAINTY_FACTORS["low"]
            label = "Düşük"

        margin = total_calories * uncertainty

        return ConfidenceInterval(
            min_calories=max(0.0, round(total_calories - margin, 1)),
            max_calories=round(total_calories + margin, 1),
            overall_confidence=round(adjusted_confidence, 3),
            confidence_label=label,
        )

    def _build_analysis_notes(
        self,
        ai_analysis: AIImageAnalysis,
        enriched_items: List[DetectedFoodItemSchema],
        language: str,
    ) -> Optional[str]:
        """Build informative notes about the analysis quality and limitations."""
        notes = []

        usda_verified_count = sum(1 for item in enriched_items if item.usda_verified)
        total_count = len(enriched_items)

        # Reference object note
        if not ai_analysis.reference_object_visible:
            notes.append(
                "Görselde ölçek referansı (çatal, kaşık, el vb.) bulunamadı. "
                "Porsiyon tahmini standart tabak boyutuna (26cm) göre yapıldı."
            )
        else:
            notes.append(
                "Görseldeki referans nesneler kullanılarak porsiyon boyutları kalibre edildi."
            )

        # Image quality note
        if ai_analysis.image_quality in ("fair", "poor"):
            notes.append(
                f"Görüntü kalitesi '{ai_analysis.image_quality}' seviyesinde. "
                "Daha net bir fotoğraf daha doğru sonuç verir."
            )

        # USDA verification note
        if usda_verified_count < total_count:
            unverified = total_count - usda_verified_count
            notes.append(
                f"{unverified}/{total_count} yiyecek için USDA veritabanı yerine "
                "AI tahmini kullanıldı."
            )
        elif usda_verified_count == total_count and total_count > 0:
            notes.append(
                "Tüm yiyecekler USDA veritabanıyla doğrulandı."
            )

        # AI analysis notes (from model itself)
        if ai_analysis.analysis_notes:
            notes.append(ai_analysis.analysis_notes)

        notes.append(
            "Kalori değerleri görsel tahminidir. Kesin ölçüm için tartım önerilir."
        )

        return " | ".join(notes) if notes else None

    def _empty_result(self, language: str) -> dict:
        """Return an empty result when no food is detected."""
        return {
            "detected_foods": [],
            "total_nutrition": MacroNutrients(
                calories_kcal=0, protein_g=0, carbs_g=0, fat_g=0
            ),
            "confidence_interval": ConfidenceInterval(
                min_calories=0,
                max_calories=0,
                overall_confidence=0,
                confidence_label="N/A",
            ),
            "analysis_notes": "Görselde yiyecek tespit edilemedi. Lütfen yemek içeren net bir fotoğraf gönderin.",
            "daily_calorie_percentage": None,
        }


# Module-level singleton
calorie_calculator = CalorieCalculator()
