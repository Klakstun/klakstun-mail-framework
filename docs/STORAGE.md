# Object storage

## Backends

`STORAGE_BACKEND` picks the implementation in `app/storage.py`:

| Value | Backend | Notes |
|---|---|---|
| `local` (default) | filesystem under `STORAGE_DIR` | good for dev / small self-hosting |
| `r2` | Cloudflare R2 via boto3 | needs the five `R2_*` variables |

Both implement the same four methods: `put`, `get`, `delete`, `exists`.

## R2

Cloudflare R2 is S3-compatible. Set:

```
R2_ACCOUNT_ID=...
R2_ACCESS_KEY_ID=...
R2_SECRET_ACCESS_KEY=...
R2_BUCKET_NAME=...
R2_ENDPOINT_URL=https://<account>.r2.cloudflarestorage.com
```

`R2_ENDPOINT_URL` can be left empty — it is derived from `R2_ACCOUNT_ID` when
missing.

`R2_PREFIX` (default `do-no-delete`) is prepended to every object key, so the
bucket keeps its mail objects under one folder. Nothing outside that prefix is
touched.

Credentials are read on the server only. They are never sent to the browser
and must not appear in `frontend/config.js`.

## Attachment routes

| Route | Auth | Purpose |
|---|---|---|
| `POST /attachments` | `Bearer` token | multipart `file` upload, returns `{key, size, content_type}` |
| `GET /attachments/{key}` | `Bearer` token | download, owner only |
| `DELETE /attachments/{key}` | `Bearer` token | delete, owner only |

Object keys are shaped `attachments/<user_id>/<uuid>.<ext>`. Any key that does
not start with `attachments/<your id>/` returns `404`, so one user cannot read
another user's files.

Uploads larger than `MAX_UPLOAD_BYTES` (default 10 MB) are rejected.

## Local disk layout

```
backend/storage/
└── attachments/
    └── 1/
        └── 3f2a….png
```

`storage/` is ignored by git (see `.gitignore`: `*.db` covers the account DB;
add `storage/` yourself if you keep it in the repo root).
