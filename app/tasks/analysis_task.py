"""
CaloriAI — Main Food Analysis Task
=====================================
This is the core Celery task that orchestrates the entire
food image analysis pipeline:

1. Validate and preprocess the image
2. Compute perceptual hash (check for duplicates)
3. Run AI vision analysis (GPT-4o / Gemini)
4. Enrich results with USDA nutritional data
5. Calculate confidence intervals
6. Persist results to PostgreSQL
7. Cache results in Redis

The task is designed to be idempotent (safe to retry).
"""

import asyncio
import time
import uuid
from datetime import datetime, timezone
from typing import Optional

from celery import Task
from celery.exceptions import SoftTimeLimitExceeded
from celery.utils.log import get_task_logger

from app.core.config import settings
from app.core.exceptions import AIAnalysisError, ImageValidationError
from app.db.models import AnalysisStatus, DetectedFoodItem, FoodAnalysis
from app.services.ai.vision_service import vision_service
from app.services.image.hasher import compute_phash
from app.services.image.processor import image_processor
from app.services.nutrition.calorie_calculator import calorie_calculator
from app.tasks.celery_app import celery_app

logger = get_task_logger(__name__)


def _run_async(coro):
    """Run a coroutine synchronously in a Celery task context."""
    import threading

    try:
        # Check if there is already a running event loop in this thread
        asyncio.get_running_loop()
        
        # If there is a running loop, run the coroutine in a new thread
        # so it gets its own event loop and doesn't conflict.
        result = [None]
        exception = [None]

        def worker():
            try:
                # asyncio.run automatically creates and manages a new event loop
                result[0] = asyncio.run(coro)
            except Exception as e:
                exception[0] = e

        thread = threading.Thread(target=worker)
        thread.start()
        thread.join()

        if exception[0]:
            raise exception[0]
        return result[0]

    except RuntimeError:
        # No running loop in this thread, we can run it here
        try:
            loop = asyncio.get_event_loop()
            if loop.is_closed():
                raise RuntimeError("Event loop is closed")
            return loop.run_until_complete(coro)
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            return loop.run_until_complete(coro)


class AnalysisTask(Task):
    """
    Custom Task class that handles database session lifecycle.
    Ensures DB connections are properly managed within Celery workers.
    """
    abstract = True

    def on_failure(self, exc, task_id, args, kwargs, einfo):
        """Called when the task raises an unhandled exception."""
        logger.error(
            f"Task {task_id} failed with {type(exc).__name__}: {exc}",
            exc_info=einfo,
        )
        # Update DB status to FAILED
        _run_async(_mark_analysis_failed(
            task_id=kwargs.get("task_id", task_id),
            error_message=str(exc)[:1000],
        ))


