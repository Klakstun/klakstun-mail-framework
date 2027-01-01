# Configuration notes

## Environment

Copy `.env.example` to `.env`. Keep `.env` out of version control and deployment artifacts.

## Object storage

The backend is intended to use Cloudflare R2 through `app/storage.py`. Keep all R2
credentials server-side. Do not expose access keys in HTML, JavaScript, or public
configuration files.

## Security boundary

Frontend validation is for user feedback only. The backend must independently
validate input, authenticate users, authorize each object operation, and enforce
upload limits and content-type policy.
