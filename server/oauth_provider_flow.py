"""Browser state for signing in to PyChess during third-party OAuth consent."""

from __future__ import annotations

import time
from typing import TypedDict
from urllib.parse import urlsplit

from aiohttp_session import Session
from oauth_config import oauth_config

CONSENT_SESSION_KEY = "oauth_consent"
SIGNUP_CONSENT_SESSION_KEY = "oauth_signup_consent"
CONSENT_LIFETIME = 600


class PendingConsent(TypedDict):
    request_id: str
    client_id: str
    redirect_uri: str
    state: str
    code_challenge: str
    expires_at: int


def pending_consent(session: Session, request_id: str | None) -> PendingConsent | None:
    pending: PendingConsent | None = session.get(CONSENT_SESSION_KEY)
    if pending and pending["request_id"] == request_id and pending["expires_at"] > time.time():
        return pending
    return None


def consent_url(session: Session, request_id: str | None) -> str | None:
    pending = pending_consent(session, request_id)
    return f"/oauth/consent?request={pending['request_id']}" if pending else None


def consent_login_providers(pending: PendingConsent) -> list[str]:
    """Avoid sending a signed-out user back to the site that requested sign-in."""
    destination = (urlsplit(pending["redirect_uri"]).hostname or "").rstrip(".")
    providers = []
    for provider, config in oauth_config.items():
        host = urlsplit(config["oauth_authorize_url"]).hostname or ""
        if destination != host and not destination.endswith(f".{host}"):
            providers.append(provider)
    return providers
