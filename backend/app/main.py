import hmac
import os
import time

from fastapi import FastAPI, Header, HTTPException, Request, UploadFile, File
from fastapi.responses import Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from . import mails
from . import users
from .security import hash_password, new_token, verify_password
from .storage import StorageError, build_storage, new_object_key
from . import mailer


def _get_cors_origins() -> list[str]:
    """Read exact allowed frontend origins from the environment."""
    raw_origins = os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5500,http://127.0.0.1:5500",
    )
    return [
        origin.strip().rstrip("/")
        for origin in raw_origins.split(",")
        if origin.strip()
    ]


EMAIL_DOMAIN = os.getenv("EMAIL_DOMAIN", "klakstun.xyz").strip() or "klakstun.xyz"

app = FastAPI(title="Klakstun Mail API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=_get_cors_origins(),
    allow_credentials=False,
    allow_methods=["GET", "OPTIONS", "POST", "PUT", "DELETE"],
    allow_headers=["Accept", "Content-Type", "Authorization"],
)

users.init_db()
mails.init_db()

_storage = None


def get_storage():
    global _storage
    if _storage is None:
        _storage = build_storage()
    return _storage


def _storage_or_503():
    try:
        return get_storage()
    except StorageError as exc:
        raise HTTPException(status_code=503, detail=f"存储未就绪：{exc}")


class HealthResponse(BaseModel):
    status: str
    service: str


class RegisterRequest(BaseModel):
    username: str
    password: str


class LoginRequest(BaseModel):
    email: str
    password: str


class AuthResponse(BaseModel):
    token: str
    user: dict


@app.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(status="ok", service="Klakstun Mail API")


_RATE_WINDOW = 60  # seconds
_RATE_LIMITS = {
    "register": (5, _RATE_WINDOW),
    "login": (10, _RATE_WINDOW),
}
_RATE_BUCKETS: dict[str, list[float]] = {}


