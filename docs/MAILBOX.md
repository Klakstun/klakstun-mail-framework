# Mailbox (inbound + folders)

## How mail gets in

```
sender → Cloudflare Email Routing → Email Worker → POST /inbound → SQLite
```

The Worker (`worker/email-worker.js`) posts JSON:

```json
{
  "from": "someone@example.com",
  "to": "klakstun@klakstun.xyz",
  "subject": "hello",
  "text": "…",
  "html": "",
  "received_at": "2027-01-01T00:00:00.000Z"
}
```

with an `X-Inbound-Secret` header equal to the backend's `INBOUND_SECRET`.
Unknown recipients are accepted and dropped (`{"status":"ignored"}`), so the
Worker does not retry forever.

## Mailbox API (all require a `Bearer` token)

| Route | Purpose |
|---|---|
| `GET /mailbox` | folder counts + unread count |
| `GET /mails?folder=inbox` | list a folder (`inbox`, `sent`, `drafts`, `spam`, `trash`) |
| `GET /mails/{id}` | full mail (body included) |
| `POST /mails/{id}/read` | mark as read |
| `DELETE /mails/{id}` | delete permanently |

## Storage

One `mails` table in the same SQLite file (`DATABASE_PATH`):

| Column | Type | Note |
|---|---|---|
| `id` | integer | primary key |
| `user_id` | integer | owner |
| `folder` | text | inbox / sent / drafts / spam / trash |
| `sender` | text | |
| `recipients` | text | |
| `subject` | text | |
| `body` | text | plain text |
| `body_html` | text | reserved |
| `is_read` | integer | 0 / 1 |
| `received_at` | text | ISO 8601 |

Indexed on `(user_id, folder, received_at DESC)`.

## Deploying the Worker

1. Cloudflare dashboard → **Email → Email Routing → Routing rules**
2. Edit the rule → **Send to a Worker** → choose/create the worker
3. Worker **Settings → Variables**:
   - `INBOUND_URL` = `https://<api-host>/inbound`
   - `INBOUND_SECRET` = same value as the backend's `.env`

## What is not implemented yet

- Drafts are a folder, but there is no save-draft endpoint yet.
- Sent mail is not automatically filed into `sent`.
- Spam classification is manual (move the mail).
- No IMAP.
