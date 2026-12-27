import json
import re
from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator


class NutritionEstimate(BaseModel, extra="forbid", strict=True):
    energy_kcal_100g: float = Field(ge=0, le=900)
    protein_g_100g: float = Field(ge=0, le=100)
    carbohydrate_g_100g: float = Field(ge=0, le=100)
    fat_g_100g: float = Field(ge=0, le=100)
    assumptions: str = Field(min_length=1, max_length=400)

    @model_validator(mode="after")
    def check_composition(self):
        if not self.assumptions.strip() or self.assumptions.strip().lower() == "unknown":
            raise ValueError("Missing preparation assumptions")
        if self.protein_g_100g + self.carbohydrate_g_100g + self.fat_g_100g > 100:
            raise ValueError("Impossible macro total")
        return self


class Candidate(BaseModel, extra="forbid", strict=True):
    food: str = Field(min_length=1, max_length=120)
    low_g: int = Field(gt=0, le=10000)
    high_g: int = Field(gt=0, le=10000)

    @model_validator(mode="after")
    def validate_range(self):
        if self.low_g > self.high_g:
            raise ValueError("Invalid portion range")
        return self


class Description(BaseModel, extra="forbid", strict=True):
    canonical_name: str = Field(min_length=1, max_length=120)
    preparation: str = Field(min_length=1, max_length=80)
    search_terms: list[Annotated[str, Field(min_length=1, max_length=120)]] = Field(max_length=2)
    impact_kcal: int = Field(ge=0, le=10000)


class DishLink(Description):
    dish_index: int = Field(ge=0, lt=20)
    dish_name: str = Field(min_length=1, max_length=120)
    basis: Literal["whole", "ingredients"]


class FoodSuggestion(Candidate):
    detail: DishLink | None = None
    alternatives: list[Candidate] = Field(max_length=2)

    @model_validator(mode="after")
    def distinct_foods(self):
        names = [self.food, *(item.food for item in self.alternatives)]
        if len({name.strip().casefold() for name in names}) != len(names):
            raise ValueError("Food options must be distinct")
        return self


class Suggestions(BaseModel, extra="forbid", strict=True):
    items: list[FoodSuggestion] = Field(max_length=20)
    uncertainties: list[str] = Field(max_length=20)


class Recognition(BaseModel):
    suggestions: Suggestions
    model_version: str | None = None


class Ingredient(Candidate, Description):
    alternatives: list[Candidate] = Field(max_length=2)


class Dish(BaseModel, extra="forbid", strict=True):
    name: str = Field(min_length=1, max_length=120)
    basis: Literal["whole", "ingredients"]
    ingredients: list[Ingredient] = Field(min_length=1, max_length=20)


class DishPhoto(BaseModel, extra="forbid", strict=True):
    dishes: list[Dish] = Field(max_length=20)
    uncertainties: list[str] = Field(max_length=20)


def food_key(name: str) -> str:
    return " ".join(sorted(re.findall(r"[^\W_]+", name.casefold())))


def parse_photo(text: str) -> Suggestions:
    """Keep stable flat indexes for saved meals. Only leaves can contribute nutrients."""
    data = json.loads(text)
    if isinstance(data, dict) and "items" in data:
        return Suggestions.model_validate(data)
    photo = DishPhoto.model_validate(data)
    items: list[FoodSuggestion] = []
    decomposed = {food_key(d.name) for d in photo.dishes if d.basis == "ingredients"}
    for index, dish in enumerate(photo.dishes):
        if dish.basis == "whole" and food_key(dish.name) in decomposed:
            # Sometimes the model emits both representations as separate dishes.
            continue
        if dish.basis == "whole" and len(dish.ingredients) != 1:
            raise ValueError("Whole dishes must have one portion")
        parts = dish.ingredients
        if dish.basis == "ingredients":
            parts = [
                part
                for part in parts
                if food_key(dish.name) not in (food_key(part.food), food_key(part.canonical_name))
            ]
            if not parts:
                # A single food mislabeled as a component is still one whole portion.
                if len(dish.ingredients) != 1:
                    raise ValueError("Missing dish components")
                dish.basis = "whole"
                parts = dish.ingredients
        for part in parts:
            detail = DishLink(
                dish_index=index,
                dish_name=dish.name,
                basis=dish.basis,
                **part.model_dump(include=set(Description.model_fields)),
            )
            items.append(
                FoodSuggestion(
                    food=part.food,
                    low_g=part.low_g,
                    high_g=part.high_g,
                    alternatives=part.alternatives,
                    detail=detail,
                )
            )
    return Suggestions(items=items, uncertainties=photo.uncertainties)


class Choice(BaseModel, extra="forbid", strict=True):
    index: int
    fdc_id: int


class Ranking(BaseModel, extra="forbid", strict=True):
    choices: list[Choice] = Field(max_length=20)


class IndexedEstimate(NutritionEstimate):
    index: int


class BatchEstimates(BaseModel, extra="forbid", strict=True):
    estimates: list[IndexedEstimate] = Field(max_length=20)
