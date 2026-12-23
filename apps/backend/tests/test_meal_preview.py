import base64
import io
import json
import os
import sys
from decimal import Decimal

import httpx
import pytest
from PIL import Image

from app import meal_preview as preview
from app.meal_providers import clean_photo
from app.vision.schemas import Candidate, FoodSuggestion


@pytest.fixture
def photo(tmp_path, monkeypatch):
    monkeypatch.setattr(preview, "settings", lambda: dict(os.environ))
    monkeypatch.setenv("VISION_PROVIDER", "gemini")
    monkeypatch.delenv("VISION_MODEL", raising=False)
    file = tmp_path / "test.jpg"
    exif = Image.Exif()
    exif[270] = "fictional-secret"
    Image.new("RGB", (1800, 300)).save(file, exif=exif)
    monkeypatch.setenv("GEMINI_API_KEY", "vision-test")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-test")
    monkeypatch.setenv("FDC_API_KEY", "food-test")
    monkeypatch.setattr(sys, "argv", ["meal_preview", "--photo", str(file)])
    return file


def test_declining_photo_makes_no_requests(photo, monkeypatch):
    monkeypatch.setattr(preview, "ask", lambda _: "n")
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: pytest.fail("unexpected request"))
    preview.main()


def test_photo_review(photo, monkeypatch, capsys):
    def handle(request):
        if request.url.host == "generativelanguage.googleapis.com":
            assert request.headers["x-goog-api-key"] == "vision-test"
            assert "food-test" not in str(request.url)
            parts = json.loads(request.content)["contents"][0]["parts"]
            image = base64.b64decode(parts[1]["inlineData"]["data"])
            assert b"fictional-secret" not in image
            assert Image.open(io.BytesIO(image)).width == 1536
            guess = {"food": "stew", "low_g": 100, "high_g": 200, "alternatives": []}
            text = json.dumps({"items": [guess], "uncertainties": ["oil"]})
            data = {"finishReason": "STOP", "content": {"parts": [{"text": text}]}}
            return httpx.Response(200, json={"candidates": [data], "modelVersion": "test-v2"})
        assert request.url.host == "api.nal.usda.gov"
        assert request.url.params["api_key"] == "food-test"
        assert "x-goog-api-key" not in request.headers
        food = {"fdcId": 123, "description": "Sample soup", "dataType": "SR Legacy"}
        if request.url.path.endswith("/search"):
            assert request.url.params["query"] == "soup"
            return httpx.Response(200, json={"foods": [food]})
        assert request.url.path.endswith("/food/123")
        food["foodNutrients"] = [
            {"nutrient": {"id": 1003, "unitName": "g"}, "amount": 8},
            {"nutrient": {"id": 1004, "unitName": "g"}, "amount": 0},
            {"nutrient": {"id": 1008, "unitName": "kJ"}, "amount": 50},
            {"nutrient": {"id": 2045}},
        ]
        return httpx.Response(200, json=food)

    client = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(handle), **kw)
    )
    answers = iter(["y", "y", "soup", "1", "NaN", "-5", "150", "n"])
    monkeypatch.setattr(preview, "ask", lambda _: next(answers))
    preview.main()
    report = json.loads(capsys.readouterr().out)
    assert report["provider"] == "gemini"
    assert report["model_version"] == "test-v2"
    assert report["items"][0]["suggestion"]["food"] == "stew"
    assert report["items"][0]["food"] == "Sample soup"
    assert report["meal_estimate"] == {
        "energy_intake_kcal": None,
        "protein_g": "12.00",
        "fat_g": "0.00",
        "carbohydrate_g": None,
    }


def test_missing_data_and_rounding():
    values = dict.fromkeys(preview.NUTRIENTS, Decimal("1.01"))
    half = preview.portion(values, Decimal(50))
    meal = preview.totals([half, {**half, "fat_g": None}])
    assert meal["fat_g"] is None
    assert meal["protein_g"] == Decimal("1.01")


def test_bad_input(photo):
    photo.write_bytes(b"not a jpeg")
    with pytest.raises(OSError):
        clean_photo(photo)
    with pytest.raises(ValueError):
        Candidate(food="toast", low_g=120, high_g=10)


@pytest.fixture
def topping():
    return FoodSuggestion(
        food="ice cream",
        low_g=80,
        high_g=140,
        alternatives=[Candidate(food="whipped cream", low_g=30, high_g=60)],
    )


def test_uncertain_food_only_queries_selected_match(topping, monkeypatch, capsys):
    answers = iter(["", "3", "2", "1", "45"])
    monkeypatch.setattr(preview, "ask", lambda _: next(answers))
    queries = []

    def search(client, term):
        queries.append(term)
        return [(123, "cream")]

    monkeypatch.setattr(preview, "search", search)
    monkeypatch.setattr(preview, "per_100g", lambda *_: {"energy_intake_kcal": Decimal(200)})
    item = preview.review(None, topping)
    assert queries == ["whipped cream"]
    assert item["suggestion"] == topping.alternatives[0].model_dump()
    assert item["estimate"]["energy_intake_kcal"] == 90
    assert "Estimated portion: 30-60 g" in capsys.readouterr().err


def test_skip_or_replace(topping, monkeypatch):
    monkeypatch.setattr(preview, "ask", lambda _: "-")
    assert preview.review(None, topping) is None
    monkeypatch.setattr(preview, "ask", lambda _: "yogurt")
    assert preview.choose_food(topping) == (None, "yogurt")


def test_duplicate_alternatives_rejected(topping):
    with pytest.raises(ValueError):
        FoodSuggestion(**{**topping.model_dump(), "food": "Whipped Cream"})
