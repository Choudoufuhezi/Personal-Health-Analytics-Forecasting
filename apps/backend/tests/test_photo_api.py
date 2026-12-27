import base64
import io
import json
from datetime import UTC, datetime, timedelta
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
RESOLVE = BASE + "/foods/resolve?dataset=personal&consent=matching"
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
    for url in (PHOTO, SEARCH, PREVIEW, ESTIMATE, RESOLVE):
        assert (await client.post(url)).status_code == 401


async def test_permissions_and_upload_validation(owner, photo, monkeypatch):
    mock_services(monkeypatch, lambda req: pytest.fail("no provider calls expected"))
    for url in (PHOTO, SEARCH, PREVIEW, ESTIMATE, RESOLVE):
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


def ingredient(name):
    return dict(
        food=name,
        canonical_name=name,
        preparation="cooked",
        low_g=75,
        high_g=125,
        search_terms=[],
        impact_kcal=0,
        alternatives=[],
    )


async def test_dish_resolution_and_library(owner, photo, monkeypatch, db):
    from app.db import Dataset
    from app.meals import resolution
    from app.measurements.routes import session

    # Route this owner-only lookup to the rollback fixture, never a personal connection.
    monkeypatch.setattr(resolution, "session", lambda dataset: session(Dataset.demo))
    calls = []
    dish = dict(
        name="Noodle soup",
        basis="ingredients",
        ingredients=[ingredient("noodle soup"), ingredient("noodles"), ingredient("black fungus")],
    )

    def handle(req):
        calls.append(req.url.path)
        if req.url.host == "generativelanguage.googleapis.com":
            parts = json.loads(req.content)["contents"][0]["parts"]
            if len(parts) == 2:
                content = {"dishes": [dish], "uncertainties": []}
            elif "Choose at most" in parts[0]["text"]:
                assert "Beans" not in parts[0]["text"]
                content = {"choices": [{"index": 0, "fdc_id": 17}, {"index": 1, "fdc_id": 17}]}
            else:
                assert "black fungus" in parts[0]["text"] and "noodles" not in parts[0]["text"]
                content = {
                    "estimates": [
                        dict(
                            index=1,
                            energy_kcal_100g=40,
                            protein_g_100g=2,
                            carbohydrate_g_100g=7,
                            fat_g_100g=0,
                            assumptions="Rehydrated and boiled",
                        )
                    ]
                }
            candidate = {
                "finishReason": "STOP",
                "content": {"parts": [{"text": json.dumps(content)}]},
            }
            return httpx.Response(200, json={"candidates": [candidate]})
        food = dict(fdcId=17, description="Noodles, egg, cooked", dataType="SR Legacy")
        if req.url.path.endswith("/search"):
            if "noodles" not in req.url.params["query"]:
                food.update(fdcId=22, description="Beans, black, cooked")
            return httpx.Response(200, json={"foods": [food]})
        assert req.url.path.endswith("/food/17")
        food["foodNutrients"] = [
            dict(nutrient=dict(id=id, unitName=unit), amount=amount)
            for id, unit, amount in [
                (1008, "kcal", 130),
                (1003, "g", 3),
                (1004, "g", 2),
                (1005, "g", 25),
            ]
        ]
        return httpx.Response(200, json=food)

    mock_services(monkeypatch, handle)
    before = db.scalar(text("SELECT count(*) FROM app.meals"))
    estimate = (await owner.post(PHOTO, headers=PNG, content=photo)).json()
    items = estimate["analysis"]["items"]
    assert [f["food"] for f in items] == ["noodles", "black fungus"]
    assert items[0]["detail"]["dish_name"] == "Noodle soup"
    first = await owner.post(RESOLVE, json={"items": items})
    assert first.status_code == 200, first.text
    assert [r["source"] for r in first.json()] == ["usda", "review"]
    assert first.json()[1]["draft"] is None
    selected = first.json()[0]["item"]
    selected["confirmed_weight_g"] = "80"
    second = await owner.post(RESOLVE + "_and_nutrition", json={"items": items})
    draft = second.json()[1]
    assert draft["source"] == "ai" and draft["item"] is None
    assert draft["draft"]["estimate"]["assumptions"] == "Rehydrated and boiled"
    assert db.scalar(text("SELECT count(*) FROM app.meals")) == before
    saved = await owner.post(
        BASE + "?dataset=demo",
        json=dict(
            consumed_at="2025-04-20T12:00:00Z",
            zone="UTC",
            meal_type="lunch",
            items=[selected],
            estimation=estimate,
        ),
    )
    assert saved.status_code == 201, saved.text
    receipt = saved.json()
    assert receipt["totals"]["energy_kcal"] == "104.00"
    assert receipt["estimation"]["analysis"]["items"][0]["food"] == "noodles"
    assert receipt["items"][0]["suggestion_index"] == 0
    assert receipt["items"][0]["fdc_id"] == 17
    assert receipt["items"][0]["nutrition_source"] == "usda"
    calls.clear()
    larger = dict(items[0], low_g=120, high_g=180)
    again = await owner.post(RESOLVE, json={"items": [larger]})
    assert again.json()[0]["source"] == "library"
    assert float(again.json()[0]["item"]["confirmed_weight_g"]) == 150
    assert not calls
    # The only active revision now points to a stale provider lookup.
    selected["retrieved_at"] = (datetime.now(UTC) - timedelta(days=91)).isoformat()
    revised = await owner.put(
        BASE + "/" + receipt["id"] + "?dataset=demo&expected_revision=1",
        json=dict(
            consumed_at=receipt["consumed_at"],
            zone="UTC",
            meal_type="lunch",
            items=[selected],
            estimation=estimate,
        ),
    )
    assert revised.status_code == 200, revised.text
    refreshed = await owner.post(RESOLVE, json={"items": items[:1]})
    assert refreshed.json()[0]["source"] == "usda"
    assert any(path.endswith("/food/17") for path in calls)
    db.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


