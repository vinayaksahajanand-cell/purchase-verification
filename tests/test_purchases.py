import pytest

from tests.helpers import PURCHASES, VERIFY, post_at_once, purchase, register


def test_new_purchase_is_saved(client, snapshot):
    response = client.post(PURCHASES, json=purchase())

    assert response.status_code == 201
    assert response.json() == {"success": True, "message": "Purchase saved.", **purchase()}
    assert len(snapshot()["purchases"]) == 1


def test_identical_repeat_succeeds_without_writing(client, snapshot):
    register(client)
    before = snapshot()

    response = client.post(PURCHASES, json=purchase())

    assert response.status_code == 200
    assert response.json()["message"] == "Purchase was already saved."
    assert snapshot() == before


@pytest.mark.parametrize(
    ("body", "error"),
    [
        (purchase(user_id="2002"), "DUPLICATE_PURCHASE_ID"),
        (purchase(user_id="2002", order_id="ORD_2"), "DUPLICATE_PURCHASE_ID"),
        (purchase(order_id="ORD_2"), "DUPLICATE_PURCHASE_ID"),
        (purchase(purchase_id="PUR_2"), "DUPLICATE_ORDER_ID"),
        (purchase(user_id="2002", purchase_id="PUR_2"), "DUPLICATE_ORDER_ID"),
    ],
    ids=["reassign", "reassign-new-order", "new-order", "reuse-order", "steal-order"],
)
def test_conflicting_registration_is_rejected(client, snapshot, body, error):
    register(client)
    before = snapshot()

    response = client.post(PURCHASES, json=body)

    assert response.status_code == 409
    assert response.json()["error"] == error
    assert "1001" not in response.text, "must not say who owns the ID"
    assert snapshot() == before


def test_renewal_adds_a_record_and_keeps_history(client, snapshot):
    register(client)
    register(client, purchase_id="PUR_2", order_id="ORD_2")

    assert [row[2:5] for row in snapshot()["purchases"]] == [
        ("1001", "PUR_1", "ORD_1"),
        ("1001", "PUR_2", "ORD_2"),
    ]


def test_numeric_user_id_is_the_same_user_as_its_string_form(client):
    assert client.post(PURCHASES, json=purchase(user_id=1001)).status_code == 201

    response = client.post(VERIFY, json={"user_id": "1001", "purchase_id": "PUR_1"})

    assert response.status_code == 200


def test_only_one_user_can_win_a_simultaneous_registration(client, snapshot):
    bodies = [purchase(user_id=str(n), order_id=f"ORD_{n}") for n in range(10)]

    responses = post_at_once(client, PURCHASES, bodies)

    assert sorted(r.status_code for r in responses) == [201] + [409] * 9
    assert len(snapshot()["purchases"]) == 1
