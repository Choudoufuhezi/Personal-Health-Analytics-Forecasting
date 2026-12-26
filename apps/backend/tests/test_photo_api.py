import base64
import io
import json
from time import monotonic

import httpx
import pytest
from PIL import Image
from sqlalchemy import text

from app import google_auth
from app.meals import analysis

pytestmark = pytest.mark.anyio
BASE = "/api/v1/meals"
PHOTO = BASE + "/analyze?dataset=personal&consent=vision"
SEARCH = BASE + "/foods/search?dataset=personal&consent=usda"
PREVIEW = BASE + "/foods/preview?dataset=personal&consent=usda"
ESTIMATE = BASE + "/foods/estimate?dataset=personal&consent=nutrition"
VISION = BASE + "/vision?dataset=personal"
PNG = {"Content-Type": "image/png"}


@pytest.fixture
def owner(client, monkeypatch):
    monkeypatch.setitem(google_auth.sessions, "sample", ("fictional", monotonic() + 60))
    client.cookies.set(google_auth.SESSION, "sample")
    monkeypatch.setenv("VISION_PROVIDER", "gemini")
    monkeypatch.setenv("VISION_MODEL", "gemini-test")
    monkeypatch.setenv("GEMINI_API_KEY", "fake-vision-key")
    monkeypatch.setenv("FDC_API_KEY", "fake-usda-key")
    return client


@pytest.fixture
def photo():
    result = io.BytesIO()
    exif = Image.Exif()
    exif[270] = "private-metadata"
    Image.new("RGB", (1600, 100)).save(result, "PNG", exif=exif)
    return result.getvalue()


def mock_services(monkeypatch, handle):
    real = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handle), **kw)
    )


async def test_owner_required(client):
    assert (await client.get(VISION)).status_code == 401
    for url in (PHOTO, SEARCH, PREVIEW, ESTIMATE):
        assert (await client.post(url)).status_code == 401


async def test_permissions_and_upload_validation(owner, photo, monkeypatch):
    mock_services(monkeypatch, lambda req: pytest.fail("no provider calls expected"))
    for url in (PHOTO, SEARCH, PREVIEW, ESTIMATE):
        assert (await owner.post(url.split("&")[0])).status_code == 422
        assert (await owner.post(url.replace("personal", "demo"))).status_code == 422
    assert (await owner.post(PHOTO, headers={"Origin": "https://example.org"})).status_code == 403
    assert (await owner.post(PHOTO, content=photo)).status_code == 415
    assert (
        await owner.post(PHOTO, content=photo, headers={"Content-Type": "image/jpeg"})
    ).status_code == 422
    for bad in [b"", b"invalid"]:
        assert (await owner.post(PHOTO, content=bad, headers=PNG)).status_code == 422
    monkeypatch.setattr(analysis, "MAX_PHOTO_BYTES", 5)

    async def chunks():
        yield b"123"
        yield b"456"

    for body in [photo, chunks()]:
        assert (await owner.post(PHOTO, content=body, headers=PNG)).status_code == 413
    monkeypatch.delenv("GEMINI_API_KEY")
    assert (await owner.get(VISION)).status_code == 503


