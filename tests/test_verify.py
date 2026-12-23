import pytest
from sqlalchemy import text
from sqlalchemy.exc import InternalError
from sqlalchemy.orm import Session

from app import service
from tests.helpers import AUTOPAY, VERIFY, autopay, register

MISMATCH = {
    "success": False,
    "verified": False,
    "error": "PURCHASE_ID_MISMATCH",
    "message": "Purchase ID does not match.",
}
NOT_FOUND = {
    "success": False,
    "verified": False,
    "error": "PURCHASE_RECORD_NOT_FOUND",
    "message": "No existing purchase record found.",
}


def verify(client, user_id="1001", purchase_id="PUR_1"):
    return client.post(VERIFY, json={"user_id": user_id, "purchase_id": purchase_id})


def test_correct_purchase_id_returns_its_order_id(client):
    register(client)

    response = verify(client)

    assert response.status_code == 200
    assert response.json() == {
        "success": True,
        "verified": True,
        "purchase_id": "PUR_1",
        "order_id": "ORD_1",
        "message": "Purchase ID verified successfully.",
    }


def test_older_purchases_of_the_user_still_verify(client):
    register(client)
    register(client, purchase_id="PUR_2", order_id="ORD_2")

    assert verify(client, purchase_id="PUR_1").json()["order_id"] == "ORD_1"
    assert verify(client, purchase_id="PUR_2").json()["order_id"] == "ORD_2"


@pytest.mark.parametrize("wrong", ["PUR_999", "pur_1"])
def test_wrong_purchase_id_returns_409(client, wrong):
    register(client)

    response = verify(client, purchase_id=wrong)

    assert response.status_code == 409
    assert response.json() == MISMATCH


def test_user_without_records_gets_404(client):
    register(client)

    response = verify(client, user_id="3003", purchase_id="PUR_999")

    assert response.status_code == 404
    assert response.json() == NOT_FOUND


def test_another_users_order_id_is_never_returned(client):
    register(client)
    register(client, user_id="2002", purchase_id="PUR_2", order_id="ORD_2")

    with_own_records = verify(client, user_id="2002", purchase_id="PUR_1")
    without_records = verify(client, user_id="3003", purchase_id="PUR_1")

    assert (with_own_records.status_code, with_own_records.json()) == (409, MISMATCH)
    assert (without_records.status_code, without_records.json()) == (404, NOT_FOUND)


def test_verification_changes_nothing(client, snapshot):
    register(client)
    assert client.post(AUTOPAY, json=autopay()).status_code == 200
    before = snapshot()

    for user_id, purchase_id in [("1001", "PUR_1"), ("1001", "PUR_9"), ("3003", "PUR_1")]:
        verify(client, user_id=user_id, purchase_id=purchase_id)

    assert snapshot() == before


def test_database_refuses_writes_in_the_verification_transaction(client, clean_db):
    register(client)

    with Session(clean_db) as session:
        assert service.verify_purchase(session, "1001", "PUR_1") == "ORD_1"
        with pytest.raises(InternalError, match="read-only transaction"):
            session.execute(text("UPDATE purchases SET order_id = 'CHANGED'"))
