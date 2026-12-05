"""Registration-free OAuth authorization for PyChess account identity."""

from __future__ import annotations

import hashlib
import re
import secrets
import time
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING
from urllib.parse import parse_qsl, urlencode, urlsplit

import aiohttp_jinja2
import aiohttp_session
from aioauth.config import Settings
from aioauth.errors import InvalidGrantError, OAuth2Error
from aioauth.grant_type import GrantTypeBase
from aioauth.models import AuthorizationCode, Client
from aioauth.requests import Post, Query, Request
from aioauth.response_type import ResponseTypeAuthorizationCode
from aioauth.responses import AuthorizationCodeResponse, TokenResponse
from aioauth.server import AuthorizationServer
from aioauth.storage import BaseStorage
from aioauth.utils import create_s256_code_challenge
from aiohttp import web
from aiohttp_swagger3 import swagger_doc
from csrf import CSRF_FORM_FIELD, CSRF_SESSION_KEY, csrf_exempt, ensure_csrf_token
from json_utils import json_response
from pychess_global_app_state_utils import get_app_state
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError
from session_security import AUTH_VERSION_SESSION_KEY, auth_version_from_user_document
from settings import URI
from views import get_user_context
from yarl import URL

from .consent import (
    CONSENT_LIFETIME,
    CONSENT_SESSION_KEY,
    PendingConsent,
    consent_login_providers,
    pending_consent,
)

if TYPE_CHECKING:
    from aioauth.types import CodeChallengeMethod
    from db_wrapper import AsyncDBWrapper
    from typing_defs import UserDocument

CODE_LIFETIME = 120
TOKEN_LIFETIME = 300
CLIENT_ID = re.compile(r"[A-Za-z0-9._~-]{1,128}")
CHALLENGE = re.compile(r"[A-Za-z0-9_-]{43}")
CODE = re.compile(r"[A-Za-z0-9]{42}")
VERIFIER = re.compile(r"[A-Za-z0-9._~-]{43,128}")
CALLBACK_AUTHORITY = re.compile(r"(?:[a-zA-Z0-9.-]+|\[[a-fA-F0-9:]+\])(?::[0-9]+)?")
CALLBACK_URI = re.compile(r"[A-Za-z0-9._~:/?\[\]@!$&'()*+,;=%-]{1,1024}")
PRIVATE_HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
CONSENT_HEADERS = {
    **PRIVATE_HEADERS,
    "Referrer-Policy": "same-origin",
    "Content-Security-Policy": "frame-ancestors 'none'",
}
OAUTH_SETTINGS = Settings(
    INSECURE_TRANSPORT=urlsplit(URI).hostname in {"localhost", "127.0.0.1", "::1"}
)


class OAuthRequest(Request):
    def __repr__(self) -> str:
        # aioauth can log rejected requests at DEBUG. Keep codes and verifiers
        # out of that representation.
        return f"OAuthRequest(method={self.method!r})"


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def _valid_callback(value: str) -> bool:
    if not value.startswith("https://") or not CALLBACK_URI.fullmatch(value):
        return False
    try:
        uri = urlsplit(value)
        port = uri.port
    except ValueError:
        return False
    return bool(
        CALLBACK_AUTHORITY.fullmatch(uri.netloc)
        and uri.hostname
        and port != 0
        and not {"code", "state", "error", "error_description"}.intersection(
            name for name, _ in parse_qsl(uri.query, keep_blank_values=True)
        )
    )


def _callback(pending: PendingConsent, **params: str) -> web.HTTPSeeOther:
    if pending["state"]:
        params["state"] = pending["state"]
    redirect_uri = pending["redirect_uri"]
    separator = "&" if urlsplit(redirect_uri).query else "" if "?" in redirect_uri else "?"
    target = URL(f"{redirect_uri}{separator}{urlencode(params)}", encoded=True)
    return web.HTTPSeeOther(location=target, headers=PRIVATE_HEADERS)


async def _grant_user(db: AsyncDBWrapper, grant: dict) -> UserDocument | None:
    user: UserDocument | None = await db.user.find_one(
        {
            "_id": grant["username"],
            "oauthSubject": grant["subject"],
            "enabled": {"$ne": False},
            "gdprErasedAt": {"$exists": False},
        },
        projection={"security.sessionVersion": 1},
    )
    if user is not None and auth_version_from_user_document(user) == grant["authVersion"]:
        return user
    return None