async def test_analysis_to_confirmed_meal(owner, photo, monkeypatch, db):
    calls = []

    def handle(req):
        calls.append(req.url.host)
        if req.url.host == "generativelanguage.googleapis.com":
            parts = json.loads(req.content)["contents"][0]["parts"]
            image = base64.b64decode(parts[1]["inlineData"]["data"])
            assert b"private-metadata" not in image
            assert Image.open(io.BytesIO(image)).format == "JPEG"
            alternative = {"food": "cream", "low_g": 30, "high_g": 60}
            item = {"food": "ice cream", "low_g": 80, "high_g": 120, "alternatives": [alternative]}
            content = json.dumps({"items": [item], "uncertainties": ["topping"]})
            candidate = {"finishReason": "STOP", "content": {"parts": [{"text": content}]}}
            return httpx.Response(200, json={"candidates": [candidate], "modelVersion": "v1"})
        assert req.url.host == "api.nal.usda.gov"
        assert req.url.params["api_key"] == "fake-usda-key"
        assert "x-goog-api-key" not in req.headers
        food = {"fdcId": 123, "description": "Sample cream", "dataType": "SR Legacy"}
        if req.url.path.endswith("/search"):
            assert req.url.params["query"] == "cream"
            return httpx.Response(200, json={"foods": [food]})
        assert req.url.path.endswith("/food/123")
        food["foodNutrients"] = [{"nutrient": {"id": 1008, "unitName": "kcal"}, "amount": 200}]
        return httpx.Response(200, json=food)

    mock_services(monkeypatch, handle)
    count = text("SELECT count(*) FROM app.meals")
    before = db.scalar(count)
    destination = await owner.get(VISION)
    assert "fake-vision-key" not in destination.text
    assert destination.json()["model"] == "gemini-test"
    assert not calls
    response = await owner.post(PHOTO, headers=PNG, content=photo)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    estimate = response.json()
    assert estimate["analysis"]["items"][0]["alternatives"][0]["food"] == "cream"
    assert calls == ["generativelanguage.googleapis.com"]
    matches = await owner.post(SEARCH, json={"query": "cream"})
    selected = matches.json()[0]["fdc_id"]
    preview = await owner.post(
        PREVIEW, json={"fdc_id": selected, "confirmed_weight_g": 45, "suggestion_index": 0}
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["amounts"]["energy_kcal"] == "90"
    assert preview.json()["amounts"]["fat_g"] is None
    assert db.scalar(count) == before
    # Only fictional data is written, inside the rollback-only demo fixture.
    saved = await owner.post(
        BASE + "?dataset=demo",
        json={
            "consumed_at": "2025-10-01T18:00:00Z",
            "meal_type": "snack",
            "zone": "UTC",
            "items": [preview.json()["item"]],
            "estimation": estimate,
        },
    )
    assert saved.status_code == 201, saved.text
    assert saved.json()["totals"]["energy_kcal"] == "90.00"
    assert len(calls) == 3
    db.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


@pytest.mark.parametrize("status,expected", [(429, 429), (403, 502), (200, 502), (None, 504)])
async def test_provider_errors_are_private(owner, photo, monkeypatch, status, expected):
    def handle(req):
        if status is None:
            raise httpx.ReadTimeout("sensitive")
        return httpx.Response(status, text="sensitive")

    mock_services(monkeypatch, handle)
    for response in [
        await owner.post(PHOTO, headers=PNG, content=photo),
        await owner.post(SEARCH, json={"query": "sample"}),
    ]:
        assert response.status_code == expected
        assert "sensitive" not in response.text and "fake-" not in response.text


@pytest.mark.parametrize("provider", ["gemini", "openai_compatible"])
async def test_estimate_review_and_save(owner, db, monkeypatch, provider):
    monkeypatch.setenv("VISION_PROVIDER", provider)
    monkeypatch.setenv("VISION_BASE_URL", "http://localhost:11434/v1")
    query = "cooked bean curd skin"
    estimate = dict(
        energy_kcal_100g=160,
        protein_g_100g=12,
        carbohydrate_g_100g=10,
        fat_g_100g=8,
        assumptions="Rehydrated, no added oil",
    )

    def handle(request):
        body = json.loads(request.content)
        assert query in request.content.decode()
        assert "inlineData" not in body and b"image_url" not in request.content
        answer = json.dumps(estimate)
        if provider == "gemini":
            assert len(body["contents"][0]["parts"]) == 1
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {"finishReason": "STOP", "content": {"parts": [{"text": answer}]}}
                    ]
                },
            )
        return httpx.Response(
            200, json={"choices": [{"finish_reason": "stop", "message": {"content": answer}}]}
        )

    mock_services(monkeypatch, handle)
    count = text("SELECT count(*) FROM app.meals")
    before = db.scalar(count)
    response = await owner.post(ESTIMATE, json={"query": query})
    assert response.status_code == 200, response.text
    draft = response.json()
    assert draft["provider"] == provider
    assert db.scalar(count) == before
    nutrients = draft.pop("estimate")
    name = draft.pop("food_name")
    review = dict(draft, assumptions=nutrients.pop("assumptions"), confirmed=False)
    item = dict(
        nutrients,
        food_name=name,
        confirmed_weight_g=50,
        ai_nutrition=review,
        nutrition_source="ai_estimated",
    )
    meal = dict(
        consumed_at="2026-02-02T18:00:00Z",
        zone="UTC",
        meal_type="dinner",
        items=[
            item,
            dict(
                food_name="Rice",
                confirmed_weight_g=100,
                energy_kcal_100g=120,
                fdc_id=10,
                retrieved_at="2026-02-02T18:00:00Z",
            ),
        ],
    )
    url = BASE + "?dataset=demo"
    assert (await owner.post(url, json=meal)).status_code == 422
    review["confirmed"] = True
    item["fdc_id"] = 20
    item["retrieved_at"] = draft["estimated_at"]
    assert (await owner.post(url, json=meal)).status_code == 422
    del item["fdc_id"], item["retrieved_at"]
    saved = await owner.post(url, json=meal)
    assert saved.status_code == 201, saved.text
    result = saved.json()
    assert result["totals"]["energy_kcal"] == "200.00"
    assert [i["nutrition_source"] for i in result["items"]] == ["ai_estimated", "usda"]
    assert result["items"][0]["ai_nutrition"]["provider"] == provider
    assert (
        db.scalar(
            text("select ai_estimated_items from staging.int_daily_meals where date='2026-02-02'")
        )
        == 1
    )
    estimate["protein_g_100g"] = 99
    assert (await owner.post(ESTIMATE, json={"query": query})).status_code == 502
