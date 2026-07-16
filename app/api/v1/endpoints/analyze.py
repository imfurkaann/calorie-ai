"""Synchronous image-analysis endpoint."""

import time
import uuid
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status

from app.core.config import settings
from app.core.exceptions import AIAnalysisError, ImageValidationError
from app.core.logging import get_logger
from app.schemas.analysis import AnalysisResponse, FoodItemResponse
from app.services.ai.vision_service import vision_service
from app.services.image.processor import image_processor
from app.services.nutrition.calorie_calculator import calorie_calculator

logger = get_logger(__name__)
router = APIRouter(prefix="/analyze", tags=["Analysis"])


@router.post(
    "",
    response_model=AnalysisResponse,
    status_code=status.HTTP_200_OK,
    summary="Görselden yiyecek ve kalori aralığı tahmini",
    description=(
        "JPEG, PNG, WebP veya HEIC/HEIF görselini analiz eder. Yemek, içecek, "
        "ambalaj, besin etiketi, menü, tarif ve malzeme görsellerini sınıflandırır. "
        "Tek fotoğraftan porsiyon ölçümü belirsiz olduğundan merkezi tahminle birlikte "
        "açık bir alt/üst aralık döndürür."
    ),
)
async def analyze_food_image(
    image: UploadFile = File(
        ...,
        description="JPEG, PNG, WebP veya HEIC/HEIF görseli",
    ),
    language: str = Form(
        default="tr",
        description="Yanıt dili: tr veya en",
    ),
    meal_context: Optional[str] = Form(
        default=None,
        description="İsteğe bağlı porsiyon, tarif, marka veya ambalaj bilgisi",
    ),
) -> AnalysisResponse:
    request_id = str(uuid.uuid4())[:8]
    start_time = time.monotonic()

    if language not in {"tr", "en"}:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="language yalnızca 'tr' veya 'en' olabilir.",
        )
    if meal_context is not None:
        meal_context = meal_context.strip() or None
        if meal_context and len(meal_context) > 1000:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="meal_context en fazla 1000 karakter olabilir.",
            )

    # Read only one byte beyond the configured limit; do not buffer an
    # arbitrarily large upload before rejecting it.
    image_bytes = await image.read(settings.max_image_size_bytes + 1)
    if not image_bytes:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Boş dosya alındı. Lütfen geçerli bir görsel yükleyin.",
        )
    if len(image_bytes) > settings.max_image_size_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Görsel çok büyük. Maksimum boyut: {settings.MAX_IMAGE_SIZE_MB}MB",
        )

    logger.info(
        "analysis_request_received",
        request_id=request_id,
        image_size_kb=len(image_bytes) // 1024,
        content_type=image.content_type,
        language=language,
        context_supplied=bool(meal_context),
    )

    try:
        processed_bytes, mime_type, _original_size = image_processor.validate_and_preprocess(
            file_bytes=image_bytes,
            declared_content_type=image.content_type,
        )
    except ImageValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    try:
        ai_analysis, usage = await vision_service.analyze_image(
            image_bytes=processed_bytes,
            image_mime_type=mime_type,
            image_size_bytes=len(processed_bytes),
            language=language,
            meal_context=meal_context,
        )
    except AIAnalysisError as exc:
        logger.error("ai_analysis_failed", request_id=request_id, error=str(exc))
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"AI analizi başarısız oldu: {exc}",
        ) from exc

    calc_result = await calorie_calculator.calculate(
        ai_analysis=ai_analysis,
        language=language,
    )

    foods: list[FoodItemResponse] = []
    for ai_food, enriched in zip(
        ai_analysis.detected_foods,
        calc_result["detected_foods"],
        strict=True,
    ):
        nutrition = enriched.nutrition
        foods.append(
            FoodItemResponse(
                name=enriched.food_name,
                name_en=enriched.food_name_en,
                count=ai_food.count,
                size_category=ai_food.size_category,
                plate_fill_percentage=ai_food.plate_fill_percentage,
                estimated_weight_g=enriched.estimated_weight_g,
                estimated_weight_min_g=enriched.estimated_weight_min_g,
                estimated_weight_max_g=enriched.estimated_weight_max_g,
                portion_description=enriched.portion_description or "",
                confidence=enriched.confidence,
                identification_confidence=enriched.identification_confidence,
                portion_confidence=enriched.portion_confidence,
                portion_method=enriched.portion_method,
                preparation_method=ai_food.preparation_method,
                is_beverage=ai_food.is_beverage,
                hidden_ingredients_possible=ai_food.hidden_ingredients_possible,
                usda_verified=enriched.usda_verified,
                nutrition_source=enriched.nutrition_source,
                source_description=enriched.source_description,
                source_match_score=enriched.source_match_score,
                calories_kcal=round(nutrition.calories_kcal, 1) if nutrition else 0.0,
                calories_min=enriched.calories_min,
                calories_max=enriched.calories_max,
                protein_g=round(nutrition.protein_g, 1) if nutrition else 0.0,
                carbs_g=round(nutrition.carbs_g, 1) if nutrition else 0.0,
                fat_g=round(nutrition.fat_g, 1) if nutrition else 0.0,
            )
        )

    elapsed_ms = int((time.monotonic() - start_time) * 1000)
    model_used = usage.get("model_used")
    logger.info(
        "analysis_completed",
        request_id=request_id,
        processing_time_ms=elapsed_ms,
        food_items_detected=len(foods),
        is_food_image=ai_analysis.is_food_image,
        model_used=model_used,
        escalated=usage.get("escalated", False),
    )

    return AnalysisResponse(
        detected_foods=foods,
        total_nutrition=calc_result.get("total_nutrition"),
        confidence_interval=calc_result.get("confidence_interval"),
        daily_calorie_percentage=calc_result.get("daily_calorie_percentage"),
        image_quality=ai_analysis.image_quality,
        input_type=ai_analysis.input_type,
        scene_confidence=ai_analysis.scene_confidence,
        is_food_image=ai_analysis.is_food_image,
        plate_visible=ai_analysis.plate_visible,
        reference_object_visible=ai_analysis.reference_object_visible,
        needs_user_input=ai_analysis.needs_user_input,
        clarifying_questions=ai_analysis.clarifying_questions,
        overall_meal_type=ai_analysis.overall_meal_type,
        analysis_notes=calc_result.get("analysis_notes"),
        model_used=model_used,
        model_escalated=bool(usage.get("escalated")),
        processing_time_ms=elapsed_ms,
        prompt_tokens=int(usage.get("prompt_tokens", 0)),
        completion_tokens=int(usage.get("completion_tokens", 0)),
        estimated_ai_cost_usd=usage.get("estimated_ai_cost_usd"),
    )
