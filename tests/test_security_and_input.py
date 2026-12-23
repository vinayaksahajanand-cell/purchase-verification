import pytest

from tests.helpers import AUTOPAY, PURCHASES, VERIFY, autopay, purchase, register

VALID_BODIES = {
    PURCHASES: purchase(),
    VERIFY: {"user_id": "1001", "purchase_id": "PUR_1"},
    AUTOPAY: autopay(),
}
UNAUTHORIZED = {
    "success": False,
    "error": "UNAUTHORIZED",
    "message": "A valid API key is required.",
}


@pytest.mark.parametrize("url", VALID_BODIES)
@pytest.mark.parametrize("key", [None, "", "wrong-key"])
def test_request_without_the_api_key_is_rejected_and_writes_nothing(client, snapshot, url, key):
    register(client, purchase_id="PUR_0", order_id="ORD_0")
    before = snapshot()
    del client.headers["X-API-Key"]
    headers = {} if key is None else {"X-API-Key": key}

    response = client.post(url, json=VALID_BODIES[url], headers=headers)

    assert response.status_code == 401
    assert response.json() == UNAUTHORIZED
    assert snapshot() == before


@pytest.mark.parametrize("url", VALID_BODIES)
@pytest.mark.parametrize(
    "bad_value", ["", "   ", "PUR 1", " PUR_1", "PUR\x001", "x" * 129, None, 12345]
)
def test_invalid_purchase_id_returns_400(client, url, bad_value):
    response = client.post(url, json={**VALID_BODIES[url], "purchase_id": bad_value})

    assert response.status_code == 400
    assert response.json() == {
        "success": False,
        "error": "INVALID_PURCHASE_ID",
        "message": "A valid Purchase ID is required.",
    }


@pytest.mark.parametrize("url", VALID_BODIES)
def test_missing_purchase_id_returns_400(client, url):
    body = {k: v for k, v in VALID_BODIES[url].items() if k != "purchase_id"}

    response = client.post(url, json=body)

    assert response.status_code == 400
    assert response.json()["error"] == "INVALID_PURCHASE_ID"


@pytest.mark.parametrize(
    "change",
    [{"user_id": True}, {"user_id": 1.5}, {"order_id": ""}, {"status": "verified"}],
)
def test_other_invalid_or_unknown_fields_return_400(client, snapshot, change):
    response = client.post(PURCHASES, json={**purchase(), **change})

    assert response.status_code == 400
    assert response.json()["error"] == "INVALID_REQUEST"
    assert next(iter(change)) in response.json()["message"]
    assert snapshot()["purchases"] == []


@pytest.mark.parametrize("body", [b"not json", b"[]", b""])
def test_body_that_is_not_a_json_object_returns_400(client, body):
    response = client.post(PURCHASES, content=body, headers={"Content-Type": "application/json"})

    assert response.status_code == 400
    assert response.json()["error"] == "INVALID_REQUEST"


def test_swagger_documents_the_three_apis(client):
    assert client.get("/docs").status_code == 200

    schema = client.get("/openapi.json").json()

    assert set(schema["paths"]) == {PURCHASES, VERIFY, AUTOPAY}
    assert schema["components"]["securitySchemes"]["APIKeyHeader"]["name"] == "X-API-Key"
    for path in schema["paths"].values():
        assert path["post"]["security"] == [{"APIKeyHeader": []}]
        assert "422" not in path["post"]["responses"]
        assert {"400", "401", "409"} <= set(path["post"]["responses"])