def _client_key(request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _check_rate_limit(endpoint: str, request) -> None:
    limit, window = _RATE_LIMITS[endpoint]
    key = f"{endpoint}:{_client_key(request)}"
    now = time.monotonic()
    bucket = [t for t in _RATE_BUCKETS.get(key, []) if now - t < window]
    if len(bucket) >= limit:
        raise HTTPException(
            status_code=429,
            detail=f"操作太频繁，请 {window} 秒后再试。",
        )
    bucket.append(now)
    _RATE_BUCKETS[key] = bucket


@app.post("/register", response_model=AuthResponse, status_code=201)
async def register(payload: RegisterRequest, request: Request) -> AuthResponse:
    _check_rate_limit("register", request)

    username = payload.username.strip().lower()

    if not _valid_username(username):
        raise HTTPException(
            status_code=422,
            detail="用户名格式不正确：需为 3–32 位，小写字母、数字及 . _ -。",
        )
    if len(payload.password) < 12:
        raise HTTPException(status_code=422, detail="密码至少需要 12 个字符。")

    email = f"{username}@{EMAIL_DOMAIN}"
    if users.get_user_by_username(username) or users.get_user_by_email(email):
        raise HTTPException(status_code=409, detail="该用户名已被占用。")

    try:
        user = users.create_user(username, email, hash_password(payload.password))
    except ValueError:
        raise HTTPException(status_code=409, detail="该用户名已被占用。")

    token = new_token()
    users.create_session(user.id, token)
    return AuthResponse(token=token, user=_public(user))


@app.post("/login", response_model=AuthResponse)
async def login(payload: LoginRequest, request: Request) -> AuthResponse:
    _check_rate_limit("login", request)
    email = payload.email.strip().lower()
    row = users.get_user_by_email(email)
    if row is None or not verify_password(payload.password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="邮箱或密码不正确。")

    token = new_token()
    users.create_session(row["id"], token)
    return AuthResponse(token=token, user=_public(row))


@app.get("/me")
async def me(authorization: str = Header(default="")) -> dict:
    token = _bearer_token(authorization)
    if not token:
        raise HTTPException(status_code=401, detail="未登录。")

    row = users.get_user_by_token(token)
    if row is None:
        raise HTTPException(status_code=401, detail="登录已失效，请重新登录。")

    return {"user": _public(row)}


@app.post("/logout", status_code=204)
async def logout(authorization: str = Header(default="")) -> None:
    token = _bearer_token(authorization)
    if token:
        users.delete_session(token)


class AttachmentMeta(BaseModel):
    key: str
    size: int
    content_type: str


def _require_user(authorization: str):
    token = _bearer_token(authorization)
    if not token:
        raise HTTPException(status_code=401, detail="未登录。")
    row = users.get_user_by_token(token)
    if row is None:
        raise HTTPException(status_code=401, detail="登录已失效，请重新登录。")
    return row


class InboundMail(BaseModel):
    to: str
    from_: str = Field(alias="from")
    subject: str = ""
    text: str = ""
    html: str = ""
    received_at: str | None = None


class MailSummary(BaseModel):
    id: int
    folder: str
    sender: str
    recipients: str
    subject: str
    is_read: bool
    received_at: str


@app.post("/inbound", status_code=201)
async def inbound_mail(payload: InboundMail, request: Request) -> dict:
    """Receive one mail from the Cloudflare Email Worker.

    The Worker must send the shared secret in ``X-Inbound-Secret``.
    """
    secret = os.getenv("INBOUND_SECRET", "").strip()
    supplied = request.headers.get("x-inbound-secret", "")
    if not secret or not supplied or not hmac.compare_digest(secret, supplied):
        raise HTTPException(status_code=401, detail="收件校验失败。")

    email = payload.to.strip().lower()
    user_row = users.get_user_by_email(email)
    if user_row is None:
        # Unknown recipient: accept but do nothing, so the Worker stops retrying.
        return {"status": "ignored"}

    mails.add_mail(
        user_row["id"],
        folder="inbox",
        sender=payload.from_,
        recipients=payload.to,
        subject=payload.subject,
        body=payload.text,
        body_html=payload.html,
        received_at=payload.received_at,
    )
    return {"status": "ok"}


@app.get("/mails")
async def list_mails(
    folder: str = "inbox",
    limit: int = 50,
    offset: int = 0,
    authorization: str = Header(default=""),
) -> dict:
    user = _require_user(authorization)
    if folder not in mails.FOLDERS:
        raise HTTPException(status_code=422, detail="未知的文件夹。")
    items = mails.list_mails(user["id"], folder, min(max(limit, 1), 200), max(offset, 0))
    return {"folder": folder, "mails": [_summary(m) for m in items]}


class DraftRequest(BaseModel):
    to: str = ""
    subject: str = ""
    text: str = ""


@app.get("/mails/search")
async def search_mails(
    q: str = "",
    authorization: str = Header(default=""),
) -> dict:
    """Case-insensitive search across subject / sender / recipients / body."""
    user = _require_user(authorization)
    items = mails.search_mails(user["id"], q)
    return {"query": q, "mails": [_summary(m) for m in items]}


@app.post("/mails/drafts", status_code=201)
async def save_draft(payload: DraftRequest, authorization: str = Header(default="")) -> dict:
    """Create a draft. ``to`` may be empty — a draft is a draft."""
    user = _require_user(authorization)
    mail = mails.add_mail(
        user["id"],
        folder="drafts",
        recipients=payload.to.strip(),
        subject=payload.subject.strip(),
        body=payload.text,
    )
    return {"mail": mail}


@app.put("/mails/drafts/{mail_id}")
async def update_draft(mail_id: int, payload: DraftRequest, authorization: str = Header(default="")) -> dict:
    user = _require_user(authorization)
    existing = mails.get_mail(user["id"], mail_id)
    if existing is None or existing["folder"] != "drafts":
        raise HTTPException(status_code=404, detail="草稿不存在。")
    mails.update_mail(
        user["id"], mail_id,
        recipients=payload.to.strip(),
        subject=payload.subject.strip(),
        body=payload.text,
    )
    return {"mail": mails.get_mail(user["id"], mail_id)}


@app.post("/mails/drafts/{mail_id}/send")
async def send_draft(mail_id: int, authorization: str = Header(default="")) -> dict:
    """Send a draft through the provider, then file it under 'sent'."""
    user = _require_user(authorization)
    draft = mails.get_mail(user["id"], mail_id)
    if draft is None or draft["folder"] != "drafts":
        raise HTTPException(status_code=404, detail="草稿不存在。")
    if not draft["recipients"] or not draft["subject"].strip() or not draft["body"].strip():
        raise HTTPException(status_code=422, detail="收件人、主题、正文都要填。")

    try:
        sent = mailer.send(draft["recipients"], draft["subject"], draft["body"])
    except mailer.MailError as exc:
        raise HTTPException(status_code=502, detail=str(exc))

    mails.update_mail(user["id"], mail_id, folder="sent", is_read=True)
    return {"id": sent.id, "subject": sent.subject}


@app.get("/mails/{mail_id}")
async def read_mail(mail_id: int, authorization: str = Header(default="")) -> dict:
    user = _require_user(authorization)
    mail = mails.get_mail(user["id"], mail_id)
    if mail is None:
        raise HTTPException(status_code=404, detail="邮件不存在。")
    return {"mail": mail}


@app.post("/mails/{mail_id}/read")
async def mark_read(mail_id: int, authorization: str = Header(default="")) -> dict:
    user = _require_user(authorization)
    if not mails.set_read(user["id"], mail_id, True):
        raise HTTPException(status_code=404, detail="邮件不存在。")
    return {"status": "ok"}


@app.delete("/mails/{mail_id}", status_code=204)
async def delete_mail(mail_id: int, authorization: str = Header(default="")) -> None:
    user = _require_user(authorization)
    if not mails.delete_mail(user["id"], mail_id):
        raise HTTPException(status_code=404, detail="邮件不存在。")


@app.get("/mailbox")
async def mailbox_overview(authorization: str = Header(default="")) -> dict:
    user = _require_user(authorization)
    return {
        "folders": mails.folder_counts(user["id"]),
        "unread": mails.unread_count(user["id"]),
    }


def _summary(mail: dict) -> dict:
    return {
        "id": mail["id"],
        "folder": mail["folder"],
        "sender": mail["sender"],
        "recipients": mail["recipients"],
        "subject": mail["subject"],
        "is_read": mail["is_read"],
        "received_at": mail["received_at"],
    }


class SendMailRequest(BaseModel):
    to: str
    subject: str
    text: str


class SendMailResponse(BaseModel):
    id: str
    to: str
    subject: str


@app.post("/send", response_model=SendMailResponse, status_code=201)
async def send_mail(payload: SendMailRequest, authorization: str = Header(default="")) -> SendMailResponse:
    """Send a plain-text mail through the configured provider."""
    to = payload.to.strip()
    subject = payload.subject.strip()
    text = payload.text

    if "@" not in to or not to:
        raise HTTPException(status_code=422, detail="收件人邮箱格式不正确。")
    if not subject:
        raise HTTPException(status_code=422, detail="主题不能为空。")
    if not text.strip():
        raise HTTPException(status_code=422, detail="正文不能为空。")

    user = _require_user(authorization)

    try:
        sent = mailer.send(to, subject, text)
    except mailer.MailError as exc:
        raise HTTPException(status_code=502, detail=str(exc))

    mails.add_mail(
        user["id"],
        folder="sent",
        sender="me",
        recipients=to,
        subject=subject,
        body=text,
        is_read=True,
    )

    return SendMailResponse(id=sent.id, to=sent.to, subject=sent.subject)


@app.post("/attachments", response_model=AttachmentMeta, status_code=201)
async def upload_attachment(
    file: UploadFile = File(...),
    authorization: str = Header(default=""),
) -> AttachmentMeta:
    """Upload one attachment. The object key is scoped to the caller."""
    user = _require_user(authorization)
    data = await file.read()

    if not data:
        raise HTTPException(status_code=422, detail="文件是空的。")

    key = new_object_key(f"attachments/{user['id']}", file.filename or "file")
    storage = _storage_or_503()
    try:
        await storage.put(key, data, file.content_type or "application/octet-stream")
    except StorageError as exc:
        raise HTTPException(status_code=502, detail=str(exc))

    return AttachmentMeta(
        key=key,
        size=len(data),
        content_type=file.content_type or "application/octet-stream",
    )


@app.get("/attachments/{key:path}")
async def download_attachment(
    key: str,
    authorization: str = Header(default=""),
) -> Response:
    """Serve an attachment back to its owner only."""
    user = _require_user(authorization)

    # Keys are shaped attachments/<user_id>/<uuid>.<ext>; anyone else's is a 404.
    if not key.startswith(f"attachments/{user['id']}/"):
        raise HTTPException(status_code=404, detail="附件不存在。")

    storage = _storage_or_503()
    try:
        data = await storage.get(key)
    except StorageError:
        raise HTTPException(status_code=404, detail="附件不存在。")

    return Response(content=data, media_type="application/octet-stream")


@app.delete("/attachments/{key:path}", status_code=204)
async def delete_attachment(
    key: str,
    authorization: str = Header(default=""),
) -> None:
    user = _require_user(authorization)
    if not key.startswith(f"attachments/{user['id']}/"):
        raise HTTPException(status_code=404, detail="附件不存在。")
    try:
        await _storage_or_503().delete(key)
    except StorageError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


def _valid_username(username: str) -> bool:
    if not (3 <= len(username) <= 32):
        return False
    if not (username[0].isalnum() and username[-1].isalnum()):
        return False
    return all(c.isascii() and (c.isalnum() or c in "._-") for c in username)


def _public(row) -> dict:
    return {
        "id": row["id"],
        "username": row["username"],
        "email": row["email"],
        "created_at": row["created_at"],
    }


def _bearer_token(authorization: str) -> str:
    prefix = "bearer "
    if not authorization or not authorization.lower().startswith(prefix):
        return ""
    return authorization[len(prefix):].strip()
