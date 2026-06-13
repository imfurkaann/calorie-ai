"""
CaloriAI — Analyze Endpoint
==============================
POST /api/v1/analyze — Submit a food image, get calorie analysis immediately.

Simple synchronous flow:
  1. Receive image
  2. Validate & preprocess
  3. Call AI (GPT-4o Vision)
  4. Enrich with USDA nutrition data
  5. Return result directly — no polling, no DB, no queue
"""

import time
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status

from app.core.config import settings
from app.core.exceptions import AIAnalysisError, ImageValidationError
from app.core.logging import get_logger
from app.schemas.analysis import NutritionAnalysisResult
from app.services.ai.vision_service import vision_service
from app.services.image.processor import image_processor
from app.services.nutrition.calorie_calculator import calorie_calculator

logger = get_logger(__name__)
router = APIRouter(prefix="/analyze", tags=["Analysis"])


@router.post(
    "",
    response_model=NutritionAnalysisResult,
    status_code=status.HTTP_200_OK,
    summary="Analyze a food image and get calorie breakdown",
    description="""
Upload a food image (JPEG, PNG, WebP, HEIC) and receive a detailed nutritional analysis **immediately**.

The AI will:
- Identify all food items in the image
- Count pieces and estimate portion sizes from visual cues
- Cross-reference with USDA nutritional database
- Return calories, macros, and confidence interval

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
) -> NutritionAnalysisResult:
    """
    Submit a food image for immediate calorie analysis.
    Returns the full nutritional breakdown in a single response.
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
        ai_analysis, usage = vision_service.analyze_image(
            image_bytes=processed_bytes,
            image_mime_type=mime_type,
            image_size_bytes=original_size,
            language=language,
        )
    except AIAnalysisError as exc:
        logger.error(
            "ai_analysis_failed",
            request_id=request_id,
            error=str(exc),
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"AI analizi başarısız oldu: {str(exc)}",
        ) from exc

    # ── 5. Enrich with USDA nutrition data & calculate totals ─
    calc_result = await calorie_calculator.calculate(
        ai_analysis=ai_analysis,
        language=language,
    )

    # ── 6. Build and return the result ────────────────────────
    elapsed_ms = int((time.monotonic() - start_time) * 1000)
    model_used = usage.get("model_used", settings.AI_PRIMARY_MODEL)

    logger.info(
        "analysis_completed",
        request_id=request_id,
        processing_time_ms=elapsed_ms,
        food_items_detected=len(ai_analysis.detected_foods),
        total_calories=calc_result["total_nutrition"].calories_kcal,
        model_used=model_used,
        usda_verified=sum(1 for f in calc_result["detected_foods"] if f.usda_verified),
    )

    return NutritionAnalysisResult(
        detected_foods=calc_result["detected_foods"],
        total_nutrition=calc_result["total_nutrition"],
        confidence_interval=calc_result["confidence_interval"],
        model_used=model_used,
        processing_time_ms=elapsed_ms,
        analysis_notes=calc_result.get("analysis_notes"),
        analyzed_at=datetime.now(tz=timezone.utc),
    )
