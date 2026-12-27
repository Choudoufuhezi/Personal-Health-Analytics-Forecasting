import base64
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.vision.base import PROMPT, RANK_PROMPT, batch_prompt, nutrition_prompt
from app.vision.schemas import (
    BatchEstimates,
    DishPhoto,
    NutritionEstimate,
    Ranking,
    Recognition,
    parse_photo,
)

# Gemini expands bounded arrays into grammar states. Nested dish and ingredient
# limits can exhaust that budget before the model even sees the image.
_LOCAL_CONSTRAINTS = {
    "minItems",
    "maxItems",
    "minLength",
    "maxLength",
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
}


def generation_schema(value: Any) -> Any:
    """Keep required fields, types, references and enums. Pydantic enforces bounds."""
    if isinstance(value, list):
        return [generation_schema(item) for item in value]
    if isinstance(value, dict):
        return {
            key: generation_schema(item)
            for key, item in value.items()
            if key not in _LOCAL_CONSTRAINTS
        }
    return value


@dataclass
class Gemini:
    model: str
    key: str = field(repr=False)
    name = "gemini"
    destination = "https://generativelanguage.googleapis.com"

    def recognize(self, photo: bytes) -> Recognition:
        inline = {"mimeType": "image/jpeg", "data": base64.b64encode(photo).decode()}
        parts = [{"text": PROMPT}, {"inlineData": inline}]
        text, version = self._generate(parts, DishPhoto.model_json_schema())
        return Recognition(suggestions=parse_photo(text), model_version=version)

    def estimate_batch(self, foods: dict[int, str]) -> BatchEstimates:
        text, _ = self._generate(
            [{"text": batch_prompt(foods)}], BatchEstimates.model_json_schema()
        )
        return BatchEstimates.model_validate_json(text)

    def rank(self, candidates: str) -> Ranking:
        text, _ = self._generate([{"text": RANK_PROMPT + candidates}], Ranking.model_json_schema())
        return Ranking.model_validate_json(text)

    def estimate_nutrition(self, food: str) -> NutritionEstimate:
        text, _ = self._generate(
            [{"text": nutrition_prompt(food)}], NutritionEstimate.model_json_schema()
        )
        return NutritionEstimate.model_validate_json(text)

    def _generate(self, parts: list[Any], schema: dict[str, Any]) -> tuple[str, str | None]:
        with httpx.Client(timeout=60) as client:
            response = client.post(
                f"{self.destination}/v1beta/models/{self.model}:generateContent",
                headers={"x-goog-api-key": self.key},
                json={
                    "contents": [{"parts": parts}],
                    "generationConfig": {
                        "responseMimeType": "application/json",
                        "responseJsonSchema": generation_schema(schema),
                    },
                },
            )
        response.raise_for_status()
        body = response.json()
        candidate = body["candidates"][0]
        if candidate.get("finishReason") != "STOP":
            raise ValueError("Incomplete analysis")
        parts = candidate["content"]["parts"]
        text = "".join(p["text"] for p in parts if not p.get("thought"))
        return text, body.get("modelVersion")
