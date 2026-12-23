# Purchase Verification API

A small internal service that your existing backend calls to store Purchase ID / Order ID
pairs, verify a Purchase ID at renewal time, and keep track of Autopay IDs.

```
Customer app -> your backend (logs the customer in) -> this service (API key) -> PostgreSQL
```

It has no users or logins of its own, and it does not talk to any payment gateway.

## Read before integrating

1. **Take `user_id` from your own logged-in session, never from what the app sends.**
   Anyone holding the API key can act for any user.
2. **Keep the API key on your server.** Never put it in frontend or mobile code.
3. **Register a purchase only after your server has confirmed the payment** with the
   provider. This service stores what it is given and checks no payment.
4. **Load your existing records first.** The database starts empty, so existing customers
   get 404 until then. Send each `user_id`, `purchase_id`, `order_id` to API 1.
   201 or 200 means it is stored; 409 means your data conflicts and needs a look.
   It is safe to run the load again.
5. **Register every new purchase and renewal**, or it cannot be verified later.
6. **Refunds and cancellations are not tracked here.** A refunded purchase still
   verifies, so check its state in your own system.
7. **An `unverified` Autopay ID is not proof of a mandate.** No API here can mark one
   `verified`.

## Calling the APIs

All three are `POST` with a JSON body and the header `X-API-Key: <SERVICE_API_KEY>`.

IDs are 1 to 128 printable ASCII characters without spaces, and are matched exactly
(case matters). `user_id` may be sent as a number or a string; responses return a string.
Unknown fields are rejected.

The examples use `curl` in a bash shell.

### 1. Register a purchase

```bash
curl -X POST http://127.0.0.1:8000/api/v1/purchases \
  -H "X-API-Key: $SERVICE_API_KEY" -H "Content-Type: application/json" \
  -d '{"user_id": "1001", "purchase_id": "PUR_12345", "order_id": "ORD_98765"}'
```

`201`:

```json
{"success":true,"message":"Purchase saved.","user_id":"1001","purchase_id":"PUR_12345","order_id":"ORD_98765"}
```

Sending the identical record again returns `200` and writes nothing. A Purchase ID or
Order ID already used in another record returns `409`:

```json
{"success":false,"error":"DUPLICATE_PURCHASE_ID","message":"This Purchase ID is already registered."}
```

### 2. Verify a Purchase ID (read-only)

```bash
curl -X POST http://127.0.0.1:8000/api/v1/renewals/verify-purchase \
  -H "X-API-Key: $SERVICE_API_KEY" -H "Content-Type: application/json" \
  -d '{"user_id": "1001", "purchase_id": "PUR_12345"}'
```

`200`:

```json
{"success":true,"verified":true,"purchase_id":"PUR_12345","order_id":"ORD_98765","message":"Purchase ID verified successfully."}
```

Any of the user's own purchases verifies, old ones included.

`409`, the user has purchases but not this one:

```json
{"success":false,"verified":false,"error":"PURCHASE_ID_MISMATCH","message":"Purchase ID does not match."}
```

`404`, the user has no purchases:

```json
{"success":false,"verified":false,"error":"PURCHASE_RECORD_NOT_FOUND","message":"No existing purchase record found."}
```

### 3. Save or update an Autopay ID

```bash
curl -X POST http://127.0.0.1:8000/api/v1/autopay/associate \
  -H "X-API-Key: $SERVICE_API_KEY" -H "Content-Type: application/json" \
  -d '{"user_id": "1001", "purchase_id": "PUR_12345", "order_id": "ORD_98765", "autopay_id": "AUTO_12345"}'
```

`200`:

```json
{"success":true,"message":"Autopay ID saved.","user_id":"1001","purchase_id":"PUR_12345","order_id":"ORD_98765","autopay_id":"AUTO_12345","status":"unverified"}
```

- A purchase has one current Autopay ID. Sending a new one replaces it, and the old one
  is kept in `autopay_audit`.
- Repeating the current one changes nothing.
- The latest request wins, so do not retry an older ID after sending a newer one.
- One Autopay ID can cover several purchases of the same user, never two users.

### Errors

Branch on the `error` field, not only on the status code.

| Status | `error` | Meaning | APIs |
|---|---|---|---|
| 400 | `INVALID_PURCHASE_ID` | `purchase_id` is missing or malformed | all |
| 400 | `INVALID_REQUEST` | Anything else wrong with the body | all |
| 401 | `UNAUTHORIZED` | API key missing or wrong | all |
| 404 | `PURCHASE_RECORD_NOT_FOUND` | The user has no purchases | 2, 3 |
| 409 | `PURCHASE_ID_MISMATCH` | Not one of this user's purchases | 2, 3 |
| 409 | `ORDER_ID_MISMATCH` | Order ID belongs to a different record | 3 |
| 409 | `AUTOPAY_ID_IN_USE` | Another user has this Autopay ID | 3 |
| 409 | `DUPLICATE_PURCHASE_ID` | Purchase ID already registered differently | 1 |
| 409 | `DUPLICATE_ORDER_ID` | Order ID already registered | 1 |

A `500` (for example, the database is unreachable) has a plain-text body.

## Run it locally

Needs Python 3.12 and Docker.

PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item .env.example .env        # then replace every CHANGE_ME
docker compose up -d --wait
.\.venv\Scripts\alembic upgrade head
.\.venv\Scripts\python -m uvicorn app.main:app
```

Linux or macOS:

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env               # then replace every CHANGE_ME
docker compose up -d --wait
.venv/bin/alembic upgrade head
.venv/bin/python -m uvicorn app.main:app
```

Swagger UI is at <http://127.0.0.1:8000/docs>. Click **Authorize** and paste the API key
to try the APIs there.

### Settings (`.env`)

| Variable | Used for |
|---|---|
| `DATABASE_URL` | The API's database |
| `SERVICE_API_KEY` | The key your backend sends; at least 32 characters |
| `TEST_DATABASE_URL` | Tests only. Its tables are wiped; the name must end in `_test` |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_PORT` | The local Docker database |

The password in both URLs must match `POSTGRES_PASSWORD`. Never commit `.env`.

### Tests

```powershell
.\.venv\Scripts\python -m pytest
```

## Database

| Table | Contents |
|---|---|
| `purchases` | `user_id`, `purchase_id` (unique), `order_id` (unique). Rows are only added |
| `autopay` | The current Autopay ID and status of a purchase |
| `autopay_audit` | Old and new Autopay ID for every change |

The schema is in `migrations/versions/0001_initial.py`.

Give this service a database of its own, so that table names such as `purchases` cannot
collide with yours. It needs the `btree_gist` extension, which the migration installs;
on PostgreSQL 13 or later the database owner is allowed to do that.

## Before production

Not covered by this repository:

- `docker-compose.yml` is for local development only.
- Keep the service on a private network, or behind HTTPS. `/docs` can be read without a key.
- There is no rate limiting, and only one API key at a time.

## Code layout

| File | Contents |
|---|---|
| `app/main.py` | The three endpoints and error responses |
| `app/service.py` | The logic of each endpoint |
| `app/schemas.py` | Request and response formats |
| `app/models.py` | Tables |
| `app/auth.py` | API key check |
| `app/config.py`, `app/db.py` | Settings and database connection |
