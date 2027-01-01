# Accounts API

## Endpoints

### `POST /register`

Creates a username at the fixed domain (`EMAIL_DOMAIN`, default `klakstun.xyz`).

```json
{ "username": "klakstun", "password": "at least 12 chars" }
```

Success `201`:

```json
{ "token": "…", "user": { "id": 1, "username": "klakstun", "email": "klakstun@klakstun.xyz", "created_at": "…" } }
```

Errors: `422` invalid username / short password, `409` username taken.

### `POST /login`

```json
{ "email": "klakstun@klakstun.xyz", "password": "…" }
```

Success `200` — same shape as `/register`. Error `401` wrong email or password.

### `GET /me`

Send `Authorization: Bearer <token>`. Returns `{ "user": { … } }`; `401` if the
token is missing or no longer valid.

### `POST /logout`

Send `Authorization: Bearer <token>`. Deletes the session, returns `204`.

## Session lifetime

Sessions expire after `SESSION_TTL_SECONDS` (default 30 days) and are checked on
every `GET /me`. `users.purge_expired_sessions()` clears leftovers.

## Rate limits

In-memory sliding window per client IP:

- `POST /register`: 5 requests / 60 s → `429`
- `POST /login`: 10 requests / 60 s → `429`

Client IP comes from `X-Forwarded-For` when present, else the socket address.

## Storage

Accounts live in SQLite at `DATABASE_PATH` (default `backend/mail.db`).

Passwords are hashed with `hashlib.scrypt` (stdlib only) and stored as
`scrypt$<salt>$<digest>`. Session tokens are random URL-safe strings stored in the `sessions` table
with an expiry timestamp (`expires_at`).
