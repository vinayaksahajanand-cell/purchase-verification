# Purchase Verification API: Integration Guide

This service stores Purchase ID / Order ID pairs, verifies a Purchase ID at renewal time,
and keeps track of Autopay IDs. Your backend calls it over HTTP.

```
Customer app -> your backend (logs the customer in) -> this service -> PostgreSQL
```

It has no user logins and does not talk to any payment gateway.

## 1. Run the service

`http://127.0.0.1:8000` only works on the machine that runs the service. Run your own
copy for development, and deploy it to a server for production.

You need Python 3.12 and Docker. In PowerShell, from the project folder:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item .env.example .env        # then replace every CHANGE_ME
docker compose up -d --wait
.\.venv\Scripts\python -m alembic upgrade head
.\.venv\Scripts\python -m uvicorn app.main:app
```

For Linux or macOS commands, see `README.md`.

In `.env`:

- `SERVICE_API_KEY` must be at least 32 characters. Generate one with
  `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
- The password in `DATABASE_URL` and `TEST_DATABASE_URL` must match `POSTGRES_PASSWORD`.
- Set the database password before the first `docker compose up`. Changing `.env` later
  does not change the password of an existing database.

To try the APIs in a browser, open `http://127.0.0.1:8000/docs`, click **Authorize** and
paste the API key.

## 2. Rules for integration

1. **Take `user_id` from your logged-in session, never from what the app sends.**
   Anyone holding the API key can act for any user.
2. **Keep the API key on your server.** Never put it in frontend or mobile code.
3. **Register a purchase only after your server has confirmed the payment** with the
   payment provider. This service checks no payment.
4. **Refunds and cancellations are not tracked.** A refunded purchase still verifies, so
   check its state in your own system.
5. **An `unverified` Autopay ID is not proof of a mandate.** No API here marks one
   `verified`.

## 3. Request format

Every API is a `POST` with a JSON body and these headers:

```
Content-Type: application/json
X-API-Key: <SERVICE_API_KEY>
```

- IDs are 1 to 128 printable ASCII characters, without spaces. Case matters.
- `user_id` may be a number or a string. Responses always return a string.
- Unknown fields are rejected.

## 4. APIs

### 4.1 Register a purchase

Call after every successful purchase and renewal.

`POST /api/v1/purchases`

```json
{"user_id": "1001", "purchase_id": "PUR_12345", "order_id": "ORD_98765"}
```

| Status | Meaning |
|---|---|
| 201 | Saved |
| 200 | This exact record was already saved, so retrying is safe |
| 409 `DUPLICATE_PURCHASE_ID` | Purchase ID is already used in a different record |
| 409 `DUPLICATE_ORDER_ID` | Order ID is already used |

```json
{"success": true, "message": "Purchase saved.", "user_id": "1001",
 "purchase_id": "PUR_12345", "order_id": "ORD_98765"}
```

### 4.2 Verify a Purchase ID

Call at renewal time. It changes nothing. Any of the user's own purchases verifies,
including old ones.

`POST /api/v1/renewals/verify-purchase`

```json
{"user_id": "1001", "purchase_id": "PUR_12345"}
```

| Status | Meaning |
|---|---|
| 200 | Verified; the response includes the `order_id` |
| 404 `PURCHASE_RECORD_NOT_FOUND` | This user has no purchases |
| 409 `PURCHASE_ID_MISMATCH` | This user has purchases, but not this one |

```json
{"success": true, "verified": true, "purchase_id": "PUR_12345",
 "order_id": "ORD_98765", "message": "Purchase ID verified successfully."}
```

### 4.3 Save or update an Autopay ID

`POST /api/v1/autopay/associate`

```json
{"user_id": "1001", "purchase_id": "PUR_12345", "order_id": "ORD_98765",
 "autopay_id": "AUTO_12345"}
```

| Status | Meaning |
|---|---|
| 200 | Saved, updated or unchanged; see `message` |
| 404 `PURCHASE_RECORD_NOT_FOUND` | This user has no purchases |
| 409 `PURCHASE_ID_MISMATCH` | Not one of this user's purchases |
| 409 `ORDER_ID_MISMATCH` | Order ID does not belong to this purchase |
| 409 `AUTOPAY_ID_IN_USE` | Another user has this Autopay ID |

```json
{"success": true, "message": "Autopay ID saved.", "user_id": "1001",
 "purchase_id": "PUR_12345", "order_id": "ORD_98765",
 "autopay_id": "AUTO_12345", "status": "unverified"}
```

A purchase has one current Autopay ID, and the latest request wins. Do not retry an older
ID after sending a newer one. One Autopay ID can cover several purchases of the same user.

## 5. Errors

Error responses look like this. Branch on the `error` field, not only the status code.

```json
{"success": false, "error": "UNAUTHORIZED", "message": "A valid API key is required."}
```

API 4.2 also returns `"verified": false` with its 404 and 409 errors.

These can happen on any API:

| Status | `error` | Fix |
|---|---|---|
| 400 | `INVALID_PURCHASE_ID` | Send a valid `purchase_id` |
| 400 | `INVALID_REQUEST` | Check the field names and values in the body |
| 401 | `UNAUTHORIZED` | Check the `X-API-Key` header |
| 500 | none (plain text body) | Check the server log; often a database connection problem |

## 6. Sample code (Node.js 18 or later, server side)

```js
const BASE_URL = process.env.PURCHASE_API_URL; // e.g. http://127.0.0.1:8000
const API_KEY = process.env.SERVICE_API_KEY;

async function callPurchaseApi(path, body) {
  const res = await fetch(`${BASE_URL}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-API-Key": API_KEY },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(10_000),
  });
  if (res.status >= 500) throw new Error(`Purchase API failed: ${res.status}`);
  return { status: res.status, data: await res.json() };
}

// At renewal time. user_id comes from your session.
const { data } = await callPurchaseApi("/api/v1/renewals/verify-purchase", {
  user_id: session.userId,
  purchase_id: req.body.purchase_id,
});
if (data.verified) {
  // continue the renewal with data.order_id
}
```

## 7. Before going live

1. **Load existing records.** The database starts empty, so existing customers get 404
   until then. Send each record to API 4.1. 201 or 200 means stored; 409 means the data
   conflicts and needs checking. The load is safe to run again.
2. Use a new API key and a strong database password, different from development.
3. Keep the service on a private network or behind HTTPS. `/docs` is readable without a key.
4. `docker-compose.yml` is for local development only. Use a properly managed PostgreSQL
   (13 or later) database of its own for production.
5. There is no rate limiting, and only one API key works at a time.
