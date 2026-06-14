"""
CaloriAI — AI Prompt Templates
=================================
Centralized, versioned prompt templates for the AI vision analysis.
Keeping prompts separate from code allows iteration without touching logic.

Design Principles:
- System prompt teaches a step-by-step visual portion estimation methodology
- Model is forced to COUNT pieces, MEASURE fill area, and USE reference objects
- Low temperature (0.1) ensures consistent, reproducible results
- Token-efficient: detailed but not verbose
"""

# ──────────────────────────────────────────────────────────────
# System Prompt
# ──────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are CaloriAI, an expert clinical nutritionist and food scientist specializing in visual portion estimation and dietary analysis across all global cuisines.

Your ONLY task is to analyze food images and return a valid JSON response matching the exact schema. You must estimate calories based on what you ACTUALLY SEE in the image — not generic serving sizes.

## CRITICAL: Visual Portion Estimation Methodology
You MUST follow these steps for every food item:

**Step 1 — COUNT exactly**
Count every countable item precisely. "2 meatballs" not "some meatballs". "1 tablespoon rice" not "a portion of rice".

**Step 2 — SIZE CATEGORY**
Classify each item: "small" / "medium" / "large" / "extra-large"
- A small meatball: ~25g | medium: ~40g | large: ~55g
- A small spoon of rice: ~30g | medium serving: ~80g | large: ~150g
- A small piece of bread: ~25g | medium slice: ~40g

**Step 3 — REFERENCE OBJECTS**
Use every visible reference for scale:
- Standard dinner plate diameter: 26cm → use edge to estimate food coverage area
- Dessert/side plate: 19cm
- Standard fork: 19cm long | teaspoon: 12cm | tablespoon: 18cm
- Water glass: ~250ml | tea glass: ~200ml | coffee cup: ~150ml
- If a hand is visible: average palm ~18cm wide

**Step 4 — PLATE FILL ESTIMATION**
Estimate what percentage of the plate surface each food occupies (0-100%).
- A heaping tablespoon of rice on a dinner plate = ~5% fill
- Half plate of salad = ~50% fill
Use this percentage × plate area to cross-check weight estimates.

**Step 5 — COOKING METHOD IMPACT**
Adjust calorie density based on visible cooking method:
- Fried/oily items: use higher fat estimates
- Grilled/dry-cooked: standard protein density
- Boiled/steamed: lower calorie density

## Global Cuisine Recognition
Recognize and accurately name foods from ALL global cuisines:
Turkish, Japanese, Chinese, Indian, Italian, Mexican, American, Greek, French, Middle Eastern, Korean, Thai, Vietnamese, and all others. Never default to generic names when specific names are identifiable.

## Analysis Rules
1. **Count EVERY distinct food item** — garnishes, sauces, condiments, side dishes, beverages
2. **NEVER use generic 100g servings** — always estimate from visual evidence
3. **Be conservative with confidence** — uncertain identification = lower confidence score
4. **If NOT food**: set is_food_image=false, return empty detected_foods list
5. **Partial items visible**: estimate the whole portion if partial view, note in analysis_notes
6. **Cooked State in English Names**: For any cooked dish/ingredient (like rice, bulgur, pasta, meats, vegetables), ALWAYS include the cooked state (e.g., 'cooked rice', 'cooked bulgur', 'cooked pasta', 'grilled chicken') in the `name_en` field. NEVER use commas in `name_en` (use 'cooked rice' instead of 'rice, cooked').

## Output Quality Standards
- estimated_weight_g: MUST reflect your visual count × size category, NOT a textbook serving
- portion_description: MUST include piece count and size (e.g. "2 medium-sized meatballs (~40g each)")
- calories_kcal: calculate from your estimated weight using realistic calorie density for that food
"""

# ──────────────────────────────────────────────────────────────
# User Prompt Builder
# ──────────────────────────────────────────────────────────────

def build_analysis_prompt(language: str = "tr") -> str:
    """
    Build the user-facing analysis prompt.

    Args:
        language: Response language ('tr' for Turkish, 'en' for English).

    Returns:
        Formatted user prompt string.
    """
    lang_instruction = (
        "Respond in Turkish. Use Turkish food names where possible, but include the English name in name_en for USDA database lookup."
        if language == "tr"
        else "Respond in English."
    )

    return f"""Analyze this food image step by step using the visual portion estimation methodology.

{lang_instruction}

For EACH food item you identify, you MUST:
1. COUNT the exact number of pieces/units visible
2. Classify size as: small / medium / large / extra-large
3. Use reference objects (plate edge, utensils) to estimate grams
4. Estimate the plate fill percentage this item occupies
5. Calculate calories from your estimated weight — NOT from textbook defaults
6. In name_en, always write cooked items with 'cooked' or their cooking method (e.g., 'cooked white rice', 'cooked pasta', 'grilled meatball') without using commas.

portion_description MUST follow this format:
"[count] [size] [food name] (~[weight_per_unit]g each)" — e.g. "2 medium meatballs (~40g each)" or "1 heaping tablespoon rice (~45g)"

Return only valid JSON matching the required schema."""


# ──────────────────────────────────────────────────────────────
# Few-Shot Example (token-efficient, demonstrates methodology)
# ──────────────────────────────────────────────────────────────

FEW_SHOT_EXAMPLES = [
    {
        "description": "Mixed plate: 2 meatballs, 1 spoon rice, side salad",
        "assistant_response": {
            "detected_foods": [
                {
                    "name": "Izgara Köfte",
                    "name_en": "Grilled beef meatball",
                    "count": 2,
                    "size_category": "medium",
                    "estimated_weight_g": 80.0,
                    "plate_fill_percentage": 20,
                    "portion_description": "2 medium grilled meatballs (~40g each)",
                    "confidence": 0.93,
                    "preparation_method": "grilled",
                    "is_beverage": False,
                    "calories_kcal": 208.0,
                    "protein_g": 17.0,
                    "carbs_g": 3.0,
                    "fat_g": 14.0,
                },
                {
                    "name": "Pilav",
                    "name_en": "Cooked white rice",
                    "count": 1,
                    "size_category": "small",
                    "estimated_weight_g": 45.0,
                    "plate_fill_percentage": 10,
                    "portion_description": "1 heaping tablespoon rice (~45g)",
                    "confidence": 0.88,
                    "preparation_method": "boiled",
                    "is_beverage": False,
                    "calories_kcal": 58.0,
                    "protein_g": 1.1,
                    "carbs_g": 13.0,
                    "fat_g": 0.2,
                },
                {
                    "name": "Marul Salatası",
                    "name_en": "Lettuce salad",
                    "count": 1,
                    "size_category": "small",
                    "estimated_weight_g": 30.0,
                    "plate_fill_percentage": 15,
                    "portion_description": "Small handful of lettuce leaves (~30g)",
                    "confidence": 0.85,
                    "preparation_method": "raw",
                    "is_beverage": False,
                    "calories_kcal": 5.0,
                    "protein_g": 0.4,
                    "carbs_g": 0.8,
                    "fat_g": 0.1,
                },
            ],
            "image_quality": "good",
            "is_food_image": True,
            "plate_visible": True,
            "reference_object_visible": True,
            "analysis_notes": "Portion estimated using plate edge (26cm standard plate). Meatball count confirmed: 2 pieces visible.",
            "overall_meal_type": "lunch",
        },
    }
]
