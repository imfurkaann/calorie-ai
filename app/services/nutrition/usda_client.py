"""
CaloriAI — USDA FoodData Central API Client
=============================================
Integrates with the USDA FoodData Central (FDC) API to retrieve
scientifically verified nutritional data for detected food items.

The USDA FDC is considered the gold standard for nutritional data,
especially for American and common international foods.

Rate Limit: 1,000 requests/hour (free tier)
We mitigate this with:
1. In-memory cache for the current process lifetime
"""

import asyncio
import time
from typing import Dict, Optional, Tuple

import httpx

from app.core.config import settings
from app.core.exceptions import NutritionDatabaseError
from app.core.logging import get_logger

logger = get_logger(__name__)

# Nutrient IDs we care about from USDA FDC
# These are the standard USDA nutrient IDs
_USDA_NUTRIENT_IDS = {
    1008: "calories_kcal",      # Energy (kcal)
    1003: "protein_g",          # Protein
    1005: "carbs_g",            # Carbohydrate, by difference
    1004: "fat_g",              # Total lipid (fat)
    1079: "fiber_g",            # Fiber, total dietary
    2000: "sugar_g",            # Sugars, total
    1093: "sodium_mg",          # Sodium
    1258: "saturated_fat_g",    # Fatty acids, total saturated
}


