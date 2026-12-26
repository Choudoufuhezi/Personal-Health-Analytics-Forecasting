"""Chat Completions with image input and a strict JSON schema."""

import base64
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.vision.base import PROMPT, nutrition_prompt
from app.vision.schemas import NutritionEstimate, Recognition, Suggestions


@dataclass
class OpenAICompatible:
    name: str
    model: str
    destination: str
    key: str = field(repr=False)

    def recognize(self, photo: bytes) -> Recognition:
        image = "data:image/jpeg;base64," + base64.b64encode(photo).decode()
        content = [
            {"type": "text", "text": PROMPT},
            {"type": "image_url", "image_url": {"url": image}},
        ]
        text, version = self._generate(content, Suggestions.model_json_schema())
        return Recognition(suggestions=Suggestions.model_validate_json(text), model_version=version)

    def estimate_nutrition(self, food: str) -> NutritionEstimate:
        text, _ = self._generate(
            [{"type": "text", "text": nutrition_prompt(food)}],
            NutritionEstimate.model_json_schema(),
        )
        return NutritionEstimate.model_validate_json(text)

    def _generate(self, content: list[Any], spec: dict[str, Any]) -> tuple[str, str | None]:
        schema = {"name": "meal", "strict": True, "schema": spec}
        headers = {"Authorization": f"Bearer {self.key}"} if self.key else {}
        with httpx.Client(timeout=60, trust_env=False) as client:
            response = client.post(
                self.destination + "/chat/completions",
                headers=headers,
                json={
                    "model": self.model,
                    "messages": [{"role": "user", "content": content}],
                    "response_format": {"type": "json_schema", "json_schema": schema},
                },
            )
        response.raise_for_status()
        body = response.json()
        choice = body["choices"][0]
        message = choice["message"]
        if choice.get("finish_reason") != "stop" or message.get("refusal"):
            raise ValueError("Incomplete or refused analysis")
        return message["content"], body.get("model")
