from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

PURCHASES = "/api/v1/purchases"
VERIFY = "/api/v1/renewals/verify-purchase"
AUTOPAY = "/api/v1/autopay/associate"


def purchase(user_id="1001", purchase_id="PUR_1", order_id="ORD_1"):
    return {"user_id": user_id, "purchase_id": purchase_id, "order_id": order_id}


def autopay(autopay_id="AUTO_1", **record):
    return {**purchase(**record), "autopay_id": autopay_id}


def register(client, **record):
    response = client.post(PURCHASES, json=purchase(**record))
    assert response.status_code == 201, response.text


def post_at_once(client, url, bodies):
    """Send all the requests at the same moment, one thread each."""
    start = Barrier(len(bodies))

    def send(body):
        start.wait()
        return client.post(url, json=body)

    with ThreadPoolExecutor(max_workers=len(bodies)) as pool:
        return list(pool.map(send, bodies))
