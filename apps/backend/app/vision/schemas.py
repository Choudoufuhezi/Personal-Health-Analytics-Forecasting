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


class FoodSuggestion(Candidate):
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
