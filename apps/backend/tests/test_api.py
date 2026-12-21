import pytest

PROFILE = "/api/v1/profile"
DEMO_PROFILE = PROFILE + "?dataset=demo"
pytestmark = pytest.mark.anyio


async def test_liveness(client):
    assert (await client.get("/health")).json() == {"status": "ok"}


async def test_profile_dataset_selection(client):
    assert (await client.get(PROFILE)).json()["dataset"] == "demo"
    assert (await client.put(PROFILE, json={})).status_code == 422
    assert (await client.get(PROFILE + "?dataset=other")).status_code == 422


async def test_replace_profile_and_reset_omitted_fields(client):
    data = {"display_name": "Example", "height_cm": 175, "timezone": "UTC"}
    response = await client.put(DEMO_PROFILE, json=data)
    assert response.status_code == 200
    assert (await client.get(PROFILE)).json() == response.json()
    assert response.json()["display_name"] == "Example"

    reset = await client.put(DEMO_PROFILE, json={})
    assert reset.json() == {
        "dataset": "demo",
        "display_name": None,
        "height_cm": None,
        "timezone": "America/Vancouver",
        "hide_weight": False,
    }


@pytest.mark.parametrize(
    "invalid", [{"timezone": "Mars/Base"}, {"height_cm": 0}, {"user_id": "override"}]
)
async def test_reject_invalid_profile(client, invalid):
    assert (await client.put(DEMO_PROFILE, json=invalid)).status_code == 422


async def test_reject_foreign_origin_and_host(client):
    response = await client.put(DEMO_PROFILE, headers={"origin": "https://example.org"}, json={})
    assert response.status_code == 403
    assert (await client.get(PROFILE, headers={"host": "example.org"})).status_code == 400
