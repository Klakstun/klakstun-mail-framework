# Mail

## Inbound

Cloudflare Email Routing catches `@klakstun.xyz` and forwards it to a real
mailbox. The MX points at `route1.mx.cloudflare.net`.

The forward target is set in the Cloudflare dashboard (Email Routing →
Routing rules). It is recorded here only for reference:

    MAIL_FORWARD_TO=assg5arc1202019@outlook.com

Email Routing does **not** provide sending. That is the next section.

## Outbound

`POST /send` (requires a `Bearer` token) sends one plain-text message through
an HTTP API. Resend is the default provider.

Environment:

```
MAIL_PROVIDER=resend
RESEND_API_KEY=re_...
MAIL_FROM=Klakstun Mail <no-reply@klakstun.xyz>
MAIL_API_BASE=https://api.resend.com
```

Request:

```json
{ "to": "someone@example.com", "subject": "hi", "text": "hello" }
```

Response `201`: `{ "id": "…", "to": "…", "subject": "…" }`

Errors: `422` for bad input, `502` when the provider rejects the send,
`401` without a valid token.

`MAIL_FROM` must be an address on a domain verified in Resend (SPF/DKIM
records already exist for `klakstun.xyz` via Cloudflare Email Routing).

## Inbound mailbox

See `docs/MAILBOX.md` — Cloudflare Email Worker posts to `POST /inbound`, the
mail is stored in SQLite, and the page has an inbox / sent / drafts / spam
list view.

## What is not here

- IMAP
- Draft saving and automatic "sent" filing
- Attachments in outgoing mail — the attachment store is separate for now.
