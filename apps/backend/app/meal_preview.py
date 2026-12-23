"""Interactive meal preview. Prints a reviewable estimate without writing daily totals."""

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

import httpx
from dotenv import dotenv_values
from PIL import Image

from app.meal_providers import NUTRIENTS, Nutrients, clean_photo, per_100g, search
from app.vision.factory import ConfigurationError, get_vision_provider
from app.vision.schemas import Candidate, FoodSuggestion


def settings() -> dict[str, str]:
    path = Path(__file__).resolve().parent.parent.parent.parent / ".env"
    values = dotenv_values(path, interpolate=False)
    config = {k: v for k, v in values.items() if v is not None}
    # Keep a custom key paired with its endpoint when overriding the file.
    if "VISION_BASE_URL" in os.environ and os.environ["VISION_BASE_URL"] != config.get(
        "VISION_BASE_URL"
    ):
        config.pop("VISION_API_KEY", None)
    return {**config, **os.environ}


def portion(values: Nutrients, grams: Decimal) -> Nutrients:
    return {k: None if v is None else v * grams / 100 for k, v in values.items()}


def totals(items: list[Nutrients]) -> Nutrients:
    # A missing field in one item makes that nutrient unknown for the whole meal.
    result: Nutrients = {}
    for name in NUTRIENTS:
        values = [value for row in items if (value := row[name]) is not None]
        result[name] = sum(values, Decimal(0)) if items and len(values) == len(items) else None
    return result


def display(values: Nutrients) -> dict[str, str | None]:
    return {k: None if v is None else f"{v:.2f}" for k, v in values.items()}


def ask(message: str) -> str:
    print(message, file=sys.stderr, end=" ", flush=True)
    return input().strip()


def choose_food(item: FoodSuggestion) -> tuple[Candidate | None, str]:
    options = [Candidate(food=item.food, low_g=item.low_g, high_g=item.high_g), *item.alternatives]
    print("Which food is this?", file=sys.stderr)
    for index, option in enumerate(options, 1):
        print(f"{index}. {ascii(option.food)} ({option.low_g}-{option.high_g} g)", file=sys.stderr)
    while True:
        answer = ask("Choose a number, type another food, or - to skip:")
        if answer in {str(i) for i in range(1, len(options) + 1)}:
            selected = options[int(answer) - 1]
            return selected, selected.food
        if answer and not answer.isnumeric() and answer.isprintable() and len(answer) <= 120:
            return None, answer


def review(client: httpx.Client, item: FoodSuggestion | None) -> dict | None:
    suggestion: Candidate | None = item
    if item and item.alternatives:
        suggestion, query = choose_food(item)
    else:
        if suggestion:
            print(
                f"Suggested {ascii(suggestion.food)}, {suggestion.low_g}-{suggestion.high_g} g",
                file=sys.stderr,
            )
        query = ask("USDA search [Enter accepts suggestion, - skips]:")
        if not query and suggestion:
            query = suggestion.food

    while True:
        if query == "-":
            return None
        if not query or len(query) > 120 or not query.isprintable():
            query = ask("USDA search [- skips]:")
            continue
        matches = search(client, query)
        if not matches:
            query = ask("No match. Try another description [- skips]:")
            continue
        for i, (_, description) in enumerate(matches, 1):
            print(i, ascii(description), file=sys.stderr)
        choice = ask("Match number [Enter searches again, - skips]:")
        if choice == "-":
            return None
        if choice in {str(i) for i in range(1, len(matches) + 1)}:
            break
        query = ""
    food_id, description = matches[int(choice) - 1]
    if suggestion and query == suggestion.food:
        print(f"Estimated portion: {suggestion.low_g}-{suggestion.high_g} g", file=sys.stderr)
    while True:
        try:
            grams = Decimal(ask("Confirmed grams (0.01 to 10000):"))
            if (
                grams.is_finite()
                and Decimal("0.01") <= grams <= 10000
                and grams.as_tuple().exponent in range(-2, 5)
            ):
                break
        except InvalidOperation:
            pass
    values = per_100g(client, food_id)
    return {
        "suggestion": suggestion.model_dump() if suggestion else None,
        "query": query,
        "fdc_id": food_id,
        "food": description,
        "retrieved_at": datetime.now(UTC).isoformat(),
        "grams": str(grams),
        "per_100g": values,
        "estimate": portion(values, grams),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--photo", type=Path, help="Local JPEG or PNG")
    mode.add_argument("--manual", action="store_true", help="Skip photo analysis and search USDA")
    mode.add_argument("--demo", action="store_true", help="Offline fictional calculation")
    args = parser.parse_args()
    if args.demo:
        sample: Nutrients = {
            "energy_intake_kcal": Decimal(150),
            "protein_g": Decimal(8),
            "carbohydrate_g": Decimal(25),
            "fat_g": Decimal(2),
        }
        print(json.dumps({"offline_example_150g": display(portion(sample, Decimal(150)))}))
        return

    config = settings()
    suggestions = []
    report: dict = {"source": "USDA SR Legacy", "items": []}
    if args.photo:
        try:
            provider = get_vision_provider(config)
        except ConfigurationError as error:
            raise SystemExit(f"{error} Or use --manual.") from None
        photo = clean_photo(args.photo)
        consent = (
            f"Send resized photo without metadata to {provider.destination} "
            f"({provider.name}, {provider.model})? Charges may apply [y/N]"
        )
        if ask(consent) != "y":
            return
        result = provider.recognize(photo)
        analysis = result.suggestions
        suggestions = analysis.items
        report.update(
            provider=provider.name,
            model=provider.model,
            model_version=result.model_version,
            analysis=analysis.model_dump(),
        )
        print("Check ingredients and portions:", ascii(analysis.uncertainties), file=sys.stderr)
        if not suggestions:
            print("No foods recognized. Add manually if appropriate.", file=sys.stderr)

    if ask("Send food search terms and selected IDs to USDA? [y/N]") != "y":
        return
    with httpx.Client(
        timeout=20, params={"api_key": config.get("FDC_API_KEY") or "DEMO_KEY"}
    ) as db:
        for suggestion in suggestions:
            if item := review(db, suggestion):
                report["items"].append(item)
        while ask("Add an item (e.g. cooking oil)? [y/N]") == "y":
            if item := review(db, None):
                report["items"].append(item)

    if not report["items"]:
        print("No confirmed items.", file=sys.stderr)
        return
    report["meal_estimate"] = display(totals([item["estimate"] for item in report["items"]]))
    print(json.dumps(report, indent=2, default=str))


if __name__ == "__main__":
    try:
        main()
    except httpx.HTTPStatusError as error:
        raise SystemExit(
            f"Provider HTTP {error.response.status_code}. Check key, model or quota."
        ) from None
    except (
        OSError,
        httpx.HTTPError,
        Image.DecompressionBombError,
        ValueError,
        ArithmeticError,
        LookupError,
        TypeError,
        AttributeError,
        EOFError,
    ):
        raise SystemExit("Check photo, input or provider response. Nothing saved.") from None