class IdentityStorage(BaseStorage):
    def __init__(self, db: AsyncDBWrapper) -> None:
        self.db = db

    async def get_client(
        self, *, request: Request, client_id: str, client_secret: str | None = None
    ) -> Client | None:
        redirect_uri = (
            request.post.redirect_uri if request.method == "POST" else request.query.redirect_uri
        )
        if client_secret or not CLIENT_ID.fullmatch(client_id) or not redirect_uri:
            return None
        # Public clients supply their callback at consent time. At redemption
        # the grant checks it against the callback saved with the code.
        return Client(client_id, "", ["authorization_code"], ["code"], [redirect_uri])

    async def create_authorization_code(
        self,
        *,
        request: Request,
        client_id: str,
        scope: str,
        response_type: str,
        redirect_uri: str,
        code: str,
        code_challenge_method: CodeChallengeMethod | None = None,
        code_challenge: str | None = None,
        nonce: str | None = None,
    ) -> AuthorizationCode:
        now = datetime.now(UTC)
        expires_at = now + timedelta(seconds=CODE_LIFETIME)
        await self.db.oauth_provider_grant.insert_one(
            {
                **request.extra,
                "codeHash": _digest(code),
                "clientId": client_id,
                "redirectUri": redirect_uri,
                "challenge": code_challenge,
                "codeExpiresAt": expires_at,
            }
        )
        return AuthorizationCode(
            code, client_id, redirect_uri, response_type, scope, int(now.timestamp()), CODE_LIFETIME
        )


class IdentityGrant(GrantTypeBase):
    async def create_token_response(self, request: Request, client: Client) -> TokenResponse:
        if TYPE_CHECKING:
            assert isinstance(self.storage, IdentityStorage)
        post = request.post
        if (
            not post.code
            or not CODE.fullmatch(post.code)
            or not post.code_verifier
            or not VERIFIER.fullmatch(post.code_verifier)
        ):
            raise InvalidGrantError(request)
        db = self.storage.db
        now = datetime.now(UTC)
        token = secrets.token_urlsafe(32)
        # Match the entire authorized exchange and claim it in the same write.
        # Keeping the grant's _id until the consent expires also prevents a
        # second code from being issued by replaying the browser's consent.
        grant = await db.oauth_provider_grant.find_one_and_update(
            {
                "codeHash": _digest(post.code),
                "clientId": client.client_id,
                "redirectUri": post.redirect_uri,
                "challenge": create_s256_code_challenge(post.code_verifier),
                "codeExpiresAt": {"$gt": now},
            },
            {
                "$unset": {"codeHash": "", "challenge": "", "redirectUri": "", "codeExpiresAt": ""},
                "$set": {
                    "tokenHash": _digest(token),
                    "tokenExpiresAt": now + timedelta(seconds=TOKEN_LIFETIME),
                },
            },
        )
        if grant is None or await _grant_user(db, grant) is None:
            raise InvalidGrantError(request)
        return TokenResponse(expires_in=TOKEN_LIFETIME, access_token=token, scope="")


def _server(request: web.Request) -> AuthorizationServer:
    db = get_app_state(request.app).db
    if db is None:
        raise web.HTTPServiceUnavailable(headers=PRIVATE_HEADERS)
    return AuthorizationServer(
        IdentityStorage(db),
        response_types={"code": ResponseTypeAuthorizationCode},
        grant_types={"authorization_code": IdentityGrant},
    )


@swagger_doc("docs/api/oauth_authorize.yaml")
async def authorize(request: web.Request) -> web.StreamResponse:
    query = request.query
    client_id = query.get("client_id", "")
    redirect_uri = query.get("redirect_uri", "")
    state = query.get("state", "")
    challenge = query.get("code_challenge", "")
    if (
        len(query) != len(set(query))
        or not CLIENT_ID.fullmatch(client_id)
        or not _valid_callback(redirect_uri)
        or query.get("response_type") != "code"
        or query.get("code_challenge_method") != "S256"
        or not CHALLENGE.fullmatch(challenge)
        or query.get("scope", "") != ""
        or query.get("response_mode", "query") != "query"
        or len(state) > 256
        or (state and (not state.isascii() or not state.isprintable()))
    ):
        raise web.HTTPBadRequest(
            text="Invalid OAuth authorization request.", headers=PRIVATE_HEADERS
        )

    session = await aiohttp_session.get_session(request)
    request_id = secrets.token_urlsafe(24)
    pending: PendingConsent = {
        "request_id": request_id,
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "state": state,
        "code_challenge": challenge,
        "expires_at": int(time.time()) + CONSENT_LIFETIME,
    }
    session[CONSENT_SESSION_KEY] = pending
    return web.HTTPSeeOther(f"/oauth/consent?request={request_id}", headers=PRIVATE_HEADERS)


