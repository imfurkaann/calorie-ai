"""USDA FoodData Central client with conservative semantic candidate matching."""

import re
import time
import unicodedata
from typing import Dict, Optional, Tuple

import httpx

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_NUTRIENT_IDS = {
    1003: "protein_g",
    1004: "fat_g",
    1005: "carbs_g",
    1079: "fiber_g",
    2000: "sugar_g",
    1093: "sodium_mg",
    1258: "saturated_fat_g",
}
_ENERGY_IDS = (1008, 2047, 2048)
_NUTRIENT_FIELDS = {"calories_kcal", *_NUTRIENT_IDS.values()}
_PREPARATION_TERMS = {
    "cooked", "boiled", "fried", "grilled", "baked", "roasted", "steamed",
    "prepared", "raw", "uncooked", "braised", "sauteed", "smoked",
}
_RAW_TERMS = {"raw", "uncooked"}
_COOKED_TERMS = _PREPARATION_TERMS - _RAW_TERMS
_STOPWORDS = {"and", "with", "style", "food", "dish", "the", "a", "an"}
_DATA_TYPE_BONUS = {
    "Foundation": 0.08,
    "Survey (FNDDS)": 0.07,
    "SR Legacy": 0.06,
    "Branded": 0.0,
}
_MIN_MATCH_SCORE = 0.55


def _tokenize(value: str) -> set[str]:
    normalized = unicodedata.normalize("NFKD", value.lower()).encode("ascii", "ignore").decode()
    tokens = re.findall(r"[a-z0-9]+", normalized)
    result: set[str] = set()
    for token in tokens:
        if token in _STOPWORDS:
            continue
        if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
            token = token[:-1]
        result.add(token)
    return result


