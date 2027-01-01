"""Outgoing mail.

Sending goes through an HTTP API (Resend by default, anything speaking the
same ``/emails`` shape works too). Delivery *into* the inbox is Cloudflare
Email Routing's job — it forwards ``@klakstun.xyz`` to a real mailbox, so
this module only ever deals with the outbound side.

Everything is read from the environment:

    MAIL_PROVIDER=resend
    RESEND_API_KEY=re_...
    MAIL_FROM="Klakstun Mail <no-reply@klakstun.xyz>"
    MAIL_API_BASE=https://api.resend.com   (optional override)
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass

DEFAULT_API_BASE = "https://api.resend.com"
TIMEOUT_SECONDS = 15


class MailError(Exception):
    """Raised when the provider rejects a send."""


@dataclass(frozen=True)
class SentMail:
    id: str
    to: str
    subject: str


def provider() -> str:
    return os.getenv("MAIL_PROVIDER", "resend").strip().lower() or "resend"


def sender() -> str:
    return os.getenv("MAIL_FROM", "").strip()


def api_key() -> str:
    return os.getenv("RESEND_API_KEY", "").strip()


def api_base() -> str:
    return (os.getenv("MAIL_API_BASE", "").strip() or DEFAULT_API_BASE).rstrip("/")


def is_configured() -> bool:
    return bool(api_key() and sender())


def send(to: str, subject: str, text: str) -> SentMail:
    """Send a plain-text mail. Raises :class:`MailError` on failure."""
    if not is_configured():
        raise MailError("发信未配置：缺少 RESEND_API_KEY 或 MAIL_FROM。")

    payload = {
        "from": sender(),
        "to": [to],
        "subject": subject,
        "text": text,
    }

    request = urllib.request.Request(
        f"{api_base()}/emails",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key()}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            body = json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = json.loads(exc.read().decode("utf-8")).get("message", "")
        except Exception:
            pass
        raise MailError(f"发信失败（HTTP {exc.code}）{detail}") from exc
    except urllib.error.URLError as exc:
        raise MailError("发信服务连接失败。") from exc
    except Exception as exc:  # malformed response, timeout, …
        raise MailError("发信服务返回异常。") from exc

    return SentMail(id=str(body.get("id", "")), to=to, subject=subject)
