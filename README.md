# Klakstun Mail

A starter framework for the Klakstun Mail web application.

## Structure

- `frontend/`: static HTML interface and client configuration.
- `backend/`: FastAPI application and the centralized storage service.
- `tools/build.py`: creates a deployable asset bundle while honoring `.assetignore`.
- `.env.example`: configuration template. Copy it to `.env` for local development.

## Important

This repository is a foundation, not a production-ready mail platform. The current API includes a health endpoint and a storage-service interface; authentication, mail delivery, account management, and production R2 integration still need to be implemented and tested.

The intended architecture keeps security-sensitive validation in the Python backend. Files and objects should be accessed through the storage service, with Cloudflare R2 as the object-storage provider. Never expose R2 credentials in frontend code.

## Local setup

1. Copy `.env.example` to `.env` and fill in local values.
2. Install backend dependencies: `python -m pip install -r backend/requirements.txt`.
3. Start the API: `uvicorn app.main:app --app-dir backend --reload`.
4. Open `frontend/index.html` in a browser for the static prototype.

## Build

Run:

```bash
python tools/build.py
```

The output is written to `dist/`. Files matching `.assetignore` are excluded from the bundle.
