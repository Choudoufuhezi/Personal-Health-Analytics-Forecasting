"""Read-only meal suggestions. External failures leave editable rows, never zeroes."""

import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Literal

import httpx
from pydantic import BaseModel, Field

from app.db import Dataset
from app.meal_providers import food_details
from app.meals import store
from app.meals.matching import Lookup, compatible, normalize
from app.meals.models import Input, MealItem
from app.measurements.routes import session
from app.vision.base import VisionProvider
from app.vision.schemas import FoodSuggestion, NutritionEstimate


class Batch(Input):
    items: list[FoodSuggestion] = Field(min_length=1, max_length=20)


class NutritionDraft(BaseModel):
    provider: str
    model: str
    estimated_at: datetime
    food_name: str
    estimate: NutritionEstimate


class Resolution(BaseModel):
    source: Literal["library", "usda", "ai", "review"] = "review"
    item: MealItem | None = None
    draft: NutritionDraft | None = None


# Upstream exceptions can contain credentials and descriptions. Never echo them.
PROVIDER_ERRORS = (
    httpx.HTTPError,
    ValueError,
    LookupError,
    TypeError,
    AttributeError,
    ArithmeticError,
)
type LibraryKey = tuple[str, str]


def library() -> dict[LibraryKey, MealItem]:
    """Only active, recently retrieved USDA records. Never reuse a previous portion."""
    with session(Dataset.personal) as db:
        meals = store.read(db, limit=100)
    now = datetime.now(UTC)
    saved: dict[LibraryKey, MealItem] = {}
    for meal in meals:
        for item in meal.items:
            if (
                item.fdc_id is None
                or not item.retrieved_at
                or not now - timedelta(days=90) <= item.retrieved_at <= now
            ):
                continue
            if None in (
                item.energy_kcal_100g,
                item.protein_g_100g,
                item.carbohydrate_g_100g,
                item.fat_g_100g,
            ):
                continue
            index = item.suggestion_index
            if (
                meal.estimation
                and index is not None
                and index < len(meal.estimation.analysis.items)
            ):
                lookup = Lookup.from_food(meal.estimation.analysis.items[index])
                if compatible(lookup.term, item.food_name):
                    saved.setdefault(
                        (lookup.term, lookup.preparation),
                        MealItem.model_validate(
                            item.model_dump(include=set(MealItem.model_fields))
                        ),
                    )
    return saved


def choose_ids(
    vision: VisionProvider, lookups: list[Lookup], options: dict[int, dict[int, str]]
) -> dict[int, int]:
    chosen: dict[int, int] = {}
    pending = {}
    for index, candidates in options.items():
        term = lookups[index].term
        exact = [key for key, name in candidates.items() if normalize(name) == term]
        if len(exact) == 1:
            chosen[index] = exact[0]
        elif candidates:
            pending[index] = {
                "food": term,
                "preparation": lookups[index].preparation,
                "candidates": candidates,
            }
    if pending:
        try:
            choices = vision.rank(json.dumps(pending)).choices
        except PROVIDER_ERRORS:
            return chosen
        counts = Counter(c.index for c in choices)
        for choice in choices:
            i = choice.index
            if i in pending and counts[i] == 1 and choice.fdc_id in options[i]:
                chosen[i] = choice.fdc_id
    return chosen


def fill_estimates(
    vision: VisionProvider, foods: list[FoodSuggestion], results: list[Resolution]
) -> None:
    missing = {}
    for i, food in enumerate(foods):
        if results[i].source == "review":
            preparation = food.detail.preparation if food.detail else ""
            missing[i] = f"{food.food} ({preparation})" if preparation else food.food
    if not missing:
        return
    try:
        estimates = vision.estimate_batch(missing).estimates
    except PROVIDER_ERRORS:
        return
    counts = Counter(e.index for e in estimates)
    for estimate in estimates:
        i = estimate.index
        if i in missing and counts[i] == 1:
            draft = NutritionDraft(
                provider=vision.name,
                model=vision.model,
                food_name=foods[i].food,
                estimated_at=datetime.now(UTC),
                estimate=NutritionEstimate.model_validate(estimate.model_dump(exclude={"index"})),
            )
            results[i] = Resolution(source="ai", draft=draft)


def resolve(
    foods: list[FoodSuggestion], client: httpx.Client, vision: VisionProvider, allow_estimates: bool
) -> list[Resolution]:
    saved = library()
    lookups = [Lookup.from_food(food) for food in foods]
    weights = [Decimal(f.low_g + f.high_g) / 2 for f in foods]
    results = [Resolution() for _ in foods]
    missing = []
    for i, lookup in enumerate(lookups):
        prior = saved.get((lookup.term, lookup.preparation))
        if prior:
            item = prior.model_copy(
                update={"confirmed_weight_g": weights[i], "suggestion_index": i}
            )
            results[i] = Resolution(source="library", item=item)
        else:
            missing.append(i)

    def candidates(i: int) -> dict[int, str]:
        try:
            return lookups[i].candidates(client)
        except PROVIDER_ERRORS:
            return {}

    def preview(i: int) -> Resolution:
        try:
            name, values = food_details(client, chosen[i])
            if name != options[i][chosen[i]] or None in values.values():
                return Resolution()
            item = MealItem(
                food_name=name,
                fdc_id=chosen[i],
                retrieved_at=datetime.now(UTC),
                suggestion_index=i,
                confirmed_weight_g=weights[i],
                energy_kcal_100g=values["energy_intake_kcal"],
                protein_g_100g=values["protein_g"],
                carbohydrate_g_100g=values["carbohydrate_g"],
                fat_g_100g=values["fat_g"],
            )
            return Resolution(source="usda", item=item)
        except PROVIDER_ERRORS:
            return Resolution()

    with ThreadPoolExecutor(max_workers=4) as pool:
        options = dict(zip(missing, pool.map(candidates, missing), strict=True))
        chosen = choose_ids(vision, lookups, options)
        for i, result in zip(chosen, pool.map(preview, chosen), strict=True):
            results[i] = result
    if allow_estimates:
        fill_estimates(vision, foods, results)
    return results
