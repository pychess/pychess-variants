from __future__ import annotations

import asyncio
import logging
import os
import re
from collections.abc import Awaitable, Callable, Iterable, Mapping
from time import monotonic
from typing import TYPE_CHECKING, TypeVar, cast

import aiohttp
import aiohttp_session
import msgspec
from aiohttp import WSMessage, web
from aiohttp.client_exceptions import ClientConnectionResetError
from aiohttp.web_ws import WebSocketResponse
from const import NONE_USER, TEST_PREFIX
from preferences import (
    apply_anonymous_session_preferences,
)

if TYPE_CHECKING:
    from pychess_global_app_state import PychessGlobalAppState
    from user import User

from pychess_global_app_state_utils import get_app_state
from session_security import (
    GAMEPLAY_EXPIRY_GRACE_KEY,
    session_matches_user,
    websocket_session_lifetime,
)
from settings import PROD

log = logging.getLogger(__name__)

_SEND_CONCURRENCY = 200
_SEND_TIMEOUT_SECS = 2.0
_RECEIVE_TIMEOUT_SECS = 30.0
# Keep idle browser connections alive at the Heroku router even if JavaScript
# timers (and therefore the application-level /n heartbeat) are suspended.
_WS_HEARTBEAT_SECS = 25.0
_WS_JSON_ENCODER = msgspec.json.Encoder()
_WS_JSON_DECODER = msgspec.json.Decoder()
_TYPE_FIELD_RE = re.compile(r'"type"\s*:\s*"([^"\\]+)"')
_TYPE_PREFIX = '{"type":"'
_WS_SESSION_CHANGED_KEY = "pychess_ws_session_changed"


def _ws_json_dumps(msg: Mapping[str, object] | None) -> str:
    return _WS_JSON_ENCODER.encode(msg).decode("utf-8")


def _extract_type_field(message: str) -> str | None:
    # Fast path for canonical compact JSON produced by browsers/aiohttp.
    if message.startswith(_TYPE_PREFIX):
        end = message.find('"', len(_TYPE_PREFIX))
        if end != -1:
            return message[len(_TYPE_PREFIX) : end]

    # Fallback for payloads with whitespace or different key order.
    match = _TYPE_FIELD_RE.search(message)
    return match.group(1) if match is not None else None


def _ws_json_loads(
    message: str, typed_decoders: Mapping[str, msgspec.json.Decoder] | None = None
) -> object:
    if typed_decoders is not None:
        message_type = _extract_type_field(message)
        if message_type is not None:
            decoder = typed_decoders.get(message_type)
            if decoder is not None:
                try:
                    return decoder.decode(message)
                except (msgspec.DecodeError, msgspec.ValidationError):
                    pass
    return _WS_JSON_DECODER.decode(message)


async def get_user(session: aiohttp_session.Session, request: web.Request) -> User:
    app_state = get_app_state(request.app)
    session_user_value = session.get("user_name")
    session_user = session_user_value if isinstance(session_user_value, str) else None

    if session_user is None:
        if not WebSocketResponse().can_prepare(request).ok:
            return app_state.users[NONE_USER]
        if app_state.disable_new_anons:
            session.invalidate()
            raise web.HTTPFound("/login")

        # Anonymous page rendering is stateless. Materialize the browser's
        # persistent identity only when it actually opens a websocket.
        # Deferred, because `user` imports this module — the cycle that is also why the old copy
        # of these lines lived here rather than being shared.
        from user import mint_guest_user

        user = await mint_guest_user(app_state, request, session, arriving_at="websocket")
        request[_WS_SESSION_CHANGED_KEY] = True
        return user

    user = await app_state.users.get(session_user)
    apply_anonymous_session_preferences(session, user)
    return user


SocketLifecycleHandler = Callable[
    ["PychessGlobalAppState", WebSocketResponse, "User"], Awaitable[None]
]
DataT = TypeVar("DataT")
MessageHandler = Callable[
    ["PychessGlobalAppState", "User", WebSocketResponse, DataT], Awaitable[None]
]


