"""Read-only adapters for the local meal experiment. No access to profile data."""

import io
from decimal import Decimal
from pathlib import Path

import httpx
from PIL import Image, ImageOps

FDC = "https://api.nal.usda.gov/fdc/v1"
NUTRIENTS = {
    "energy_intake_kcal": (1008, "kcal"),
    "protein_g": (1003, "g"),
    "carbohydrate_g": (1005, "g"),
    "fat_g": (1004, "g"),
}
type Nutrients = dict[str, Decimal | None]


MAX_PHOTO_BYTES = 10_000_000


def clean_photo(path: Path) -> bytes:
    with path.open("rb") as source:
        return prepare_photo(source.read(MAX_PHOTO_BYTES + 1))


def prepare_photo(data: bytes, media_type: str | None = None) -> bytes:
    if len(data) > MAX_PHOTO_BYTES:
        raise ValueError("Photo exceeds 10 MB")
    with Image.open(io.BytesIO(data), formats=["JPEG", "PNG"]) as image:
        if media_type and image.get_format_mimetype() != media_type:
            raise ValueError("Image type mismatch")
        if image.width * image.height > 25_000_000 or getattr(image, "is_animated", False):
            raise ValueError("Use a single image up to 25 MP")
        image.thumbnail((1536, 1536))
        pixels = ImageOps.exif_transpose(image).convert("RGB")
        pixels.info.clear()
        result = io.BytesIO()
        pixels.save(result, "JPEG", quality=88)
        return result.getvalue()


def search(client: httpx.Client, query: str) -> list[tuple[int, str]]:
    response = client.get(
        FDC + "/foods/search", params={"query": query, "dataType": "SR Legacy", "pageSize": 5}
    )
    response.raise_for_status()
    return [
        (int(food["fdcId"]), food["description"])
        for food in response.json()["foods"]
        if food["dataType"] == "SR Legacy"
    ]


def per_100g(client: httpx.Client, food_id: int) -> Nutrients:
    return food_details(client, food_id)[1]


def food_details(client: httpx.Client, food_id: int) -> tuple[str, Nutrients]:
    response = client.get(f"{FDC}/food/{food_id}")
    response.raise_for_status()
    food = response.json()
    if food["dataType"] != "SR Legacy" or food["fdcId"] != food_id:
        raise ValueError("Unexpected food match")
    amounts = {}
    for entry in food["foodNutrients"]:
        nutrient = entry["nutrient"]
        unit = nutrient.get("unitName")
        if unit and entry.get("amount") is not None:
            value = Decimal(str(entry["amount"]))
            if not value.is_finite() or value < 0:
                raise ValueError("Invalid nutrient")
            amounts[nutrient["id"], unit.lower()] = value
    return food["description"], {name: amounts.get(code) for name, code in NUTRIENTS.items()}


def portion(values: Nutrients, grams: Decimal) -> Nutrients:
    return {k: None if v is None else v * grams / 100 for k, v in values.items()}