async def consent(request: web.Request) -> web.StreamResponse:
    session = await aiohttp_session.get_session(request)
    pending = pending_consent(session, request.query.get("request"))
    user, context = await get_user_context(request)
    context.update(view_css="faq.css", title="Sign in with PyChess")
    if pending:
        context["csrf_token"] = ensure_csrf_token(session)
    response = await aiohttp_jinja2.render_template_async(
        "oauth_consent.html",
        request,
        {
            **context,
            "consent": pending,
            "destination": urlsplit(pending["redirect_uri"]).netloc if pending else "",
            "providers": consent_login_providers(pending) if pending and user.anon else [],
        },
        status=200 if pending else 400,
    )
    response.headers.update(CONSENT_HEADERS)
    return response


async def decide_consent(request: web.Request) -> web.StreamResponse:
    session = await aiohttp_session.get_session(request)
    form = await request.post()
    if len(form) != len(set(form)):
        raise web.HTTPBadRequest(headers=PRIVATE_HEADERS)
    request_id = form.get("request")
    pending = pending_consent(session, request_id if isinstance(request_id, str) else None)
    if pending is None:
        raise web.HTTPBadRequest(text="This sign-in request has expired.", headers=PRIVATE_HEADERS)
    session_csrf = session.get(CSRF_SESSION_KEY)
    submitted_csrf = form.get(CSRF_FORM_FIELD)
    if (
        not isinstance(session_csrf, str)
        or not isinstance(submitted_csrf, str)
        or not submitted_csrf.isascii()
        or not secrets.compare_digest(session_csrf, submitted_csrf)
    ):
        raise web.HTTPForbidden(headers=PRIVATE_HEADERS)

    db = get_app_state(request.app).db
    if db is None:
        raise web.HTTPServiceUnavailable(headers=PRIVATE_HEADERS)
    record = {
        "_id": _digest(pending["request_id"]),
        "expiresAt": datetime.fromtimestamp(pending["expires_at"], UTC)
        + timedelta(seconds=CODE_LIFETIME + TOKEN_LIFETIME),
    }
    decision = form.get("decision")
    try:
        if decision == "deny":
            await db.oauth_provider_grant.insert_one(record)
            response = _callback(pending, error="access_denied")
        elif decision == "approve":
            response = await _approve(request, session, form.get("username"), pending, record)
        else:
            raise web.HTTPBadRequest(headers=PRIVATE_HEADERS)
    except DuplicateKeyError:
        raise web.HTTPBadRequest(
            text="This sign-in request has already been answered.", headers=PRIVATE_HEADERS
        ) from None

    session.pop(CONSENT_SESSION_KEY, None)
    return response


async def _approve(
    request: web.Request,
    session: aiohttp_session.Session,
    username: object,
    pending: PendingConsent,
    record: dict,
) -> web.HTTPSeeOther:
    if not isinstance(username, str) or not username or username != session.get("user_name"):
        raise web.HTTPForbidden(headers=PRIVATE_HEADERS)
    db = get_app_state(request.app).db
    user_filter = {"_id": username, "enabled": {"$ne": False}, "gdprErasedAt": {"$exists": False}}
    user = await db.user.find_one_and_update(
        {**user_filter, "oauthSubject": {"$exists": False}},
        {"$set": {"oauthSubject": secrets.token_urlsafe(24)}},
        projection={"oauthSubject": 1, "security.sessionVersion": 1},
        return_document=ReturnDocument.AFTER,
    )
    if user is None:
        user = await db.user.find_one(
            user_filter, projection={"oauthSubject": 1, "security.sessionVersion": 1}
        )
    if not user or auth_version_from_user_document(user) != session.get(
        AUTH_VERSION_SESSION_KEY, 0
    ):
        raise web.HTTPForbidden(headers=PRIVATE_HEADERS)

    oauth_request = OAuthRequest(
        method="GET",
        url=f"{URI}/oauth",
        settings=OAUTH_SETTINGS,
        query=Query(
            client_id=pending["client_id"],
            redirect_uri=pending["redirect_uri"],
            response_type="code",
            code_challenge_method="S256",
            code_challenge=pending["code_challenge"],
        ),
        extra={
            **record,
            "username": username,
            "subject": user["oauthSubject"],
            "authVersion": auth_version_from_user_document(user),
        },
    )
    try:
        authorization = await _server(request).validate_authorization_request(oauth_request)
        handler, client = authorization.grants[0]
        code = await handler.create_authorization_response(oauth_request, client)
    except OAuth2Error:
        raise web.HTTPBadRequest(
            text="Invalid OAuth authorization request.", headers=PRIVATE_HEADERS
        ) from None
    assert isinstance(code, AuthorizationCodeResponse)
    return _callback(pending, code=code.code)


