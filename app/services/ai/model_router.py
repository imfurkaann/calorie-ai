"""Cost-aware model routing for food image analysis."""

from dataclasses import dataclass
from enum import Enum

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class ModelTier(str, Enum):
    ECONOMY = "economy"
    PRIMARY = "primary"
    FALLBACK = "fallback"


@dataclass(frozen=True)
class ModelSelection:
    model_name: str
    tier: ModelTier
    max_tokens: int
    temperature: float
    reason: str


class ModelRouter:
    """Starts economically and exposes an explicit quality escalation path."""

    def __init__(self):
        self._economy_model = settings.AI_CHEAP_MODEL
        self._primary_model = settings.AI_PRIMARY_MODEL

    def select_model(
        self,
        image_size_bytes: int,
        estimated_complexity: float = 0.5,
        force_primary: bool = False,
    ) -> ModelSelection:
        del estimated_complexity  # Complexity is measured from first-pass output, not file size.
        if force_primary:
            selection = ModelSelection(
                model_name=self._primary_model,
                tier=ModelTier.PRIMARY,
                max_tokens=settings.AI_MAX_TOKENS,
                temperature=settings.AI_TEMPERATURE,
                reason="Escalated after deterministic quality checks.",
            )
        else:
            selection = ModelSelection(
                model_name=self._economy_model,
                tier=ModelTier.ECONOMY,
                max_tokens=settings.AI_MAX_TOKENS,
                temperature=settings.AI_TEMPERATURE,
                reason="Low-cost first pass; escalate only if quality checks fail.",
            )

        logger.debug(
            "model_selected",
            model=selection.model_name,
            tier=selection.tier.value,
            image_size_kb=image_size_bytes // 1024,
        )
        return selection

    def get_primary_model(self, image_size_bytes: int = 0) -> ModelSelection:
        return self.select_model(image_size_bytes=image_size_bytes, force_primary=True)

    @property
    def fallback_models(self) -> list[str]:
        """Return only configured providers for which credentials exist."""
        models: list[str] = []
        if settings.GEMINI_API_KEY and settings.AI_FALLBACK_MODEL:
            models.append(settings.AI_FALLBACK_MODEL)
        if settings.ANTHROPIC_API_KEY and settings.AI_SECONDARY_FALLBACK_MODEL:
            models.append(settings.AI_SECONDARY_FALLBACK_MODEL)
        return models


model_router = ModelRouter()