@celery_app.task(
    bind=True,
    base=AnalysisTask,
    name="app.tasks.analysis_task.analyze_food_image",
    max_retries=settings.CELERY_TASK_MAX_RETRIES,
    default_retry_delay=10,
    autoretry_for=(AIAnalysisError,),
    retry_backoff=True,
    retry_backoff_max=60,
)
def analyze_food_image(
    self,
    task_id: str,
    image_bytes_hex: str,
    declared_content_type: str,
    language: str = "tr",
    meal_context: Optional[str] = None,
    user_id: Optional[str] = None,
    user_weight_kg: Optional[float] = None,
) -> dict:
    """
    Main analysis task. Called by the FastAPI endpoint.

    Args:
        task_id: The pre-generated task UUID (for status polling).
        image_bytes_hex: Image bytes encoded as hex string (JSON-serializable).
        declared_content_type: Content-Type from upload request.
        language: Response language ('tr' or 'en').
        meal_context: Optional meal type hint from user.
        user_id: Optional user ID for history tracking.
        user_weight_kg: Optional user weight for personalization.

    Returns:
        Final analysis result dictionary.
    """
    start_time = time.monotonic()
    logger.info(f"Analysis task started: {task_id}")

    # Decode image bytes from hex
    image_bytes = bytes.fromhex(image_bytes_hex)

    try:
        # ── Step 1: Update status to PROCESSING ──────────────
        _run_async(_update_analysis_status(
            task_id=task_id,
            status=AnalysisStatus.PROCESSING,
        ))

        # ── Step 2: Image Validation & Preprocessing ──────────
        logger.info(f"[{task_id}] Preprocessing image...")
        processed_bytes, mime_type, original_size = (
            image_processor.validate_and_preprocess(
                file_bytes=image_bytes,
                declared_content_type=declared_content_type,
            )
        )

        # ── Step 3: Perceptual Hash (Duplicate Detection) ─────
        image_hash = compute_phash(processed_bytes)
        logger.info(f"[{task_id}] Image hash: {image_hash[:16]}...")

        # ── Step 4: AI Vision Analysis ────────────────────────
        logger.info(f"[{task_id}] Running AI vision analysis...")
        ai_analysis, ai_usage = vision_service.analyze_image(
            image_bytes=processed_bytes,
            image_mime_type=mime_type,
            image_size_bytes=original_size,
            language=language,
            meal_context=meal_context,
        )

        # ── Step 5: Nutrition Calculation ─────────────────────
        logger.info(f"[{task_id}] Calculating nutrition values...")
        nutrition_result = _run_async(
            calorie_calculator.calculate(
                ai_analysis=ai_analysis,
                language=language,
                user_weight_kg=user_weight_kg,
            )
        )

        # ── Step 6: Build Final Result ────────────────────────
        elapsed_ms = int((time.monotonic() - start_time) * 1000)
        final_result = {
            "analysis_id": task_id,
            "task_id": task_id,
            "status": "completed",
            "detected_foods": [
                item.model_dump() for item in nutrition_result["detected_foods"]
            ],
            "total_nutrition": nutrition_result["total_nutrition"].model_dump(),
            "confidence_interval": nutrition_result["confidence_interval"].model_dump(),
            "model_used": ai_usage.get("model_used", settings.AI_PRIMARY_MODEL),
            "processing_time_ms": elapsed_ms,
            "analysis_notes": nutrition_result.get("analysis_notes"),
            "daily_calorie_percentage": nutrition_result.get("daily_calorie_percentage"),
            "created_at": datetime.now(tz=timezone.utc).isoformat(),
            "completed_at": datetime.now(tz=timezone.utc).isoformat(),
        }

        # ── Step 7: Persist to Database ───────────────────────
        _run_async(_persist_completed_analysis(
            task_id=task_id,
            final_result=final_result,
            ai_usage=ai_usage,
            image_hash=image_hash,
            image_size_bytes=original_size,
            image_format=mime_type,
            nutrition_result=nutrition_result,
        ))

        logger.info(
            f"[{task_id}] Analysis complete. "
            f"Calories: {nutrition_result['total_nutrition'].calories_kcal:.0f} kcal | "
            f"Items: {len(nutrition_result['detected_foods'])} | "
            f"Time: {elapsed_ms}ms"
        )

        return final_result

    except SoftTimeLimitExceeded:
        logger.error(f"[{task_id}] Task exceeded soft time limit!")
        _run_async(_mark_analysis_failed(
            task_id=task_id,
            error_message="Analysis timed out. Please try again.",
        ))
        raise

    except ImageValidationError as exc:
        # Don't retry image validation errors — they're client errors
        _run_async(_mark_analysis_failed(
            task_id=task_id,
            error_message=exc.message,
        ))
        return {
            "task_id": task_id,
            "status": "failed",
            "error": exc.message,
            "error_code": exc.error_code,
        }

    except AIAnalysisError as exc:
        # These can be retried (transient AI failures)
        logger.warning(f"[{task_id}] AI error (attempt {self.request.retries + 1}): {exc.message}")
        raise self.retry(exc=exc, countdown=10 * (2 ** self.request.retries))


