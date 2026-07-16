"""Tests for conservative USDA candidate matching and nutrient scaling."""

import pytest

from app.services.nutrition.usda_client import USDAClient


def test_cooked_staple_query_adds_preparation_state():
    assert USDAClient._prepare_cooked_query("rice") == "cooked rice"
    assert USDAClient._prepare_cooked_query("raw rice") == "raw rice"


def test_match_scoring_prefers_cooking_state_and_source():
    cooked = {
        "description": "Rice, white, long-grain, cooked",
        "dataType": "Foundation",
    }
    raw = {
        "description": "Rice, white, long-grain, raw",
        "dataType": "Foundation",
    }
    assert USDAClient.score_food_match("cooked white rice", cooked) > USDAClient.score_food_match(
        "cooked white rice", raw
    )


def test_unrelated_candidate_is_rejected_by_score():
    candidate = {"description": "Chicken breast, roasted", "dataType": "Foundation"}
    assert USDAClient.score_food_match("cooked bulgur", candidate) < 0.55


def test_scaling_changes_only_nutrients():
    per_100g = {
        "calories_kcal": 100,
        "protein_g": 10,
        "carbs_g": 5,
        "fat_g": 2,
        "fiber_g": 1,
        "sugar_g": 0,
        "sodium_mg": 20,
        "saturated_fat_g": 0.5,
        "usda_fdc_id": 123,
        "source_match_score": 0.88,
        "source_description": "Test food",
    }
    scaled = USDAClient._scale_nutrients(per_100g, 250)

    assert scaled["calories_kcal"] == 250
    assert scaled["protein_g"] == 25
    assert scaled["usda_fdc_id"] == 123
    assert scaled["source_match_score"] == 0.88
    assert scaled["source_description"] == "Test food"


@pytest.mark.asyncio
async def test_weak_search_result_returns_none(monkeypatch):
    client = USDAClient()

    async def fake_search(_query):
        return [{"fdcId": 1, "_match_score": 0.2, "description": "Other"}]

    monkeypatch.setattr(client, "search_food", fake_search)
    assert await client.get_nutrients_for_food("unknown dish", 120) is None