async def process_ws(
    session: aiohttp_session.Session,
    request: web.Request,
    user: User,
    init_msg: SocketLifecycleHandler | None,
    custom_msg_processor: MessageHandler[DataT],
    typed_decoders: Mapping[str, msgspec.json.Decoder] | None = None,
    *,
    on_close: SocketLifecycleHandler | None = None,
) -> WebSocketResponse | None:
    """
    Process websocket messages until socket closed or errored. Returns the closed WebSocketResponse object.
    """
    app_state = get_app_state(request.app)

    if (user is not None) and (not user.enabled):
        session.invalidate()
        return None

    # The client sends an application-level "/n" ping every 2.5 seconds and
    # reconnects if its pong is missing. Browser throttling can pause those
    # JavaScript timers, so send a protocol-level PING when traffic goes quiet.
    # Keep server cleanup slower than the normal application-level heartbeat.
    ws = WebSocketResponse(receive_timeout=_RECEIVE_TIMEOUT_SECS, heartbeat=_WS_HEARTBEAT_SECS)
    ws_ready = ws.can_prepare(request)
    if not ws_ready.ok:
        log.debug("Ignoring non-websocket request on %s: %r", request.rel_url.path, ws_ready)
        return None

    if request.get(_WS_SESSION_CHANGED_KEY, False) or not user.anon:
        storage = request.get(aiohttp_session.STORAGE_KEY)
        if storage is None:
            raise RuntimeError("aiohttp_session storage is not installed")
        # aiohttp-session intentionally skips prepared websocket responses, so
        # persist a newly materialized anonymous identity in the handshake.
        # Refresh registered transport cookies too (not authenticated_at), so
        # even an older one-year cookie survives a reconnect during grace.
        await storage.save_session(request, ws, session)

    await ws.prepare(request)
    user.authenticated_sockets.add(ws)

    # Close the tiny handshake race with logout: middleware may have validated
    # the cookie before another request revoked the user's session generation.
    # Once registered here, logout will close the socket; if revocation already
    # happened, this immediate recheck closes it before init/message handling.
    if not session_matches_user(session, user, request=request):
        user.authenticated_sockets.discard(ws)
        await ws.close()
        return ws

    log.info("NEW %s WEBSOCKET by %s from %s", request.rel_url.path, user.username, request.remote)

    # Opt-in diagnostics are strictly for local synthetic test-user round sockets.
    diagnose = (
        not PROD
        and os.getenv("PYCHESS_TEST_WS_DIAGNOSTICS") == "1"
        and user.username.startswith(TEST_PREFIX)
        and request.rel_url.path.startswith("/wsr/")
    )
    opened_at = monotonic()
    last_received_at = opened_at
    last_app_heartbeat_at: float | None = None
    close_reason = "receive_loop_ended"

    try:
        async with websocket_session_lifetime(session, user, request, ws):
            if init_msg is not None:
                await init_msg(app_state, ws, user)
            msg: WSMessage
            async for msg in ws:
                last_received_at = monotonic()
                if app_state.shutdown or not session_matches_user(session, user, request=request):
                    close_reason = "shutdown_or_session_invalid"
                    break

                if msg.type == aiohttp.WSMsgType.TEXT:
                    if msg.data == "close":
                        close_reason = "client_close_message"
                        log.debug("Got 'close' msg.")
                        break
                    elif msg.data == "/n":
                        last_app_heartbeat_at = monotonic()
                        await ws_send_str(ws, "/n")
                    else:
                        decoded = _ws_json_loads(msg.data, typed_decoders)
                        try:
                            msg_type = cast("Mapping[str, object]", decoded).get("type")
                        except AttributeError:
                            continue
                        if not isinstance(msg_type, str):
                            continue

                        if not session_matches_user(
                            session,
                            user,
                            request=request,
                            message=cast(Mapping[str, object], decoded),
                        ):
                            close_reason = "message_session_invalid"
                            break

                        data = cast(DataT, decoded)
                        if msg_type != "pong" and log.isEnabledFor(logging.DEBUG):
                            masked_data = (
                                {**decoded, "password": "***"}
                                if isinstance(decoded, Mapping) and "password" in decoded
                                else decoded
                            )
                            log.debug(
                                "Websocket (%s) message: %s",
                                id(ws),
                                masked_data,
                            )
                        if msg_type == "logout":
                            close_reason = "client_logout"
                            await ws.close()
                        elif msg_type == "disconnect":
                            close_reason = "client_disconnect_request"
                            # Used only to test socket disconnection...
                            await ws.close(code=1009)
                        else:
                            ws[GAMEPLAY_EXPIRY_GRACE_KEY] = not session_matches_user(session, user)
                            await custom_msg_processor(app_state, user, ws, data)
                elif msg.type == aiohttp.WSMsgType.CLOSED:
                    close_reason = "ws_message_closed"
                    log.debug(
                        "%s websocket %s msg.type == aiohttp.WSMsgType.CLOSED",
                        request.rel_url.path,
                        id(ws),
                    )
                    break
                elif msg.type == aiohttp.WSMsgType.ERROR:
                    close_reason = "ws_message_error"
                    exc = ws.exception()
                    if exc is None or isinstance(
                        exc,
                        (ConnectionResetError, ClientConnectionResetError, OSError, TimeoutError),
                    ):
                        log.debug(
                            "%s ws %s msg.type == aiohttp.WSMsgType.ERROR: %r",
                            request.rel_url.path,
                            id(ws),
                            exc,
                        )
                    else:
                        log.warning(
                            "%s ws %s msg.type == aiohttp.WSMsgType.ERROR: %r",
                            request.rel_url.path,
                            id(ws),
                            exc,
                        )
                    break
                else:
                    log.debug("%s ws other msg.type %s %s", request.rel_url.path, msg.type, msg)
    except (TimeoutError, OSError) as exc:
        close_reason = f"{type(exc).__name__}: {exc!s}"
        # Disconnected or stale. These errors are normally intentionally quiet.
    except Exception:
        close_reason = "unexpected_server_exception"
        log.exception(
            "Exception in % socket handling owned by %s ",
            request.rel_url.path,
            user.username,
        )
    finally:
        if diagnose:
            now = monotonic()
            log.warning(
                "TEST_ROUND_WS_CLOSE user=%s game=%s reason=%s code=%s exception=%r "
                "lifetime_secs=%.1f last_rx_age_secs=%.1f last_app_ping_age_secs=%s",
                user.username,
                request.match_info.get("gameId"),
                close_reason,
                ws.close_code,
                ws.exception(),
                now - opened_at,
                now - last_received_at,
                (None if last_app_heartbeat_at is None else round(now - last_app_heartbeat_at, 1)),
            )
        user.authenticated_sockets.discard(ws)
        log.debug("%s finally: await ws.close() %s", request.rel_url.path, user.username)
        try:
            await ws.close()
        finally:
            # Handler cancellation can prevent process_ws from returning to its caller.
            if on_close is not None:
                await on_close(app_state, ws, user)

    return ws