@csrf_exempt
@swagger_doc("docs/api/oauth_token.yaml")
async def token(request: web.Request) -> web.StreamResponse:
    if request.content_type != "application/x-www-form-urlencoded":
        return json_response({"error": "invalid_request"}, status=400, headers=PRIVATE_HEADERS)
    try:
        form = await request.post()
    except (ValueError, UnicodeDecodeError):
        return json_response({"error": "invalid_request"}, status=400, headers=PRIVATE_HEADERS)
    if len(form) != len(set(form)) or any(not isinstance(value, str) for value in form.values()):
        return json_response({"error": "invalid_request"}, status=400, headers=PRIVATE_HEADERS)
    if form.get("grant_type") != "authorization_code":
        return json_response(
            {"error": "unsupported_grant_type"}, status=400, headers=PRIVATE_HEADERS
        )
    if request.headers.get("Authorization", "").partition(" ")[0].lower() == "basic":
        return json_response(
            {
                "error": "invalid_client",
                "error_description": "Send client_id in the form body with no client authentication.",
            },
            status=401,
            headers={**PRIVATE_HEADERS, "WWW-Authenticate": 'Basic realm="PyChess"'},
        )
    if "Authorization" in request.headers or "client_secret" in form:
        return json_response({"error": "invalid_client"}, status=400, headers=PRIVATE_HEADERS)
    params = {name: value for name, value in form.items() if isinstance(value, str)}
    redirect_uri = params.get("redirect_uri", "")
    if not _valid_callback(redirect_uri):
        return json_response({"error": "invalid_grant"}, status=400, headers=PRIVATE_HEADERS)

    reply = await _server(request).create_token_response(
        OAuthRequest(
            method="POST",
            url=f"{URI}/api/token",
            settings=OAUTH_SETTINGS,
            post=Post(
                grant_type="authorization_code",
                client_id=params.get("client_id"),
                code=params.get("code"),
                redirect_uri=redirect_uri,
                code_verifier=params.get("code_verifier"),
            ),
        )
    )
    headers = {
        name: value for name, value in reply.headers.items() if name.lower() != "content-type"
    }
    headers.update(PRIVATE_HEADERS)
    headers["Pragma"] = "no-cache"
    payload = {
        key: value for key, value in reply.content.items() if value is not None and value != ""
    }
    if "description" in payload:
        payload["error_description"] = payload.pop("description")
    return json_response(
        payload,
        status=reply.status_code,
        headers=headers,
    )


@swagger_doc("docs/api/oauth_account.yaml")
async def identity(request: web.Request) -> web.StreamResponse:
    scheme, _, credential = request.headers.get("Authorization", "").partition(" ")
    token = credential.lstrip(" ")
    unauthorized = web.HTTPUnauthorized(
        headers={**PRIVATE_HEADERS, "WWW-Authenticate": 'Bearer realm="PyChess"'}
    )
    if scheme.lower() != "bearer" or not CHALLENGE.fullmatch(token):
        raise unauthorized
    db = get_app_state(request.app).db
    if db is None:
        raise web.HTTPServiceUnavailable(headers=PRIVATE_HEADERS)
    grant = await db.oauth_provider_grant.find_one(
        {"tokenHash": _digest(token), "tokenExpiresAt": {"$gt": datetime.now(UTC)}}
    )
    if grant is None or (user := await _grant_user(db, grant)) is None:
        raise unauthorized
    return json_response({"id": grant["subject"], "username": user["_id"]}, headers=PRIVATE_HEADERS)
