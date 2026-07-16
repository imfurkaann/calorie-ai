"""Tests for cost-aware vision routing without provider network calls."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from app.services.ai.model_router import ModelTier, model_router
from app.services.ai.structured_output import AIDetectedFoodItem, AIImageAnalysis
from app.services.ai.vision_service import VisionService


def _analysis(id_conf=0.9, portion_conf=0.8, quality="good"):
    return AIImageAnalysis(
        detected_foods=[
            AIDetectedFoodItem(
                name="Elma",
                name_en="apple",
                estimated_weight_g=150,
                identification_confidence=id_conf,
                portion_confidence=portion_conf,
                portion_method="counted_units",
            )
        ],
        input_type="plated_food",
        scene_confidence=0.9,
        image_quality=quality,
    )


def test_low_portion_confidence_triggers_escalation():
    service = VisionService()
    reasons = service._escalation_reasons(_analysis(portion_conf=0.3))
    assert "low_portion_confidence" in reasons


def test_poor_image_does_not_waste_second_model_call():
    service = VisionService()
    assert service._escalation_reasons(_analysis(id_conf=0.1, quality="poor")) == []


@pytest.mark.asyncio
async def test_economy_result_escalates_to_primary(monkeypatch):
    service = VisionService()
    first = _analysis(portion_conf=0.3)
    second = _analysis(portion_conf=0.8)
    service._run_model = AsyncMock(
        side_effect=[
            (first, {"prompt_tokens": 100, "completion_tokens": 30, "model": "economy", "model_tier": "economy", "requested_model": "gpt-5.4-mini"}),
            (second, {"prompt_tokens": 110, "completion_tokens": 35, "model": "primary", "model_tier": "primary", "requested_model": "gpt-5.6-terra"}),
        ]
    )

    result, usage = await service.analyze_image(
        image_bytes=b"jpeg",
        image_mime_type="image/jpeg",
        image_size_bytes=4,
    )

    assert result.detected_foods[0].portion_confidence == 0.8
    assert service._run_model.await_count == 2
    assert usage["escalated"] is True
    assert usage["prompt_tokens"] == 210
    assert usage["estimated_ai_cost_usd"] == pytest.approx(0.00101)
    assert usage["attempts"][0]["tier"] == ModelTier.ECONOMY.value


def test_litellm_converts_pydantic_to_strict_json_schema():
    import litellm
    from app.services.ai.structured_output import AIImageAnalysis

    params = litellm.get_optional_params(
        model="gpt-5.4-mini",
        response_format=AIImageAnalysis,
    )
    response_format = params["response_format"]
    assert response_format["type"] == "json_schema"
    assert response_format["json_schema"]["strict"] is True
    assert response_format["json_schema"]["schema"]["additionalProperties"] is False


def test_official_client_uses_current_completion_parameter(monkeypatch):
    service = VisionService()
    parsed = _analysis()
    response = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(parsed=parsed, refusal=None))],
        usage=SimpleNamespace(prompt_tokens=80, completion_tokens=20),
        model="gpt-5.4-mini",
    )
    parse_mock = Mock(return_value=response)
    monkeypatch.setattr(service._openai_client.chat.completions, "parse", parse_mock)

    selection = model_router.select_model(image_size_bytes=1000)
    raw, usage = service._call_openai(selection, [{"role": "user", "content": "test"}])

    kwargs = parse_mock.call_args.kwargs
    assert kwargs["max_completion_tokens"] == selection.max_tokens
    assert "max_tokens" not in kwargs
    assert kwargs["response_format"] is AIImageAnalysis
    assert raw["detected_foods"][0]["name"] == "Elma"
    assert usage["prompt_tokens"] == 80