async def ws_send_str(ws: WebSocketResponse, msg: str) -> bool:
    try:
        await asyncio.wait_for(ws.send_str(msg), timeout=_SEND_TIMEOUT_SECS)
        return True
    except (TimeoutError, ConnectionResetError, ClientConnectionResetError, RuntimeError):
        # Peer disconnected between scheduling and actual send.
        return False


async def ws_send_str_many(ws_set: Iterable[WebSocketResponse | None], msg: str) -> int:
    sockets = [ws for ws in ws_set if ws is not None]
    if len(sockets) == 0:
        return 0

    # Cap fan-out inside one broadcast without coupling unrelated broadcasts.
    sem = asyncio.Semaphore(min(_SEND_CONCURRENCY, len(sockets)))

    async def one(ws: WebSocketResponse) -> bool:
        async with sem:
            try:
                await asyncio.wait_for(ws.send_str(msg), timeout=_SEND_TIMEOUT_SECS)
                return True
            except (TimeoutError, ConnectionResetError, ClientConnectionResetError, RuntimeError):
                return False
            except Exception:
                return False

    results = await asyncio.gather(*(one(ws) for ws in sockets))
    return sum(results)


async def ws_send_json(ws: WebSocketResponse | None, msg: Mapping[str, object] | None) -> bool:
    if ws is None:
        log.error("ws_send_json: ws is None")
        return False
    try:
        await asyncio.wait_for(ws.send_str(_ws_json_dumps(msg)), timeout=_SEND_TIMEOUT_SECS)
        return True
    except (TimeoutError, ConnectionResetError, ClientConnectionResetError, RuntimeError):
        # Peer disconnected between scheduling and actual send.
        return False
    except Exception:
        log.exception("Exception in ws_send_json()")
        return False


async def ws_send_json_many(
    ws_set: Iterable[WebSocketResponse | None], msg: Mapping[str, object] | None
) -> int:
    try:
        payload = _ws_json_dumps(msg)
    except Exception:
        log.exception("Exception in ws_send_json_many()")
        return 0

    return await ws_send_str_many(ws_set, payload)


async def ws_send_json_many_ordered(
    ws_set: Iterable[WebSocketResponse | None],
    messages: Iterable[Mapping[str, object] | None],
) -> int:
    try:
        payloads = [_ws_json_dumps(message) for message in messages]
    except Exception:
        log.exception("Exception in ws_send_json_many_ordered()")
        return 0

    sockets = [ws for ws in ws_set if ws is not None]
    if len(sockets) == 0 or len(payloads) == 0:
        return 0

    # Fan out across sockets, but keep each socket's message sequence ordered.
    # This avoids multiplying the normal broadcast concurrency when several
    # related messages need to be delivered together.
    sem = asyncio.Semaphore(min(_SEND_CONCURRENCY, len(sockets)))

    async def one(ws: WebSocketResponse) -> int:
        sent = 0
        for payload in payloads:
            async with sem:
                try:
                    await asyncio.wait_for(ws.send_str(payload), timeout=_SEND_TIMEOUT_SECS)
                    sent += 1
                except (
                    TimeoutError,
                    ConnectionResetError,
                    ClientConnectionResetError,
                    RuntimeError,
                ):
                    break
                except Exception:
                    break
        return sent

    results = await asyncio.gather(*(one(ws) for ws in sockets))
    return sum(results)
