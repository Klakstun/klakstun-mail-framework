# Klakstun Mail API on Cloudflare Workers

The FastAPI backend (`backend/`) can't run on Workers (no Python). This folder
is the same API rewritten for Workers: D1 for accounts/mail, R2 for attachments,
fetch-based routing instead of FastAPI.

## Files

| File | What |
|---|---|
| `index.js` | the whole API — routes, auth, mailbox, drafts, attachments |
| `schema.sql` | D1 schema (users / sessions / mails) |
| `wrangler.toml` | bindings + vars (DB, BUCKET, secrets) |

## Deploy

```bash
cd worker-api
npm install -g wrangler        # once
wrangler login

# 1. create the database, then put its id into wrangler.toml
wrangler d1 create klakstun-mail
# paste "database_id" into wrangler.toml

# 2. apply the schema
wrangler d1 execute klakstun-mail --file schema.sql --remote

# 3. secrets (never in wrangler.toml)
wrangler secret put RESEND_API_KEY
wrangler secret put INBOUND_SECRET

# 4. deploy
wrangler deploy
```

The deploy prints a URL like
`https://klakstun-mail-api.<subdomain>.workers.dev`. Put that into
`frontend/config.js` (`apiBaseUrl`) — replace the placeholder.

## Bindings

| Binding | Type | Value |
|---|---|---|
| `DB` | D1 database | `klakstun-mail` |
| `BUCKET` | R2 bucket | `r1-01` |
| `EMAIL_DOMAIN` | var | `klakstun.xyz` |
| `CORS_ORIGINS` | var | your frontend origin(s), comma separated |
| `R2_PREFIX` | var | `do-no-delete` |
| `MAIL_FROM` | var | `Klakstun Mail <no-reply@klakstun.xyz>` |
| `RESEND_API_KEY` | secret | from resend.com |
| `INBOUND_SECRET` | secret | same as the Email Worker's |

## Email Worker

`worker/email-worker.js` posts to `https://<api>/inbound` with
`X-Inbound-Secret`. Set `INBOUND_URL` in that Worker's variables.

## What is the same / different

Same: every endpoint the frontend calls (`/register`, `/login`, `/me`,
`/mailbox`, `/mails…`, `/send`, `/attachments…`), same response shapes.

Different:
- Passwords now use **PBKDF2-SHA256** (Web Crypto) instead of scrypt —
  hashes are not interchangeable; old rows from the Python DB won't verify.
- No in-memory rate limiter (Workers are stateless; put one in Durable Objects
  if needed).
- Session expiry columns exist but aren't checked.
