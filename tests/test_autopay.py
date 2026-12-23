from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import text

from tests.helpers import AUTOPAY, autopay, post_at_once, register


def current(clean_db):
    """(purchase_id, autopay_id, status) rows."""
    with clean_db.connect() as conn:
        query = text("SELECT purchase_id, autopay_id, status FROM autopay ORDER BY id")
        return [tuple(row) for row in conn.execute(query)]


def history(clean_db):
    """(old_autopay_id, new_autopay_id) rows."""
    with clean_db.connect() as conn:
        query = text("SELECT old_autopay_id, new_autopay_id FROM autopay_audit ORDER BY id")
        return [tuple(row) for row in conn.execute(query)]


def test_association_is_saved_as_unverified(client, clean_db):
    register(client)

    response = client.post(AUTOPAY, json=autopay())

    assert response.status_code == 200
    assert response.json() == {
        "success": True,
        "message": "Autopay ID saved.",
        "status": "unverified",
        **autopay(),
    }
    assert current(clean_db) == [("PUR_1", "AUTO_1", "unverified")]
    assert history(clean_db) == [(None, "AUTO_1")]


def test_repeating_the_same_association_writes_nothing(client, snapshot):
    register(client)
    client.post(AUTOPAY, json=autopay())
    before = snapshot()

    response = client.post(AUTOPAY, json=autopay())

    assert response.status_code == 200
    assert response.json()["message"] == "Autopay ID was already saved."
    assert snapshot() == before


def test_update_replaces_the_id_and_keeps_history(client, clean_db):
    register(client)
    client.post(AUTOPAY, json=autopay())

    response = client.post(AUTOPAY, json=autopay("AUTO_2"))

    assert response.status_code == 200
    assert response.json()["message"] == "Autopay ID updated."
    assert current(clean_db) == [("PUR_1", "AUTO_2", "unverified")]
    assert history(clean_db) == [(None, "AUTO_1"), ("AUTO_1", "AUTO_2")]


def test_only_a_changed_id_loses_verified_status(client, clean_db):
    register(client)
    client.post(AUTOPAY, json=autopay())
    with clean_db.begin() as conn:  # as after confirmation by the payment provider
        conn.execute(text("UPDATE autopay SET status = 'verified'"))

    assert client.post(AUTOPAY, json=autopay()).json()["status"] == "verified"
    assert client.post(AUTOPAY, json=autopay("AUTO_2")).json()["status"] == "unverified"


@pytest.mark.parametrize(
    ("record", "status", "error"),
    [
        ({"order_id": "ORD_999"}, 409, "ORDER_ID_MISMATCH"),
        ({"order_id": "ORD_2"}, 409, "ORDER_ID_MISMATCH"),  # the user's other order
        ({"purchase_id": "PUR_999"}, 409, "PURCHASE_ID_MISMATCH"),
        ({"purchase_id": "PUR_3", "order_id": "ORD_3"}, 409, "PURCHASE_ID_MISMATCH"),
        ({"user_id": "2002"}, 409, "PURCHASE_ID_MISMATCH"),
        ({"user_id": "4004"}, 404, "PURCHASE_RECORD_NOT_FOUND"),
    ],
    ids=["wrong-order", "other-order", "wrong-purchase", "others-record", "as-other", "no-record"],
)
def test_mismatch_is_rejected_without_changes(client, snapshot, record, status, error):
    register(client)
    register(client, purchase_id="PUR_2", order_id="ORD_2")
    register(client, user_id="2002", purchase_id="PUR_3", order_id="ORD_3")
    client.post(AUTOPAY, json=autopay())
    before = snapshot()

    response = client.post(AUTOPAY, json=autopay("AUTO_NEW", **record))

    assert response.status_code == status
    assert response.json()["error"] == error
    assert snapshot() == before


def test_one_autopay_id_can_cover_the_same_users_renewal(client, clean_db):
    register(client)
    register(client, purchase_id="PUR_2", order_id="ORD_2")

    assert client.post(AUTOPAY, json=autopay()).status_code == 200
    renewal = autopay(purchase_id="PUR_2", order_id="ORD_2")
    assert client.post(AUTOPAY, json=renewal).status_code == 200
    assert [row[1] for row in current(clean_db)] == ["AUTO_1", "AUTO_1"]


@pytest.mark.parametrize("already_has_one", [False, True], ids=["create", "update"])
def test_another_users_autopay_id_is_rejected(client, snapshot, already_has_one):
    other = {"user_id": "2002", "purchase_id": "PUR_2", "order_id": "ORD_2"}
    register(client)
    register(client, **other)
    client.post(AUTOPAY, json=autopay())
    if already_has_one:
        client.post(AUTOPAY, json=autopay("AUTO_2", **other))
    before = snapshot()

    response = client.post(AUTOPAY, json=autopay("AUTO_1", **other))

    assert response.status_code == 409
    assert response.json()["error"] == "AUTOPAY_ID_IN_USE"
    assert snapshot() == before


def test_two_users_claiming_one_autopay_id_at_once(client, clean_db):
    for round_number in range(15):
        bodies = []
        for user in ("a", "b"):
            record = {
                "user_id": f"{user}{round_number}",
                "purchase_id": f"PUR_{user}{round_number}",
                "order_id": f"ORD_{user}{round_number}",
            }
            register(client, **record)
            bodies.append(autopay(f"AUTO_{round_number}", **record))

        responses = post_at_once(client, AUTOPAY, bodies)

        assert sorted(r.status_code for r in responses) == [200, 409]
    assert len(current(clean_db)) == 15


def test_writers_of_one_autopay_id_wait_for_each_other(client, clean_db):
    # The race above rarely hits the deadlock window, so check the lock itself.
    register(client)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with clean_db.begin() as other_writer:
            other_writer.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended('AUTO_1', 0))")
            )
            pending = pool.submit(client.post, AUTOPAY, json=autopay())
            with pytest.raises(TimeoutError):
                pending.result(timeout=1)

        assert pending.result(timeout=10).status_code == 200


def test_simultaneous_updates_leave_one_row_and_a_complete_history(client, clean_db):
    register(client)
    bodies = [autopay(f"AUTO_{n}") for n in range(10)]

    responses = post_at_once(client, AUTOPAY, bodies)

    assert [r.status_code for r in responses] == [200] * 10
    changes = history(clean_db)
    assert len(changes) == 10
    # Each change starts from where the previous one ended: none was lost.
    assert [old for old, _ in changes] == [None] + [new for _, new in changes[:-1]]
    assert [row[1] for row in current(clean_db)] == [changes[-1][1]]
