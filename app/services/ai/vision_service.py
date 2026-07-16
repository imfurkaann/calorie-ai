"""Vision analysis with strict output validation and cost-aware escalation."""

import asyncio
import base64
import json
import os
import time
from typing import Optional

import litellm
from litellm import completion
from openai import OpenAI, OpenAIError

from app.core.config import settings
from app.core.exceptions import AIAnalysisError
from app.core.logging import get_logger
from app.services.ai.model_router import ModelSelection, ModelTier, model_router
from app.services.ai.prompt_templates import SYSTEM_PROMPT, build_analysis_prompt
from app.services.ai.structured_output import AIImageAnalysis

logger = get_logger(__name__)

litellm.set_verbose = False
litellm.drop_params = True


class VisionService:
    """Calls a low-cost vision model first and escalates ambiguous cases."""

    def __init__(self):
        self._setup_clients()

    def _setup_clients(self) -> None:
        os.environ["OPENAI_API_KEY"] = settings.OPENAI_API_KEY
        if settings.GEMINI_API_KEY:
            os.environ["GEMINI_API_KEY"] = settings.GEMINI_API_KEY
        if settings.ANTHROPIC_API_KEY:
            os.environ["ANTHROPIC_API_KEY"] = settings.ANTHROPIC_API_KEY
        # The current official client knows the current GPT parameter surface.
        # Its built-in retry policy handles rate limits, timeouts and 5xx errors.
        self._openai_client = OpenAI(
            api_key=settings.OPENAI_API_KEY,
            max_retries=settings.AI_MAX_RETRIES,
            timeout=settings.AI_TIMEOUT_SECONDS,
        )

    def _build_messages(
        self,
        image_bytes: bytes,
        image_mime_type: str,
        language: str,
        meal_context: Optional[str],
    ) -> list[dict]:
        encoded = base64.b64encode(image_bytes).decode("ascii")
        return [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:{image_mime_type};base64,{encoded}",
                            "detail": settings.AI_IMAGE_DETAIL,
                        },
                    },
                    {
                        "type": "text",
                        "text": build_analysis_prompt(language, meal_context),
                    },
                ],
            },
        ]

    def _call_openai(
        self,
        model_selection: ModelSelection,
        messages: list[dict],
    ) -> tuple[dict, dict]:
        response = self._openai_client.chat.completions.parse(
            model=model_selection.model_name,
            messages=messages,
            max_completion_tokens=model_selection.max_tokens,
            response_format=AIImageAnalysis,
        )
        message = response.choices[0].message
        if getattr(message, "refusal", None):
            raise AIAnalysisError(
                "AI refused to analyze the image.",
                details={"model": model_selection.model_name},
            )
        parsed = getattr(message, "parsed", None)
        if parsed is None:
            raise AIAnalysisError(
                "AI returned no validated result.",
                details={"model": model_selection.model_name},
            )
        raw = parsed.model_dump(mode="json") if hasattr(parsed, "model_dump") else parsed
        usage = {
            "prompt_tokens": getattr(response.usage, "prompt_tokens", 0) if response.usage else 0,
            "completion_tokens": (
                getattr(response.usage, "completion_tokens", 0) if response.usage else 0
            ),
            "model": getattr(response, "model", model_selection.model_name),
        }
        return raw, usage

    @staticmethod
    def _call_fallback_model(
        model_name: str,
        messages: list[dict],
        max_tokens: int,
        temperature: float,
    ) -> tuple[dict, dict]:
        response = completion(
            model=model_name,
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
            timeout=settings.AI_TIMEOUT_SECONDS,
            num_retries=settings.AI_MAX_RETRIES,
            response_format=AIImageAnalysis,
        )
        content = response.choices[0].message.content
        if not content:
            raise AIAnalysisError("Fallback AI returned an empty response.")
        raw = content if isinstance(content, dict) else json.loads(content)
        usage = {
            "prompt_tokens": getattr(response.usage, "prompt_tokens", 0) if response.usage else 0,
            "completion_tokens": (
                getattr(response.usage, "completion_tokens", 0) if response.usage else 0
            ),
            "model": getattr(response, "model", model_name),
        }
        return raw, usage

    def _call_provider(
        self,
        model_selection: ModelSelection,
        messages: list[dict],
    ) -> tuple[dict, dict]:
        try:
            if model_selection.model_name.startswith("gpt-"):
                return self._call_openai(model_selection, messages)
            return self._call_fallback_model(
                model_name=model_selection.model_name,
                messages=messages,
                max_tokens=model_selection.max_tokens,
                temperature=model_selection.temperature,
            )
        except (OpenAIError, litellm.RateLimitError, litellm.Timeout, AIAnalysisError) as exc:
            logger.warning(
                "primary_provider_call_failed",
                model=model_selection.model_name,
                error_type=type(exc).__name__,
            )
            for fallback_name in model_router.fallback_models:
                if fallback_name == model_selection.model_name:
                    continue
                try:
                    raw, usage = self._call_fallback_model(
                        model_name=fallback_name,
                        messages=messages,
                        max_tokens=model_selection.max_tokens,
                        temperature=model_selection.temperature,
                    )
                    usage["used_outage_fallback"] = True
                    return raw, usage
                except Exception as fallback_exc:
                    logger.warning(
                        "fallback_provider_call_failed",
                        model=fallback_name,
                        error_type=type(fallback_exc).__name__,
                    )
            if isinstance(exc, AIAnalysisError):
                raise
            raise AIAnalysisError(
                "AI service is temporarily unavailable.",
                details={
                    "model": model_selection.model_name,
                    "error_type": type(exc).__name__,
                    "retry_exhausted": True,
                },
            ) from exc
        except json.JSONDecodeError as exc:
            raise AIAnalysisError(
                "Fallback AI returned malformed JSON.",
                details={"parse_error": str(exc)},
            ) from exc
        except Exception as exc:
            logger.error(
                "ai_call_failed",
                model=model_selection.model_name,
                error_type=type(exc).__name__,
                exc_info=True,
            )
            raise AIAnalysisError(
                "AI analysis failed.",
                details={"model": model_selection.model_name, "error_type": type(exc).__name__},
            ) from exc

    async def _run_model(
        self,
        selection: ModelSelection,
        messages: list[dict],
    ) -> tuple[AIImageAnalysis, dict]:
        raw, usage = await asyncio.to_thread(self._call_provider, selection, messages)
        try:
            analysis = AIImageAnalysis.model_validate(raw)
        except Exception as exc:
            logger.error(
                "ai_response_validation_failed",
                model=selection.model_name,
                error=str(exc),
            )
            raise AIAnalysisError(
                "AI response did not match the required schema.",
                details={"model": selection.model_name, "validation_error": str(exc)},
            ) from exc
        usage["requested_model"] = selection.model_name
        usage["model_tier"] = selection.tier.value
        return analysis, usage

    def _escalation_reasons(self, analysis: AIImageAnalysis) -> list[str]:
        """Return deterministic triggers; confidence values are signals, not error bars."""
        if analysis.image_quality == "poor":
            return []  # More model spend cannot recover missing pixels.

        reasons: list[str] = []
        if analysis.input_type == "unclear" or analysis.scene_confidence < 0.65:
            reasons.append("unclear_scene")
        if len(analysis.detected_foods) >= settings.AI_COMPLEX_ITEM_COUNT:
            reasons.append("many_items")

        for item in analysis.detected_foods:
            if item.identification_confidence < settings.AI_IDENTIFICATION_ESCALATION_THRESHOLD:
                reasons.append("low_identification_confidence")
            if item.portion_confidence < settings.AI_PORTION_ESCALATION_THRESHOLD:
                reasons.append("low_portion_confidence")
            if analysis.input_type in {"plated_food", "ingredient"} and item.estimated_weight_g is None:
                reasons.append("missing_weight")

        return sorted(set(reasons))

    @staticmethod
    def _estimate_attempt_cost(item: dict) -> Optional[float]:
        """Estimate provider cost from configurable price snapshots."""
        requested = str(item.get("requested_model") or "")
        actual = str(item.get("model") or "")
        fallback_name = settings.AI_FALLBACK_MODEL.split("/")[-1]
        if item.get("used_outage_fallback") or (
            fallback_name and fallback_name in actual and fallback_name not in requested
        ):
            return None
        if requested == settings.AI_CHEAP_MODEL:
            input_rate = settings.AI_CHEAP_INPUT_USD_PER_M
            output_rate = settings.AI_CHEAP_OUTPUT_USD_PER_M
        elif requested == settings.AI_PRIMARY_MODEL:
            input_rate = settings.AI_PRIMARY_INPUT_USD_PER_M
            output_rate = settings.AI_PRIMARY_OUTPUT_USD_PER_M
        else:
            return None
        cost = (
            int(item.get("prompt_tokens", 0)) * input_rate
            + int(item.get("completion_tokens", 0)) * output_rate
        ) / 1_000_000
        return round(cost, 8)

    @staticmethod
    def _combine_usage(first: dict, second: Optional[dict], reasons: list[str]) -> dict:
        attempts = [first]
        if second:
            attempts.append(second)
        attempt_costs = [VisionService._estimate_attempt_cost(item) for item in attempts]
        estimated_cost = (
            round(sum(cost for cost in attempt_costs if cost is not None), 8)
            if all(cost is not None for cost in attempt_costs)
            else None
        )
        return {
            "prompt_tokens": sum(int(item.get("prompt_tokens", 0)) for item in attempts),
            "completion_tokens": sum(int(item.get("completion_tokens", 0)) for item in attempts),
            "estimated_ai_cost_usd": estimated_cost,
            "model_used": attempts[-1].get("model", attempts[-1].get("requested_model")),
            "model_tier": attempts[-1].get("model_tier"),
            "escalated": second is not None,
            "escalation_reasons": reasons,
            "attempts": [
                {
                    "requested_model": item.get("requested_model"),
                    "actual_model": item.get("model"),
                    "tier": item.get("model_tier"),
                    "prompt_tokens": item.get("prompt_tokens", 0),
                    "completion_tokens": item.get("completion_tokens", 0),
                    "used_outage_fallback": bool(item.get("used_outage_fallback")),
                }
                for item in attempts
            ],
        }

    async def analyze_image(
        self,
        image_bytes: bytes,
        image_mime_type: str,
        image_size_bytes: int,
        language: str = "tr",
        meal_context: Optional[str] = None,
        force_primary_model: bool = False,
    ) -> tuple[AIImageAnalysis, dict]:
        start = time.monotonic()
        messages = self._build_messages(
            image_bytes=image_bytes,
            image_mime_type=image_mime_type,
            language=language,
            meal_context=meal_context,
        )
        first_selection = model_router.select_model(
            image_size_bytes=image_size_bytes,
            force_primary=force_primary_model,
        )

        analysis, first_usage = await self._run_model(first_selection, messages)

        reasons: list[str] = []
        second_usage: Optional[dict] = None
        if (
            settings.AI_ESCALATION_ENABLED
            and first_selection.tier == ModelTier.ECONOMY
            and not force_primary_model
        ):
            reasons = self._escalation_reasons(analysis)
            if reasons:
                primary = model_router.get_primary_model(image_size_bytes)
                logger.info("ai_analysis_escalated", reasons=reasons, model=primary.model_name)
                try:
                    analysis, second_usage = await self._run_model(primary, messages)
                except AIAnalysisError as exc:
                    logger.warning(
                        "ai_escalation_failed_using_economy_result",
                        model=primary.model_name,
                        error_type=type(exc).__name__,
                    )

        usage = self._combine_usage(first_usage, second_usage, reasons)
        usage["processing_time_ms"] = int((time.monotonic() - start) * 1000)

        logger.info(
            "ai_analysis_completed",
            model=usage.get("model_used"),
            processing_time_ms=usage["processing_time_ms"],
            food_items_detected=len(analysis.detected_foods),
            input_type=analysis.input_type,
            escalated=usage["escalated"],
            estimated_ai_cost_usd=usage["estimated_ai_cost_usd"],
        )
        return analysis, usage


vision_service = VisionService()