@pytest.mark.parametrize(
    "query,description",
    [
        ("cooked bean curd skin", "Potatoes boiled cooked in skin"),
        ("black fungus cooked", "Beans black cooked"),
        ("enoki cooked", "Enoki dried"),
        ("cooked noodles", "Noodles raw"),
        ("cooked beef", "Beef noodle soup cooked"),
        ("whipped cream", "Ice cream whipped"),
    ],
)
async def test_bad_matches_filtered(query, description):
    from app.meals.matching import compatible

    assert not compatible(query, description)


async def test_failed_search_and_provider_fail_closed(owner, monkeypatch):
    from app.meals import resolution

    monkeypatch.setattr(resolution, "library", lambda: {})
    mock_services(monkeypatch, lambda req: httpx.Response(429))
    result = await owner.post(
        RESOLVE + "_and_nutrition",
        json={"items": [dict(food="toast", low_g=20, high_g=40, alternatives=[])]},
    )
    assert result.json() == [dict(source="review", item=None, draft=None)]


async def test_multiple_dish_representations_keep_one_basis():
    from app.vision.schemas import parse_photo

    dishes = [
        dict(name="Noodle soup", basis="whole", ingredients=[ingredient("soup")]),
        dict(
            name="Soup, noodle",
            basis="ingredients",
            ingredients=[ingredient("noodles"), ingredient("broth")],
        ),
        dict(name="Tea", basis="whole", ingredients=[ingredient("tea")]),
    ]
    result = parse_photo(json.dumps(dict(dishes=dishes, uncertainties=[])))
    assert [item.food for item in result.items] == ["noodles", "broth", "tea"]
    assert [item.detail.basis for item in result.items] == ["ingredients", "ingredients", "whole"]


@pytest.mark.parametrize(
    "parent",
    [
        "Soup, noodle",
        pytest.param(
            "beef noodle soup",
            marks=pytest.mark.xfail(
                strict=True, raises=AssertionError, reason="R1-01: renamed parent survives parsing"
            ),
        ),
    ],
)
async def test_decomposed_bowl_contributes_only_its_components(parent):
    from app.vision.schemas import parse_photo

    bowl = dict(
        name="Noodle soup",
        basis="ingredients",
        ingredients=[ingredient(parent), ingredient("beef"), ingredient("noodles")],
    )
    result = parse_photo(json.dumps(dict(dishes=[bowl], uncertainties=[])))
    assert [item.food for item in result.items] == ["beef", "noodles"]