class USDAClient:
    """
    Async HTTP client for the USDA FoodData Central API.
    Uses a persistent httpx.AsyncClient for connection pooling.
    """

    def __init__(self):
        self._base_url = settings.USDA_BASE_URL
        self._api_key = settings.USDA_API_KEY
        # Simple in-process cache: food_name -> (nutrient_data, timestamp)
        self._memory_cache: Dict[str, Tuple[dict, float]] = {}
        self._cache_ttl = 86400  # 24 hours
        # Persistent HTTP client with connection pooling
        self._http_client: Optional[httpx.AsyncClient] = None

    def _get_client(self) -> httpx.AsyncClient:
        """Get or create the persistent HTTP client."""
        if self._http_client is None or self._http_client.is_closed:
            self._http_client = httpx.AsyncClient(
                timeout=10.0,
                limits=httpx.Limits(max_keepalive_connections=5, max_connections=10),
            )
        return self._http_client

    async def close(self) -> None:
        """Close the HTTP client gracefully."""
        if self._http_client and not self._http_client.is_closed:
            await self._http_client.aclose()

    def _prepare_cooked_query(self, food_name: str) -> str:
        """Ensure staple foods default to cooked query variations and remove punctuation."""
        # Lowercase and strip punctuation/symbols (to prevent Elasticsearch syntax errors)
        clean_name = food_name.lower().replace(",", " ").replace("-", " ").replace("(", " ").replace(")", " ")
        clean_name = " ".join(clean_name.split())
        
        # List of staple foods that are dry/raw by default in USDA database
        staples = {
            "rice", "pasta", "bulgur", "lentil", "macaroni", "noodle", 
            "spaghetti", "chickpea", "bean", "oat", "barley", "quinoa",
            "wheat", "couscous", "semolina"
        }
        
        # Check if any staple word is in the name
        words = clean_name.split()
        has_staple = any(word in staples for word in words)
        
        # Check if cooking state is already specified
        cooking_terms = {"cooked", "boiled", "fried", "grilled", "baked", "roasted", "steamed", "prepared"}
        has_cooking_state = any(term in words for term in cooking_terms)
        
        if has_staple and not has_cooking_state:
            # Prepend 'cooked' for staple foods
            clean_name = f"cooked {clean_name}"
            
        return clean_name

    def _sort_foods_by_type_priority(self, foods: list[dict]) -> list[dict]:
        """
        Sort foods to prioritize natural/standard cooked foods over commercial brands.
        Priority: Foundation (1) -> SR Legacy (2) -> Survey (FNDDS) (3) -> Branded (4) -> others (5)
        """
        priority = {
            "Foundation": 1,
            "SR Legacy": 2,
            "Survey (FNDDS)": 3,
            "Branded": 4
        }
        return sorted(foods, key=lambda f: priority.get(f.get("dataType", ""), 5))

    async def search_food(
        self,
        food_name: str,
        max_results: int = 5,
    ) -> list[dict]:
        """
        Search the USDA database for foods matching a query.

        Args:
            food_name: Food name to search (preferably in English).
            max_results: Maximum number of results to return.

        Returns:
            List of food search result dictionaries.
        """
        # Clean query and add cooked state if needed
        clean_query = self._prepare_cooked_query(food_name)

        params = {
            "query": clean_query,
            "api_key": self._api_key,
            "pageSize": max_results,
            "dataType": "Foundation,SR Legacy,Survey (FNDDS),Branded",
        }

        try:
            client = self._get_client()
            response = await client.get(
                f"{self._base_url}/foods/search",
                params=params,
            )
            response.raise_for_status()
            data = response.json()
            foods = data.get("foods", [])
            
            # Sort locally to prefer Foundation -> SR Legacy -> Survey -> Branded
            return self._sort_foods_by_type_priority(foods)

        except httpx.TimeoutException:
            logger.warning("usda_search_timeout", food_name=food_name)
            return []
        except httpx.HTTPStatusError as exc:
            logger.warning(
                "usda_search_http_error",
                status_code=exc.response.status_code,
                food_name=food_name,
            )
            return []
        except Exception as exc:
            logger.error("usda_search_error", food_name=food_name, error=str(exc))
            return []


    async def get_nutrients_for_food(
        self,
        food_name_en: str,
        weight_g: Optional[float] = 100.0,
    ) -> Optional[dict]:
        """
        Get nutritional data for a food item from USDA FDC.
        Returns nutrients scaled to the specified weight.

        Args:
            food_name_en: English name for USDA lookup.
            weight_g: Portion weight in grams to scale nutrients to.

        Returns:
            Nutrient dictionary or None if not found.
        """
        cache_key = food_name_en.lower().strip()

        # Check in-memory cache first
        cached = self._memory_cache.get(cache_key)
        if cached and (time.monotonic() - cached[1]) < self._cache_ttl:
            logger.debug("usda_cache_hit", food_name=food_name_en)
            return self._scale_nutrients(cached[0], weight_g or 100.0)

        # Search USDA database
        search_results = await self.search_food(food_name_en)

        if not search_results:
            logger.debug("usda_no_results", food_name=food_name_en)
            return None

        # Use the first (best) result
        best_match = search_results[0]
        fdc_id = best_match.get("fdcId")

        # Get detailed nutrient data
        nutrient_data = await self._get_food_details(fdc_id)
        if not nutrient_data:
            return None

        # Store in memory cache (per 100g)
        per_100g = self._extract_nutrients_per_100g(nutrient_data)
        self._memory_cache[cache_key] = (per_100g, time.monotonic())

        logger.info(
            "usda_nutrient_found",
            food_name=food_name_en,
            fdc_id=fdc_id,
            description=best_match.get("description", ""),
        )

        return self._scale_nutrients(per_100g, weight_g or 100.0)

    async def _get_food_details(self, fdc_id: int) -> Optional[dict]:
        """Fetch detailed nutrient data for a specific FDC food ID."""
        try:
            client = self._get_client()
            response = await client.get(
                f"{self._base_url}/food/{fdc_id}",
                params={"api_key": self._api_key},
            )
            response.raise_for_status()
            return response.json()
        except Exception as exc:
            logger.warning("usda_detail_error", fdc_id=fdc_id, error=str(exc))
            return None

    def _extract_nutrients_per_100g(self, food_data: dict) -> dict:
        """
        Extract the specific nutrients we need from a USDA food detail response.
        All values are normalized to per-100g basis.
        """
        nutrients = {v: 0.0 for v in _USDA_NUTRIENT_IDS.values()}
        nutrients["usda_fdc_id"] = food_data.get("fdcId")
        nutrients["food_description"] = food_data.get("description", "")

        for nutrient in food_data.get("foodNutrients", []):
            # Handle different USDA response formats
            nutrient_id = (
                nutrient.get("nutrientId") or
                nutrient.get("nutrient", {}).get("id")
            )
            amount = nutrient.get("amount", 0.0) or 0.0

            if nutrient_id in _USDA_NUTRIENT_IDS:
                field_name = _USDA_NUTRIENT_IDS[nutrient_id]
                nutrients[field_name] = float(amount)

        return nutrients

    def _scale_nutrients(self, per_100g: dict, weight_g: float) -> dict:
        """Scale nutrient values from per-100g to actual portion weight."""
        scale_factor = weight_g / 100.0
        scaled = {}
        for key, value in per_100g.items():
            if isinstance(value, (int, float)) and key not in ("usda_fdc_id",):
                scaled[key] = round(value * scale_factor, 2)
            else:
                scaled[key] = value
        scaled["weight_g"] = weight_g
        scaled["usda_verified"] = True
        return scaled


# Module-level singleton
usda_client = USDAClient()