# ──────────────────────────────────────────────────────────────
# Database Helper Coroutines
# ──────────────────────────────────────────────────────────────

async def _update_analysis_status(task_id: str, status: AnalysisStatus) -> None:
    """Update the analysis status in the database."""
    from sqlalchemy import update
    from app.db.base import AsyncSessionFactory

    async with AsyncSessionFactory() as session:
        await session.execute(
            update(FoodAnalysis)
            .where(FoodAnalysis.task_id == task_id)
            .values(status=status)
        )
        await session.commit()


async def _mark_analysis_failed(task_id: str, error_message: str) -> None:
    """Mark an analysis as failed with an error message."""
    from sqlalchemy import update
    from app.db.base import AsyncSessionFactory

    async with AsyncSessionFactory() as session:
        await session.execute(
            update(FoodAnalysis)
            .where(FoodAnalysis.task_id == task_id)
            .values(
                status=AnalysisStatus.FAILED,
                error_message=error_message,
                completed_at=datetime.now(tz=timezone.utc),
            )
        )
        await session.commit()


async def _persist_completed_analysis(
    task_id: str,
    final_result: dict,
    ai_usage: dict,
    image_hash: str,
    image_size_bytes: int,
    image_format: str,
    nutrition_result: dict,
) -> None:
    """Persist the completed analysis and all detected food items to the database."""
    from sqlalchemy import update, select
    from app.db.base import AsyncSessionFactory

    total_nutrition = nutrition_result["total_nutrition"]

    async with AsyncSessionFactory() as session:
        # Update the main analysis record
        await session.execute(
            update(FoodAnalysis)
            .where(FoodAnalysis.task_id == task_id)
            .values(
                status=AnalysisStatus.COMPLETED,
                image_hash=image_hash,
                image_size_bytes=image_size_bytes,
                image_format=image_format,
                model_used=ai_usage.get("model_used"),
                processing_time_ms=final_result.get("processing_time_ms"),
                ai_prompt_tokens=ai_usage.get("prompt_tokens"),
                ai_completion_tokens=ai_usage.get("completion_tokens"),
                total_calories=total_nutrition.calories_kcal,
                confidence_score=nutrition_result["confidence_interval"].overall_confidence,
                confidence_min_calories=nutrition_result["confidence_interval"].min_calories,
                confidence_max_calories=nutrition_result["confidence_interval"].max_calories,
                final_result=final_result,
                completed_at=datetime.now(tz=timezone.utc),
            )
        )

        # Get the analysis ID for foreign key
        result = await session.execute(
            select(FoodAnalysis.id).where(FoodAnalysis.task_id == task_id)
        )
        analysis_id = result.scalar_one_or_none()

        if analysis_id:
            # Insert individual food items
            for item in nutrition_result["detected_foods"]:
                food_item = DetectedFoodItem(
                    analysis_id=analysis_id,
                    food_name=item.food_name,
                    food_name_en=item.food_name_en,
                    usda_fdc_id=item.usda_fdc_id,
                    usda_verified=item.usda_verified,
                    estimated_weight_g=item.estimated_weight_g,
                    portion_description=item.portion_description,
                    confidence=item.confidence,
                    calories_kcal=item.nutrition.calories_kcal if item.nutrition else None,
                    protein_g=item.nutrition.protein_g if item.nutrition else None,
                    carbs_g=item.nutrition.carbs_g if item.nutrition else None,
                    fat_g=item.nutrition.fat_g if item.nutrition else None,
                    fiber_g=item.nutrition.fiber_g if item.nutrition else None,
                    sugar_g=item.nutrition.sugar_g if item.nutrition else None,
                    sodium_mg=item.nutrition.sodium_mg if item.nutrition else None,
                )
                session.add(food_item)

        await session.commit()
