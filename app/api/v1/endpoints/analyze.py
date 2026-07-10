"""
CaloriAI — Analyze Endpoint
==============================
POST /api/v1/analyze — Submit a food image, get calorie analysis immediately.

Flow:
  1. Receive image
  2. Validate & preprocess
  3. Call GPT-4o Vision (portion counting + food ID)
  4. Enrich each food item with USDA nutrition data
  5. Assemble flat response matching web client schema
  6. Return immediately — no polling, no DB, no queue
"""

import time
import uuid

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
    summary="Analyze a food image and get calorie breakdown",
    description="""
Upload a food image (JPEG, PNG, WebP, HEIC) and receive a detailed nutritional analysis **immediately**.

The AI will:
- Identify all food items visible in the image
- Count exact pieces and classify sizes (small / medium / large)
- Estimate plate fill percentage for each item
- Cross-reference with USDA nutritional database for accurate calories
- Return flat, ready-to-use JSON matching the web client schema

**Supported formats:** JPEG, PNG, WebP, HEIC/HEIF
**Max file size:** 10MB
**Processing time:** ~5–10 seconds
    """,
)
async def analyze_food_image(
    image: UploadFile = File(
        ...,
        description="Food image file. Supported: JPEG, PNG, WebP, HEIC",
    ),
    language: str = Form(
        default="tr",
        description="Response language: 'tr' (Turkish) or 'en' (English)",
    ),
) -> AnalysisResponse:
    """
    Submit a food image for immediate calorie analysis.
    Returns a flat JSON response ready for the web client — no further transformation needed.
    """
    request_id = str(uuid.uuid4())[:8]
    start_time = time.monotonic()

    # ── 1. Read & pre-validate image bytes ────────────────────
    image_bytes = await image.read()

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

    # ── 2. Validate language ───────────────────────────────────
    if language not in ("tr", "en"):
        language = "tr"

    logger.info(
        "analysis_request_received",
        request_id=request_id,
        image_size_kb=len(image_bytes) // 1024,
        content_type=image.content_type,
        language=language,
    )

    # ── 3. Process image (validate, strip EXIF, resize) ───────
    try:
        processed_bytes, mime_type, original_size = image_processor.validate_and_preprocess(
            file_bytes=image_bytes,
            declared_content_type=image.content_type,
        )
    except ImageValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    # ── 4. Run AI vision analysis ─────────────────────────────
    try:
        ai_analysis, usage = await vision_service.analyze_image(
            image_bytes=processed_bytes,
            image_mime_type=mime_type,
            image_size_bytes=original_size,
            language=language,
        )
    except AIAnalysisError as exc:
        logger.error("ai_analysis_failed", request_id=request_id, error=str(exc))
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"AI analizi başarısız oldu: {str(exc)}",
        ) from exc

    # ── 5. Enrich with USDA nutrition data ────────────────────
    calc_result = await calorie_calculator.calculate(
        ai_analysis=ai_analysis,
        language=language,
    )

    # ── 6. Assemble flat response matching web client schema ──
    # Zip AI items (for visual fields) with enriched items (for nutrition values)
    flat_foods: list[FoodItemResponse] = []
    for ai_food, enriched in zip(ai_analysis.detected_foods, calc_result["detected_foods"]):
        nutrition = enriched.nutrition

        flat_foods.append(FoodItemResponse(
            name=enriched.food_name,
            name_en=enriched.food_name_en,
            count=ai_food.count,
            size_category=ai_food.size_category,
            plate_fill_percentage=ai_food.plate_fill_percentage,
            estimated_weight_g=enriched.estimated_weight_g,
            portion_description=enriched.portion_description or "",
            confidence=enriched.confidence,
            preparation_method=ai_food.preparation_method,
            is_beverage=ai_food.is_beverage,
            usda_verified=enriched.usda_verified,
            # Nutrition: USDA-verified if available, AI fallback otherwise
            calories_kcal=round(nutrition.calories_kcal, 1) if nutrition else 0.0,
            protein_g=round(nutrition.protein_g, 1) if nutrition else 0.0,
            carbs_g=round(nutrition.carbs_g, 1) if nutrition else 0.0,
            fat_g=round(nutrition.fat_g, 1) if nutrition else 0.0,
        ))

    elapsed_ms = int((time.monotonic() - start_time) * 1000)

    logger.info(
        "analysis_completed",
        request_id=request_id,
        processing_time_ms=elapsed_ms,
        food_items_detected=len(flat_foods),
        is_food_image=ai_analysis.is_food_image,
        model_used=usage.get("model_used", settings.AI_PRIMARY_MODEL),
    )

    return AnalysisResponse(
        detected_foods=flat_foods,
        total_nutrition=calc_result.get("total_nutrition"),
        confidence_interval=calc_result.get("confidence_interval"),
        daily_calorie_percentage=calc_result.get("daily_calorie_percentage"),
        image_quality=ai_analysis.image_quality,
        is_food_image=ai_analysis.is_food_image,
        plate_visible=ai_analysis.plate_visible,
        reference_object_visible=ai_analysis.reference_object_visible,
        overall_meal_type=ai_analysis.overall_meal_type,
        analysis_notes=calc_result.get("analysis_notes"),
    )
