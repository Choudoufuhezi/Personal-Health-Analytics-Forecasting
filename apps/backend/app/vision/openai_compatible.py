"""Chat Completions with image input and a strict JSON schema."""

import base64
from dataclasses import dataclass, field

import httpx

from app.vision.base import PROMPT
from app.vision.schemas import Recognition, Suggestions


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
        schema = {"name": "meal", "strict": True, "schema": Suggestions.model_json_schema()}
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
        return Recognition(
            suggestions=Suggestions.model_validate_json(message["content"]),
            model_version=body.get("model"),
        )
