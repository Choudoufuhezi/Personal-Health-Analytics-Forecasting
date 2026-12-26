from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal, Self
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from app.db import Dataset
from app.measurements.models import resolve_time
from app.vision.schemas import FoodSuggestion, Suggestions

Amount = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=6)]
Name = Annotated[str, Field(min_length=1, max_length=200)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


class RecognitionInfo(Input):
    provider: Name
    model: Name
    model_version: Name | None = None
    estimated_at: AwareDatetime


class PhotoInfo(RecognitionInfo):
    item_count: int = Field(ge=0, le=20)
    uncertainty_count: int = Field(ge=0, le=20)


class SessionAnalysis(Input):
    """Concatenate photos in display order so legacy suggestion links stay unique."""

    items: list[FoodSuggestion] = Field(max_length=120)
    uncertainties: list[str] = Field(max_length=120)
    photos: list[PhotoInfo] = Field(min_length=2, max_length=6)

    @model_validator(mode="after")
    def check_ranges(self) -> Self:
        if sum(p.item_count for p in self.photos) != len(self.items):
            raise ValueError("Photo counts must cover all suggestions")
        if sum(p.uncertainty_count for p in self.photos) != len(self.uncertainties):
            raise ValueError("Photo counts must cover all uncertainties")
        return self


class Estimation(RecognitionInfo):
    analysis: Suggestions | SessionAnalysis


class NutritionReview(Input):
    provider: Name
    model: Name
    estimated_at: AwareDatetime
    assumptions: str = Field(min_length=1, max_length=400)
    confirmed: bool = Field(strict=True)


class MealItem(Input):
    nutrition_source: Literal["manual", "usda", "ai_estimated"] | None = None
    ai_nutrition: NutritionReview | None = None
    food_name: Name
    confirmed_weight_g: Decimal = Field(ge=Decimal("0.01"), le=10000, decimal_places=2)
    fdc_id: int | None = Field(None, gt=0, le=2**63 - 1)
    retrieved_at: AwareDatetime | None = None
    suggestion_index: int | None = Field(None, ge=0, lt=120)
    energy_kcal_100g: Amount | None = None
    protein_g_100g: Amount | None = None
    carbohydrate_g_100g: Amount | None = None
    fat_g_100g: Amount | None = None

    @model_validator(mode="after")
    def validate_source(self) -> Self:
        if (self.fdc_id is None) != (self.retrieved_at is None):
            raise ValueError("Supply fdc_id and retrieved_at together")
        source: Literal["manual", "usda", "ai_estimated"] = "manual"
        if self.fdc_id is not None:
            source = "usda"
        if self.ai_nutrition is not None:
            source = "ai_estimated"
            if self.fdc_id is not None or not self.ai_nutrition.confirmed:
                raise ValueError("AI nutrition must be confirmed separately from USDA")
            macros = (self.protein_g_100g, self.carbohydrate_g_100g, self.fat_g_100g)
            if (
                self.energy_kcal_100g is None
                or self.energy_kcal_100g > 900
                or None in macros
                or sum(x for x in macros if x is not None) > 100
            ):
                raise ValueError("Invalid AI nutrition per 100 g")
        if self.nutrition_source is not None and self.nutrition_source != source:
            raise ValueError("Nutrition source does not match supplied details")
        self.nutrition_source = source
        amounts = (
            self.energy_kcal_100g,
            self.protein_g_100g,
            self.carbohydrate_g_100g,
            self.fat_g_100g,
        )
        if all(value is None for value in amounts):
            raise ValueError("At least one per-100-g amount is required")
        return self


class Meal(Input):
    consumed_at: datetime
    zone: Name
    meal_type: Literal["breakfast", "lunch", "dinner", "snack", "other"]
    items: list[MealItem] = Field(min_length=1, max_length=100)
    estimation: Estimation | None = None

    @field_validator("consumed_at", mode="before")
    @classmethod
    def require_timestamp(cls, value):
        if isinstance(value, datetime):
            return value
        if not isinstance(value, str) or "T" not in value:
            raise ValueError("Supply a timestamp including the time")
        return value

    @model_validator(mode="after")
    def validate_meal(self) -> Self:
        self.consumed_at = resolve_time(self.consumed_at, self.zone)
        indexes = [
            item.suggestion_index for item in self.items if item.suggestion_index is not None
        ]
        if len(indexes) != len(set(indexes)):
            raise ValueError("Each suggestion can only be selected once")
        return self

    @property
    def day(self) -> date:
        return self.consumed_at.astimezone(ZoneInfo(self.zone)).date()


class Amounts(BaseModel):
    energy_kcal: Decimal | None
    protein_g: Decimal | None
    carbohydrate_g: Decimal | None
    fat_g: Decimal | None


class SavedItem(MealItem, Amounts):
    position: int


class SavedMeal(BaseModel):
    dataset: Dataset
    id: UUID
    record_id: UUID
    revision: int
    created_at: datetime
    consumed_at: datetime
    zone: str
    local_date: date
    meal_type: str
    items: list[SavedItem]
    estimation: Estimation | None
    totals: Amounts