class USDAClient:
    """Async FDC client that rejects weak or cooking-state-incompatible matches."""

    def __init__(self):
        self._base_url = settings.USDA_BASE_URL.rstrip("/")
        self._api_key = settings.USDA_API_KEY
        self._memory_cache: Dict[str, Tuple[Optional[dict], float]] = {}
        self._cache_ttl = 86_400
        self._http_client: Optional[httpx.AsyncClient] = None

    def _get_client(self) -> httpx.AsyncClient:
        if self._http_client is None or self._http_client.is_closed:
            self._http_client = httpx.AsyncClient(
                timeout=10.0,
                limits=httpx.Limits(max_keepalive_connections=10, max_connections=20),
                headers={"User-Agent": "CaloriAI/1.1 (nutrition lookup)"},
            )
        return self._http_client

    async def close(self) -> None:
        if self._http_client and not self._http_client.is_closed:
            await self._http_client.aclose()

    @staticmethod
    def _prepare_cooked_query(food_name: str) -> str:
        clean = " ".join(re.sub(r"[^A-Za-z0-9 ]+", " ", food_name).lower().split())
        staples = {
            "rice", "pasta", "bulgur", "lentil", "macaroni", "noodle", "spaghetti",
            "chickpea", "bean", "oat", "barley", "quinoa", "wheat", "couscous", "semolina",
        }
        words = set(clean.split())
        if words & staples and not words & _PREPARATION_TERMS:
            clean = f"cooked {clean}"
        return clean

    @staticmethod
    def score_food_match(query: str, candidate: dict) -> float:
        """Score identity fit without letting database type override a poor name match."""
        query_tokens = _tokenize(query)
        description_tokens = _tokenize(candidate.get("description", ""))
        query_content = query_tokens - _PREPARATION_TERMS
        description_content = description_tokens - _PREPARATION_TERMS
        if not query_content or not description_content:
            return 0.0

        overlap = query_content & description_content
        coverage = len(overlap) / len(query_content)
        union = query_content | description_content
        jaccard = len(overlap) / len(union) if union else 0.0
        score = (0.72 * coverage) + (0.20 * jaccard)

        query_raw = bool(query_tokens & _RAW_TERMS)
        query_cooked = bool(query_tokens & _COOKED_TERMS)
        candidate_raw = bool(description_tokens & _RAW_TERMS)
        candidate_cooked = bool(description_tokens & _COOKED_TERMS)
        if query_raw and candidate_cooked:
            score -= 0.35
        elif query_cooked and candidate_raw and not candidate_cooked:
            score -= 0.35
        elif (query_raw and candidate_raw) or (query_cooked and candidate_cooked):
            score += 0.05

        score += _DATA_TYPE_BONUS.get(candidate.get("dataType", ""), 0.0)
        if candidate.get("dataType") == "Branded":
            score -= 0.04
        return round(max(0.0, min(1.0, score)), 4)

    async def search_food(self, food_name: str, max_results: int = 15) -> list[dict]:
        query = self._prepare_cooked_query(food_name)
        payload = {
            "query": query,
            "pageSize": max_results,
            "dataType": ["Foundation", "Survey (FNDDS)", "SR Legacy", "Branded"],
        }
        try:
            response = await self._get_client().post(
                f"{self._base_url}/foods/search",
                params={"api_key": self._api_key},
                json=payload,
            )
            response.raise_for_status()
            foods = response.json().get("foods", [])
            for food in foods:
                food["_match_score"] = self.score_food_match(query, food)
            return sorted(foods, key=lambda food: food["_match_score"], reverse=True)
        except httpx.TimeoutException:
            logger.warning("usda_search_timeout", food_name=food_name)
        except httpx.HTTPStatusError as exc:
            logger.warning("usda_search_http_error", status_code=exc.response.status_code, food_name=food_name)
        except Exception as exc:
            logger.error("usda_search_error", food_name=food_name, error_type=type(exc).__name__)
        return []

    async def get_nutrients_for_food(
        self,
        food_name_en: str,
        weight_g: Optional[float] = 100.0,
    ) -> Optional[dict]:
        weight = float(weight_g or 100.0)
        if not 0 < weight <= 10_000:
            return None
        prepared_query = self._prepare_cooked_query(food_name_en)
        cache_key = prepared_query
        cached = self._memory_cache.get(cache_key)
        if cached and (time.monotonic() - cached[1]) < self._cache_ttl:
            return self._scale_nutrients(cached[0], weight) if cached[0] else None

        results = await self.search_food(prepared_query)
        if not results or results[0].get("_match_score", 0.0) < _MIN_MATCH_SCORE:
            best_score = results[0].get("_match_score", 0.0) if results else 0.0
            logger.info("usda_match_rejected", query=prepared_query, best_score=best_score)
            self._memory_cache[cache_key] = (None, time.monotonic())
            return None

        best = results[0]
        details = await self._get_food_details(best.get("fdcId"))
        if not details:
            return None
        per_100g = self._extract_nutrients_per_100g(details)
        per_100g.update(
            source_description=best.get("description", ""),
            source_data_type=best.get("dataType", ""),
            source_match_score=best["_match_score"],
        )
        if per_100g["calories_kcal"] <= 0 and (
            per_100g["protein_g"] > 0 or per_100g["carbs_g"] > 0 or per_100g["fat_g"] > 0
        ):
            # Transparent fallback when a record omits energy but contains macros.
            per_100g["calories_kcal"] = round(
                4 * per_100g["protein_g"] + 4 * per_100g["carbs_g"] + 9 * per_100g["fat_g"],
                2,
            )
            per_100g["energy_calculation"] = "atwater_from_macros"

        self._memory_cache[cache_key] = (per_100g, time.monotonic())
        logger.info(
            "usda_nutrient_found",
            query=prepared_query,
            fdc_id=best.get("fdcId"),
            match_score=best["_match_score"],
            data_type=best.get("dataType"),
        )
        return self._scale_nutrients(per_100g, weight)

    async def _get_food_details(self, fdc_id: Optional[int]) -> Optional[dict]:
        if not fdc_id:
            return None
        try:
            response = await self._get_client().get(
                f"{self._base_url}/food/{fdc_id}",
                params={"api_key": self._api_key},
            )
            response.raise_for_status()
            return response.json()
        except Exception as exc:
            logger.warning("usda_detail_error", fdc_id=fdc_id, error_type=type(exc).__name__)
            return None

    @staticmethod
    def _extract_nutrients_per_100g(food_data: dict) -> dict:
        nutrients = {field: 0.0 for field in _NUTRIENT_FIELDS}
        nutrients["usda_fdc_id"] = food_data.get("fdcId")
        nutrients["food_description"] = food_data.get("description", "")
        energy_values: dict[int, float] = {}

        for food_nutrient in food_data.get("foodNutrients", []):
            nutrient_id = food_nutrient.get("nutrientId") or food_nutrient.get("nutrient", {}).get("id")
            amount = float(food_nutrient.get("amount", 0.0) or 0.0)
            if nutrient_id in _ENERGY_IDS and amount > 0:
                energy_values[nutrient_id] = amount
            elif nutrient_id in _NUTRIENT_IDS:
                nutrients[_NUTRIENT_IDS[nutrient_id]] = amount

        for energy_id in _ENERGY_IDS:
            if energy_id in energy_values:
                nutrients["calories_kcal"] = energy_values[energy_id]
                break
        return nutrients

    @staticmethod
    def _scale_nutrients(per_100g: dict, weight_g: float) -> dict:
        factor = weight_g / 100.0
        scaled = dict(per_100g)
        for field in _NUTRIENT_FIELDS:
            scaled[field] = round(float(per_100g.get(field, 0.0)) * factor, 2)
        scaled["weight_g"] = weight_g
        scaled["nutrition_source"] = "usda_fdc"
        return scaled


usda_client = USDAClient()
