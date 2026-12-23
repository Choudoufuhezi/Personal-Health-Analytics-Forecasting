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


def clean_photo(path: Path) -> bytes:
    with path.open("rb") as source:
        data = source.read(10_000_001)
    if len(data) > 10_000_000:
        raise ValueError("Photo exceeds 10 MB")
    with Image.open(io.BytesIO(data), formats=["JPEG", "PNG"]) as image:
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
    return {name: amounts.get(code) for name, code in NUTRIENTS.items()}
