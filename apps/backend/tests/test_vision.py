import json

import httpx
import pytest

from app import meal_preview
from app.vision.factory import ConfigurationError, get_vision_provider

LOCAL = {
    "VISION_PROVIDER": "openai_compatible",
    "VISION_BASE_URL": "http://127.0.0.1:11434/v1/",
    "VISION_MODEL": "example:7b",
    "GEMINI_API_KEY": "google-test",
    "OPENAI_API_KEY": "cloud-test",
}


def test_legacy_gemini():
    config = {"GEMINI_MODEL": "gemini-test", "GEMINI_API_KEY": "fake"}
    assert get_vision_provider(config).model == "gemini-test"
    config["VISION_MODEL"] = "gemini-new"
    assert get_vision_provider(config).model == "gemini-new"


@pytest.mark.parametrize(
    "url",
    [
        "",
        "http://remote.test/v1",
        "https://user:pw@remote.test",
        "https://example.test?key=x",
        "file:///tmp",
    ],
)
def test_invalid_endpoint(url):
    with pytest.raises(ConfigurationError):
        get_vision_provider({**LOCAL, "VISION_BASE_URL": url})


def test_file_override_keeps_custom_key_private(monkeypatch):
    monkeypatch.setattr(
        meal_preview, "dotenv_values", lambda *a, **kw: {**LOCAL, "VISION_API_KEY": "custom"}
    )
    monkeypatch.delenv("VISION_API_KEY", raising=False)
    monkeypatch.setenv("VISION_BASE_URL", "https://other.test/v1")
    assert "VISION_API_KEY" not in meal_preview.settings()


@pytest.mark.parametrize("provider", ["local", "custom", "openai"])
def test_chat_contract(monkeypatch, provider):
    config = LOCAL.copy()
    url = "http://127.0.0.1:11434/v1/chat/completions"
    auth = None
    if provider == "openai":
        config["VISION_PROVIDER"] = "openai"
        del config["VISION_BASE_URL"]
        url = "https://api.openai.com/v1/chat/completions"
        auth = "Bearer cloud-test"
    if provider == "custom":
        config["VISION_API_KEY"] = "custom-test"
        auth = "Bearer custom-test"

    def handle(request):
        assert str(request.url) == url
        assert request.headers.get("authorization") == auth
        assert "x-goog-api-key" not in request.headers
        body = json.loads(request.content)
        assert body["model"] == "example:7b"
        image = body["messages"][0]["content"][1]["image_url"]
        assert image["url"] == "data:image/jpeg;base64,YWJj"
        schema = body["response_format"]["json_schema"]
        assert schema["strict"] and not schema["schema"]["additionalProperties"]
        item = {"food": "soup", "low_g": 120, "high_g": 220, "alternatives": []}
        content = json.dumps({"items": [item], "uncertainties": []})
        choice = {"finish_reason": "stop", "message": {"content": content}}
        return httpx.Response(200, json={"model": "example-v2", "choices": [choice]})

    client = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(handle), **kw)
    )
    result = get_vision_provider(config).recognize(b"abc")
    assert result.model_version == "example-v2"
    assert result.suggestions.items[0].food == "soup"


@pytest.mark.parametrize(
    "reason,refusal,content",
    [
        ("length", None, '{"items":[],"uncertainties":[]}'),
        ("stop", "refused", '{"items":[],"uncertainties":[]}'),
        ("stop", None, '{"items":[]}'),
    ],
)
def test_reject_unusable_reply(monkeypatch, reason, refusal, content):
    def handle(request):
        choice = {"finish_reason": reason, "message": {"refusal": refusal, "content": content}}
        return httpx.Response(200, json={"choices": [choice]})

    client = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(handle), **kw)
    )
    with pytest.raises(ValueError):
        get_vision_provider(LOCAL).recognize(b"abc")


def test_gemini_wire_schema_stays_compact_but_response_bounds_are_enforced(monkeypatch):
    from pydantic import ValidationError

    provider = get_vision_provider({"GEMINI_MODEL": "gemini-test", "GEMINI_API_KEY": "fake"})

    def handle(request):
        schema = json.loads(request.content)["generationConfig"]["responseJsonSchema"]
        assert schema["properties"]["dishes"]["items"]["$ref"] == "#/$defs/Dish"
        assert schema["$defs"]["Dish"]["properties"]["basis"]["enum"] == ["whole", "ingredients"]
        assert "low_g" in schema["$defs"]["Ingredient"]["required"]
        # Array bounds in the nested grammar caused a real HTTP 400 on Gemini.
        for key in ("maxItems", "minItems", "minimum", "maximum", "exclusiveMinimum", "maxLength"):
            assert f'"{key}"' not in json.dumps(schema)
        data = {"dishes": [], "uncertainties": ["test"] * 21}
        candidate = {"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(data)}]}}
        return httpx.Response(200, json={"candidates": [candidate]})

    client = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(handle), **kw)
    )
    with pytest.raises(ValidationError, match="uncertainties"):
        provider.recognize(b"fixture")
