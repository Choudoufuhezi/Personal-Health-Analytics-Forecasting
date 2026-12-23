import base64
from dataclasses import dataclass, field

import httpx

from app.vision.base import PROMPT
from app.vision.schemas import Recognition, Suggestions


@dataclass
class Gemini:
    model: str
    key: str = field(repr=False)
    name = "gemini"
    destination = "https://generativelanguage.googleapis.com"

    def recognize(self, photo: bytes) -> Recognition:
        inline = {"mimeType": "image/jpeg", "data": base64.b64encode(photo).decode()}
        with httpx.Client(timeout=60) as client:
            response = client.post(
                f"{self.destination}/v1beta/models/{self.model}:generateContent",
                headers={"x-goog-api-key": self.key},
                json={
                    "contents": [{"parts": [{"text": PROMPT}, {"inlineData": inline}]}],
                    "generationConfig": {
                        "responseMimeType": "application/json",
                        "responseJsonSchema": Suggestions.model_json_schema(),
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
        return Recognition(
            suggestions=Suggestions.model_validate_json(text),
            model_version=body.get("modelVersion"),
        )
