import base64
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.vision.base import PROMPT, nutrition_prompt
from app.vision.schemas import NutritionEstimate, Recognition, Suggestions


@dataclass
class Gemini:
    model: str
    key: str = field(repr=False)
    name = "gemini"
    destination = "https://generativelanguage.googleapis.com"

    def recognize(self, photo: bytes) -> Recognition:
        inline = {"mimeType": "image/jpeg", "data": base64.b64encode(photo).decode()}
        parts = [{"text": PROMPT}, {"inlineData": inline}]
        text, version = self._generate(parts, Suggestions.model_json_schema())
        return Recognition(suggestions=Suggestions.model_validate_json(text), model_version=version)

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
                        "responseJsonSchema": schema,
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
