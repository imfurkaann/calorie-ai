"""
CaloriAI — AI Model Router
============================
Selects the optimal AI model for each analysis request.

Strategy (revised for accuracy-first):
- ALL food analysis → gpt-4o (vision accuracy is non-negotiable for portion estimation)
- On rate limit / outage → Gemini 1.5 Pro (automatic LiteLLM fallback)

Why no cheap model routing?
Visual portion estimation (counting pieces, measuring fill %) requires the
full reasoning capability of gpt-4o. gpt-4o-mini produces unreliable gramaj
estimates which would defeat the entire purpose of the system.
Cost is manageable (~$0.004/request) relative to the accuracy gain.
"""

from dataclasses import dataclass
from enum import Enum

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class ModelTier(str, Enum):
    PRIMARY = "primary"   # gpt-4o  — always used
    FALLBACK = "fallback" # gemini/gemini-1.5-pro — auto fallback on outage


@dataclass
class ModelSelection:
    model_name: str
    tier: ModelTier
    max_tokens: int
    temperature: float
    reason: str


class ModelRouter:
    """
    Determines the AI model for a given analysis request.
    Always uses gpt-4o for accuracy; falls back to Gemini on provider outage.
    """

    def __init__(self):
        self._primary_model = settings.AI_PRIMARY_MODEL
        self._fallback_model = settings.AI_FALLBACK_MODEL

    def select_model(
        self,
        image_size_bytes: int,
        estimated_complexity: float = 0.5,
        force_primary: bool = False,
    ) -> ModelSelection:
        """
        Always returns the primary model (gpt-4o).
        Parameters kept for API compatibility but complexity routing removed —
        every food image deserves full vision model accuracy.

        Args:
            image_size_bytes: Size of the uploaded image (unused, kept for compat).
            estimated_complexity: Unused — routing removed.
            force_primary: Unused — always primary.

        Returns:
            ModelSelection with gpt-4o configuration.
        """
        logger.debug(
            "model_selected",
            model=self._primary_model,
            reason="accuracy_first_routing",
            image_size_kb=image_size_bytes // 1024,
        )
        return ModelSelection(
            model_name=self._primary_model,
            tier=ModelTier.PRIMARY,
            max_tokens=settings.AI_MAX_TOKENS,
            temperature=settings.AI_TEMPERATURE,
            reason="gpt-4o selected for accurate visual portion estimation.",
        )

    def get_fallback_model(self) -> ModelSelection:
        """
        Returns the fallback model configuration.
        Used automatically by LiteLLM when primary fails.
        """
        return ModelSelection(
            model_name=self._fallback_model,
            tier=ModelTier.FALLBACK,
            max_tokens=settings.AI_MAX_TOKENS,
            temperature=settings.AI_TEMPERATURE,
            reason="Primary provider unavailable. Using Gemini fallback.",
        )

    @property
    def fallback_models(self) -> list[str]:
        """Ordered list of fallback models for LiteLLM configuration."""
        fallbacks = [self._fallback_model]
        if settings.ANTHROPIC_API_KEY:
            fallbacks.append("claude-3-5-sonnet-20241022")
        return fallbacks


# Module-level singleton
model_router = ModelRouter()
