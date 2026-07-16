"""Evaluate a running CaloriAI API against a labeled JSONL image set."""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import time
import unicodedata
from pathlib import Path
from typing import Any

import httpx


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

def normalize(value: str) -> str:
    value = unicodedata.normalize("NFKD", value.casefold())
    return " ".join("".join(ch for ch in value if ch.isalnum() or ch.isspace()).split())


def percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = (len(ordered) - 1) * fraction
    low, high = math.floor(index), math.ceil(index)
    if low == high:
        return ordered[low]
    return ordered[low] + (ordered[high] - ordered[low]) * (index - low)


def absolute_percentage_error(predicted: float, actual: float) -> float | None:
    if actual <= 0:
        return None
    return abs(predicted - actual) / actual * 100


def food_recall(predicted: list[dict], expected: list[dict]) -> tuple[int, int]:
    predicted_names = [
        normalize(item.get("name", "") + " " + (item.get("name_en") or ""))
        for item in predicted
    ]
    hits = 0
    for expected_item in expected:
        aliases = [expected_item.get("name", ""), *expected_item.get("aliases", [])]
        aliases = [normalize(alias) for alias in aliases if alias]
        if any(
            alias and (alias in predicted_name or predicted_name in alias)
            for alias in aliases
            for predicted_name in predicted_names
        ):
            hits += 1
    return hits, len(expected)


def load_manifest(path: Path) -> list[dict[str, Any]]:
    records = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{line_number}: geçersiz JSON: {exc}") from exc
        if "image" not in record or "ground_truth" not in record:
            raise ValueError(f"{path}:{line_number}: image ve ground_truth zorunludur")
        records.append(record)
    return records


def evaluate(args: argparse.Namespace) -> dict[str, Any]:
    manifest_path = Path(args.manifest).resolve()
    records = load_manifest(manifest_path)
    if not records:
        raise ValueError("Manifestte değerlendirilecek kayıt yok.")

    cases: list[dict[str, Any]] = []
    endpoint = args.base_url.rstrip("/") + "/api/v1/analyze"
    with httpx.Client(timeout=args.timeout) as client:
        for index, record in enumerate(records, 1):
            image_path = Path(record["image"])
            if not image_path.is_absolute():
                image_path = manifest_path.parent / image_path
            case_id = record.get("id", image_path.stem)
            if not image_path.exists():
                cases.append({"id": case_id, "success": False, "error": "image_not_found"})
                continue

            data = {
                "language": record.get("language", args.language),
                "meal_context": record.get("meal_context", ""),
            }
            started = time.monotonic()
            try:
                with image_path.open("rb") as image_file:
                    response = client.post(
                        endpoint,
                        data=data,
                        files={"image": (image_path.name, image_file, "application/octet-stream")},
                    )
                latency_ms = (time.monotonic() - started) * 1000
                response.raise_for_status()
                result = response.json()
            except Exception as exc:
                cases.append(
                    {
                        "id": case_id,
                        "success": False,
                        "error": type(exc).__name__,
                        "detail": str(exc)[:300],
                    }
                )
                continue

            truth = record["ground_truth"]
            predicted_calories = float((result.get("total_nutrition") or {}).get("calories_kcal", 0))
            actual_calories = float(truth["total_calories_kcal"])
            predicted_weight = sum(
                float(item.get("estimated_weight_g") or 0) for item in result.get("detected_foods", [])
            )
            actual_weight = truth.get("total_weight_g")
            interval = result.get("confidence_interval") or {}
            food_hits, food_total = food_recall(
                result.get("detected_foods", []),
                truth.get("foods", []),
            )
            cases.append(
                {
                    "id": case_id,
                    "success": True,
                    "predicted_calories_kcal": predicted_calories,
                    "actual_calories_kcal": actual_calories,
                    "calorie_absolute_error": abs(predicted_calories - actual_calories),
                    "calorie_ape_percent": absolute_percentage_error(
                        predicted_calories, actual_calories
                    ),
                    "predicted_weight_g": predicted_weight,
                    "actual_weight_g": actual_weight,
                    "weight_absolute_error": (
                        abs(predicted_weight - float(actual_weight))
                        if actual_weight is not None
                        else None
                    ),
                    "weight_ape_percent": (
                        absolute_percentage_error(predicted_weight, float(actual_weight))
                        if actual_weight is not None
                        else None
                    ),
                    "calorie_interval_contains_truth": (
                        float(interval.get("min_calories", 0))
                        <= actual_calories
                        <= float(interval.get("max_calories", 0))
                    ),
                    "food_hits": food_hits,
                    "food_total": food_total,
                    "latency_ms": latency_ms,
                    "model": result.get("model_used"),
                    "escalated": bool(result.get("model_escalated")),
                    "prompt_tokens": int(result.get("prompt_tokens", 0)),
                    "completion_tokens": int(result.get("completion_tokens", 0)),
                    "estimated_ai_cost_usd": result.get("estimated_ai_cost_usd"),
                }
            )
            print(f"[{index}/{len(records)}] {case_id}: {predicted_calories:.0f} / {actual_calories:.0f} kcal")

    successful = [case for case in cases if case.get("success")]
    if not successful:
        return {"summary": {"total": len(cases), "successful": 0}, "cases": cases}

    def mean_present(field: str) -> float | None:
        values = [float(case[field]) for case in successful if case.get(field) is not None]
        return round(statistics.fmean(values), 3) if values else None

    latencies = [float(case["latency_ms"]) for case in successful]
    costs = [
        float(case["estimated_ai_cost_usd"])
        for case in successful
        if case.get("estimated_ai_cost_usd") is not None
    ]
    food_hits = sum(int(case["food_hits"]) for case in successful)
    food_total = sum(int(case["food_total"]) for case in successful)
    summary = {
        "total": len(cases),
        "successful": len(successful),
        "failed": len(cases) - len(successful),
        "calorie_mae_kcal": mean_present("calorie_absolute_error"),
        "calorie_mape_percent": mean_present("calorie_ape_percent"),
        "weight_mae_g": mean_present("weight_absolute_error"),
        "weight_mape_percent": mean_present("weight_ape_percent"),
        "calorie_interval_coverage_percent": round(
            statistics.fmean(
                100 if case["calorie_interval_contains_truth"] else 0 for case in successful
            ),
            2,
        ),
        "food_recall_percent": round(100 * food_hits / food_total, 2) if food_total else None,
        "latency_p50_ms": round(percentile(latencies, 0.50) or 0, 1),
        "latency_p95_ms": round(percentile(latencies, 0.95) or 0, 1),
        "escalation_rate_percent": round(
            statistics.fmean(100 if case["escalated"] else 0 for case in successful),
            2,
        ),
        "mean_ai_cost_usd": round(statistics.fmean(costs), 8) if costs else None,
        "total_ai_cost_usd": round(sum(costs), 8) if len(costs) == len(successful) else None,
    }
    return {"summary": summary, "cases": cases}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", help="JSONL değerlendirme manifesti")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--language", choices=("tr", "en"), default="tr")
    parser.add_argument("--timeout", type=float, default=90)
    parser.add_argument("--output", default="eval-results.json")
    args = parser.parse_args()

    report = evaluate(args)
    output_path = Path(args.output).resolve()
    output_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    print(f"Rapor: {output_path}")


if __name__ == "__main__":
    main()
