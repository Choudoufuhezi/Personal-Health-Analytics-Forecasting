"""Owner-only previews. Sending a photo, looking up a food and saving are separate actions."""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from PIL import Image
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app import google_auth
from app.meal_providers import MAX_PHOTO_BYTES, food_details, portion, prepare_photo, search
from app.meals.matching import compatible, normalize
from app.meals.models import Amounts, Estimation, Input, MealItem
from app.meals.resolution import Batch, NutritionDraft, Resolution, resolve
from app.vision.base import VisionProvider
from app.vision.factory import ConfigurationError, get_vision_provider


def require_owner(request: Request, dataset: Literal["personal"]) -> None:
    if not google_auth.session_owner(request):
        raise HTTPException(401, "Google sign-in required")


router = APIRouter(
    prefix="/api/v1/meals", tags=["Meal previews"], dependencies=[Depends(require_owner)]
)


class Destination(BaseModel):
    provider: str
    model: str
    destination: str


class SearchInput(Input):
    query: str = Field(min_length=1, max_length=120)


class Match(BaseModel):
    fdc_id: int
    food_name: str


class Selection(Input):
    fdc_id: int = Field(gt=0, le=2**63 - 1)
    confirmed_weight_g: Decimal = Field(ge=Decimal("0.01"), le=10000, decimal_places=2)
    suggestion_index: int | None = Field(None, ge=0, lt=20)


class Preview(BaseModel):
    item: MealItem
    amounts: Amounts


def provider() -> VisionProvider:
    try:
        return get_vision_provider(os.environ)
    except ConfigurationError as error:
        raise HTTPException(503, str(error)) from None


@router.get("/vision")
def vision_destination() -> Destination:
    """Show where an approved photo would go without contacting the provider."""
    vision = provider()
    return Destination(provider=vision.name, model=vision.model, destination=vision.destination)


@contextmanager
def upstream(service: str) -> Iterator[None]:
    # Provider exceptions can contain API keys, prompts and raw image data.
    try:
        yield
    except httpx.TimeoutException:
        raise HTTPException(504, f"{service} timed out") from None
    except httpx.HTTPStatusError as error:
        if service == "Vision" and error.response.status_code == 400:
            # Return only a fixed diagnostic, never the upstream response body.
            rejection = error.response.text.casefold()
            if "schema" in rejection and "too many states" in rejection:
                raise HTTPException(502, "Vision schema too complex") from None
        if error.response.status_code == 429:
            raise HTTPException(429, f"{service} rate limit reached. Try later.") from None
        raise HTTPException(502, f"{service} rejected the request") from None
    except (httpx.HTTPError, ValueError, LookupError, TypeError, AttributeError, ArithmeticError):
        raise HTTPException(502, f"Invalid or unavailable {service} response") from None


def analyze(photo: bytes, media_type: str, vision: VisionProvider) -> Estimation:
    try:
        cleaned = prepare_photo(photo, media_type)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise HTTPException(422, "Expected a valid still JPEG or PNG up to 25 MP") from None
    with upstream("Vision"):
        result = vision.recognize(cleaned)
        return Estimation(
            provider=vision.name,
            model=vision.model,
            model_version=result.model_version,
            estimated_at=datetime.now(UTC),
            analysis=result.suggestions,
        )


IMAGE_TYPES = ("image/jpeg", "image/png")
IMAGE_BODY = {
    "requestBody": {
        "required": True,
        "content": {
            mime: {"schema": {"type": "string", "format": "binary"}} for mime in IMAGE_TYPES
        },
    }
}


@router.post("/analyze", openapi_extra=IMAGE_BODY)
async def analyze_photo(request: Request, consent: Literal["vision"]) -> Estimation:
    """Submit raw image bytes only after the owner approves the vision destination."""
    media_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if media_type not in IMAGE_TYPES:
        raise HTTPException(415, "Send image/jpeg or image/png")
    length = request.headers.get("content-length")
    if length and (not length.isdecimal() or len(length) > 18):
        raise HTTPException(400, "Invalid Content-Length")
    if length and int(length) > MAX_PHOTO_BYTES:
        raise HTTPException(413, "Photo exceeds 10 MB")
    vision = provider()
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_PHOTO_BYTES:
            raise HTTPException(413, "Photo exceeds 10 MB")
        data.extend(chunk)
    if not data:
        raise HTTPException(422, "Empty photo")
    return await run_in_threadpool(analyze, bytes(data), media_type, vision)


def usda_client() -> httpx.Client:
    return httpx.Client(timeout=20, params={"api_key": os.getenv("FDC_API_KEY") or "DEMO_KEY"})


@router.post("/foods/estimate")
def estimate_food(data: SearchInput, consent: Literal["nutrition"]) -> NutritionDraft:
    """Text only. The caller must review the estimate before saving a portion."""
    vision = provider()
    with upstream("Nutrition model"):
        return NutritionDraft(
            provider=vision.name,
            model=vision.model,
            food_name=data.query,
            estimate=vision.estimate_nutrition(data.query),
            estimated_at=datetime.now(UTC),
        )


@router.post("/foods/search")
def search_food(data: SearchInput, consent: Literal["usda"]) -> list[Match]:
    """Look up a reviewed term. Do not automatically select the first match."""
    with upstream("USDA"), usda_client() as client:
        return [
            Match(fdc_id=i, food_name=name)
            for i, name in search(client, normalize(data.query))
            if compatible(data.query, name, automatic=False)
        ]


@router.post("/foods/preview")
def preview_food(data: Selection, consent: Literal["usda"]) -> Preview:
    """Fetch one selected SR Legacy food and calculate the portion locally."""
    with upstream("USDA"), usda_client() as client:
        name, values = food_details(client, data.fdc_id)
        item = MealItem(
            **data.model_dump(),
            food_name=name,
            retrieved_at=datetime.now(UTC),
            energy_kcal_100g=values["energy_intake_kcal"],
            protein_g_100g=values["protein_g"],
            carbohydrate_g_100g=values["carbohydrate_g"],
            fat_g_100g=values["fat_g"],
        )
        scaled = portion(values, data.confirmed_weight_g)
        return Preview(
            item=item,
            amounts=Amounts(
                energy_kcal=scaled["energy_intake_kcal"],
                protein_g=scaled["protein_g"],
                carbohydrate_g=scaled["carbohydrate_g"],
                fat_g=scaled["fat_g"],
            ),
        )


@router.post("/foods/resolve")
def resolve_foods(
    data: Batch, consent: Literal["matching", "matching_and_nutrition"]
) -> list[Resolution]:
    """Use only food descriptions for matching. Nutrition estimates require explicit opt-in."""
    with usda_client() as client:
        return resolve(data.items, client, provider(), consent == "matching_and_nutrition")
