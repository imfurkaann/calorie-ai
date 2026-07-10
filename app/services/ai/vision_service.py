"""
CaloriAI — Vision AI Service
==============================
Core service that orchestrates the entire AI analysis pipeline:
1. Select the optimal model (cheap vs. primary)
2. Call the AI via LiteLLM (with automatic fallback)
3. Parse and validate the structured response
4. Handle retries with exponential backoff

LiteLLM provides a unified interface across OpenAI, Gemini, and Anthropic,
automatically handling fallbacks when providers are unavailable.
"""

import asyncio
import base64
import json
import time
from typing import Optional

import litellm
from litellm import completion
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.core.config import settings
from app.core.exceptions import AIAnalysisError
from app.core.logging import get_logger
from app.services.ai.model_router import ModelSelection, model_router
from app.services.ai.prompt_templates import SYSTEM_PROMPT, build_analysis_prompt
from app.services.ai.structured_output import AIImageAnalysis

logger = get_logger(__name__)

# Configure LiteLLM
litellm.set_verbose = settings.is_development
litellm.drop_params = True  # Silently ignore unsupported params per provider


class VisionService:
    """
    Orchestrates AI-powered food image analysis.
    Handles model selection, API calls, retries, and response parsing.
    """

    def __init__(self):
        self._setup_litellm()

    def _setup_litellm(self) -> None:
        """Configure LiteLLM API keys and fallback routing."""
        import os
        os.environ["OPENAI_API_KEY"] = settings.OPENAI_API_KEY
        if settings.GEMINI_API_KEY:
            os.environ["GEMINI_API_KEY"] = settings.GEMINI_API_KEY
        if settings.ANTHROPIC_API_KEY:
            os.environ["ANTHROPIC_API_KEY"] = settings.ANTHROPIC_API_KEY

    def _encode_image_to_base64(self, image_bytes: bytes) -> str:
        """Encode image bytes to base64 string for API transmission."""
        return base64.b64encode(image_bytes).decode("utf-8")

    def _build_messages(
        self,
        image_bytes: bytes,
        image_mime_type: str,
        language: str,
    ) -> list[dict]:
        """
        Build the messages array for the vision API call.
        Follows OpenAI's vision message format (compatible with LiteLLM).
        """
        b64_image = self._encode_image_to_base64(image_bytes)
        user_prompt = build_analysis_prompt(
            language=language,
        )

        return [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:{image_mime_type};base64,{b64_image}",
                            "detail": "high",  # High detail for better portion estimation
                        },
                    },
                    {
                        "type": "text",
                        "text": user_prompt,
                    },
                ],
            },
        ]

    @retry(
        retry=retry_if_exception_type((litellm.RateLimitError, litellm.Timeout)),
        stop=stop_after_attempt(settings.AI_MAX_RETRIES),
        wait=wait_exponential(
            multiplier=settings.AI_RETRY_DELAY_SECONDS,
            min=2,
            max=30,
        ),
        reraise=True,
    )
    def _call_ai_with_retry(
        self,
        model_selection: ModelSelection,
        messages: list[dict],
    ) -> tuple[dict, dict]:
        """
        Make the AI API call with automatic retry on transient failures.
        Returns (parsed_response_dict, usage_stats).

        Raises:
            litellm.RateLimitError: If rate limited (triggers retry).
            litellm.Timeout: If request times out (triggers retry).
            AIAnalysisError: On permanent failures.
        """
        try:
            response = completion(
                model=model_selection.model_name,
                messages=messages,
                max_tokens=model_selection.max_tokens,
                temperature=model_selection.temperature,
                timeout=settings.AI_TIMEOUT_SECONDS,
                # Fallback models if primary fails
                fallbacks=model_router.fallback_models,
                response_format={"type": "json_object"},
            )

            content = response.choices[0].message.content
            if not content:
                raise AIAnalysisError("AI returned empty response.")

            usage = {}
            if response.usage:
                usage = {
                    "prompt_tokens": response.usage.prompt_tokens,
                    "completion_tokens": response.usage.completion_tokens,
                    "model": response.model,
                }

            return json.loads(content), usage

        except (litellm.RateLimitError, litellm.Timeout):
            logger.warning(
                "ai_transient_error",
                model=model_selection.model_name,
            )
            raise
        except json.JSONDecodeError as exc:
            raise AIAnalysisError(
                "AI returned malformed JSON response.",
                details={"parse_error": str(exc)},
            ) from exc
        except Exception as exc:
            logger.error(
                "ai_unexpected_error",
                model=model_selection.model_name,
                error=str(exc),
                exc_info=True,
            )
            raise AIAnalysisError(
                f"AI analysis failed: {str(exc)}",
                details={"model": model_selection.model_name},
            ) from exc

    async def analyze_image(
        self,
        image_bytes: bytes,
        image_mime_type: str,
        image_size_bytes: int,
        language: str = "tr",
        meal_context: Optional[str] = None,
        force_primary_model: bool = False,
    ) -> tuple[AIImageAnalysis, dict]:
        """
        Main entry point: analyze a food image and return structured results.

        Args:
            image_bytes: Pre-processed image bytes (EXIF stripped, resized).
            image_mime_type: MIME type (e.g., 'image/jpeg').
            image_size_bytes: Original image size for model routing.
            language: Response language ('tr' or 'en').
            meal_context: Optional meal type hint.
            force_primary_model: Skip routing and use primary model.

        Returns:
            Tuple of (AIImageAnalysis, usage_stats_dict).

        Raises:
            AIAnalysisError: If analysis fails after all retries.
        """
        start_time = time.monotonic()

        # 1. Select the optimal model
        model_selection = model_router.select_model(
            image_size_bytes=image_size_bytes,
            force_primary=force_primary_model,
        )

        logger.info(
            "ai_analysis_started",
            model=model_selection.model_name,
            tier=model_selection.tier,
            image_size_kb=image_size_bytes // 1024,
            language=language,
        )

        # 2. Build messages
        messages = self._build_messages(
            image_bytes=image_bytes,
            image_mime_type=image_mime_type,
            language=language,
        )

        # 3. Call AI with retry logic — run in thread to avoid blocking event loop
        try:
            raw_response, usage = await asyncio.to_thread(
                self._call_ai_with_retry, model_selection, messages
            )
        except (litellm.RateLimitError, litellm.Timeout) as exc:
            raise AIAnalysisError(
                "AI service is temporarily unavailable. Please try again in a moment.",
                details={"retry_exhausted": True},
            ) from exc

        # 4. Validate and parse structured response
        try:
            analysis = AIImageAnalysis.model_validate(raw_response)
        except Exception as exc:
            logger.error(
                "ai_response_validation_failed",
                error=str(exc),
                raw_response=str(raw_response)[:500],
            )
            raise AIAnalysisError(
                "AI response did not match expected schema.",
                details={"validation_error": str(exc)},
            ) from exc

        elapsed_ms = int((time.monotonic() - start_time) * 1000)
        usage["processing_time_ms"] = elapsed_ms
        usage["model_tier"] = model_selection.tier
        usage["model_used"] = usage.get("model", model_selection.model_name)

        logger.info(
            "ai_analysis_completed",
            model=usage.get("model_used"),
            processing_time_ms=elapsed_ms,
            food_items_detected=len(analysis.detected_foods),
            is_food_image=analysis.is_food_image,
            prompt_tokens=usage.get("prompt_tokens", 0),
            completion_tokens=usage.get("completion_tokens", 0),
        )

        return analysis, usage


# Module-level singleton for use in endpoint
vision_service = VisionService()