@pytest.fixture
def lookup_batch(owner, monkeypatch):
    """Only exact USDA candidates. Any vision or fallback request fails the test."""
    from app.meals import resolution

    monkeypatch.setattr(resolution, "library", lambda: {})
    foods = {
        11: dict(fdcId=11, description="cooked rice", dataType="SR Legacy"),
        12: dict(fdcId=12, description="cooked oats", dataType="SR Legacy"),
    }
    calls = []
    failure = None

    def handle(req):
        assert req.url.host == "api.nal.usda.gov"
        if req.url.path.endswith("/search"):
            query = req.url.params["query"]
            calls.append(query)
            assert query in {"cooked rice", "cooked oats"}
            if query == "cooked rice":
                if failure == "empty":
                    return httpx.Response(200, json={"foods": []})
                if failure == "timeout":
                    raise httpx.ReadTimeout("private lookup details", request=req)
                if failure in (429, 503):
                    return httpx.Response(failure, text="private lookup details")
            food = foods[11 if query == "cooked rice" else 12]
            return httpx.Response(200, json={"foods": [food]})
        key = int(req.url.path.split("/")[-1])
        nutrients = [
            dict(nutrient=dict(id=code, unitName=unit), amount=amount)
            for code, unit, amount in [
                (1008, "kcal", 130),
                (1003, "g", 3),
                (1004, "g", 0),
                (1005, "g", 25),
            ]
        ]
        if key == 11 and failure == "missing nutrient":
            nutrients.pop()
        return httpx.Response(200, json=dict(foods[key], foodNutrients=nutrients))

    mock_services(monkeypatch, handle)

    async def run(problem, *, retry=False):
        nonlocal failure
        failure = problem
        calls.clear()
        names = ["cooked rice"] if retry else ["cooked rice", "cooked oats"]
        items = [dict(food=name, low_g=80, high_g=120, alternatives=[]) for name in names]
        response = await owner.post(RESOLVE, json={"items": items})
        assert response.status_code == 200, response.text
        assert sorted(calls) == sorted(names)
        assert "private lookup details" not in response.text
        return response.json()

    return run


@pytest.mark.parametrize("problem", ["empty", 429, 503, "timeout", "missing nutrient"])
async def test_partial_lookup_preserves_order_portions_and_retry(lookup_batch, problem):
    unresolved, oats = await lookup_batch(problem)
    assert unresolved["source"] == "review"
    assert unresolved["item"] is None and unresolved["draft"] is None
    assert oats["source"] == "usda"
    assert oats["item"]["fdc_id"] == 12 and oats["item"]["suggestion_index"] == 1
    assert float(oats["item"]["confirmed_weight_g"]) == 100
    assert float(oats["item"]["fat_g_100g"]) == 0
    (rice,) = await lookup_batch(None, retry=True)
    assert rice["source"] == "usda" and rice["item"]["fdc_id"] == 11


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="R1-02: review loses provider status")
async def test_rate_limit_can_be_distinguished_from_no_match(lookup_batch):
    empty, _ = await lookup_batch("empty")
    limited, _ = await lookup_batch(429)
    assert limited != empty


async def test_preparation_candidates_still_require_selection():
    from app.meals.matching import Lookup, compatible
    from app.meals.resolution import choose_ids
    from app.vision.schemas import FoodSuggestion

    class NoSelection:
        def rank(self, prompt):
            raise httpx.ReadTimeout("timeout")

    for term, name in [
        ("chicken breast grilled", "Chicken, breast, roasted"),
        ("boiled rice", "Rice, cooked, steamed"),
    ]:
        assert compatible(term, name)
        food = FoodSuggestion(food=term, low_g=50, high_g=80, alternatives=[])
        assert choose_ids(NoSelection(), [Lookup.from_food(food)], {0: {11: name}}) == {}


async def test_aliases_keep_preparation():
    from app.meals.matching import compatible

    assert compatible("cooked black fungus", "Wood ear mushrooms boiled")
    assert compatible("bean curd skin cooked", "Yuba steamed")
    assert compatible("enoki mushrooms cooked", "Enokitake cooked")
    assert compatible("Napa cabbage boiled", "Cabbage, Chinese (pe-tsai), cooked, boiled")


async def test_vision_schema_limit_diagnostic_is_sanitized(owner, photo, monkeypatch):
    mock_services(
        monkeypatch,
        lambda req: httpx.Response(
            400, json={"error": {"message": "Schema produces too many states: sensitive value"}}
        ),
    )
    result = await owner.post(PHOTO, headers=PNG, content=photo)
    assert result.status_code == 502
    assert result.json() == {"detail": "Vision schema too complex"}
