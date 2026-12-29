from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from const import NOTIFY_EXPIRE_WEEKS, NOTIFY_PAGE_SIZE
from json_utils import json_dumps
from newid import new_id
from sse_utils import enqueue_sse_payload
from typing_defs import NotificationContent, NotificationDocument

if TYPE_CHECKING:
    from user import User

log = logging.getLogger(__name__)
NOTIFICATION_CACHE_LIMIT = 100


async def _notification_document(
    db, username: str, notif_type: str, content: NotificationContent
) -> NotificationDocument:
    _id = await new_id(None if db is None else db.notify)
    now = datetime.now(UTC)
    return {
        "_id": _id,
        "notifies": username,
        "type": notif_type,
        "read": False,
        "createdAt": now,
        "expireAt": (now + NOTIFY_EXPIRE_WEEKS).isoformat(),
        "content": content,
    }


async def _load_notifications(db, user: User) -> list[NotificationDocument]:
    if user.notifications is None:
        if db is None:
            user.notifications = []
        else:
            # Keep the most recent page after a restart, in append order.
            cursor = db.notify.find({"notifies": user.username}).sort("createdAt", -1)
            recent = await cursor.to_list(length=NOTIFICATION_CACHE_LIMIT)
            user.notifications = recent[::-1]
    return user.notifications


async def notification_items_for_user(app_state, user: User, page_num: int = 0):
    items = await _load_notifications(app_state.db, user)
    if page_num > 0:
        return items[-(page_num + 1) * NOTIFY_PAGE_SIZE : -page_num * NOTIFY_PAGE_SIZE]

    notifications = items[-NOTIFY_PAGE_SIZE:]
    if app_state.db is None:
        return notifications

    cursor = app_state.db.inbox_thread.find(
        {
            "users": user.username,
            "deletedBy": {"$ne": user.username},
            "lastMsg.user": {"$ne": user.username},
            "readBy": {"$ne": user.username},
        }
    )
    cursor.sort("updatedAt", -1)
    cursor.limit(NOTIFY_PAGE_SIZE)
    unread_threads = await cursor.to_list(length=NOTIFY_PAGE_SIZE)

    inbox_notifications = []
    for doc in unread_threads:
        users = doc.get("users", [])
        opp = next((u for u in users if u != user.username), None)
        if not opp:
            continue
        last_msg = doc.get("lastMsg", {}) or {}
        created_at = last_msg.get("createdAt") or doc.get("updatedAt") or datetime.now(UTC)
        inbox_notifications.append(
            {
                "type": "inboxMsg",
                "read": False,
                "createdAt": created_at,
                "content": {"id": opp, "opp": opp},
            }
        )

    combined = notifications + inbox_notifications
    combined.sort(key=lambda item: item.get("createdAt", ""), reverse=True)
    return combined[:NOTIFY_PAGE_SIZE]


async def _publish(user: User) -> None:
    if not user.notify_channels:
        return
    # SSE replaces the whole bell, so keep unread inbox threads in the snapshot.
    try:
        payload = json_dumps(await notification_items_for_user(user.app_state, user))
    except Exception:
        log.exception("Failed to refresh notification snapshot for %s", user.username)
        return
    for queue in tuple(user.notify_channels):
        enqueue_sse_payload(queue, payload, replace_pending=True)


async def clear_corr_move(user: User, game_id: str, *, publish: bool = True) -> None:
    """Retire only unanswered turn reminders for this player and game."""
    if user.bot or user.anon:
        return
    try:
        db = user.app_state.db
        removed = False
        if db is not None:
            result = await db.notify.delete_many(
                {
                    "notifies": user.username,
                    "type": "corrMove",
                    "content.id": game_id,
                    "read": False,
                }
            )
            removed = result.deleted_count > 0
        if user.notifications is not None:
            before = len(user.notifications)
            user.notifications[:] = [
                item
                for item in user.notifications
                if item["type"] != "corrMove"
                or item["read"]
                or item["content"].get("id") != game_id
            ]
            removed = removed or len(user.notifications) != before
        if publish and removed:
            await _publish(user)
    except Exception:
        # Cleanup happens after the move is durable. Never adjudicate it on a bell error.
        log.exception("Failed to clear correspondence alert for %s in %s", user.username, game_id)


async def notify(db, user, notif_type: str, content: NotificationContent) -> None:
    document = await _notification_document(db, user.username, notif_type, content)
    items = await _load_notifications(db, user)
    items.append(document)
    if len(items) > NOTIFICATION_CACHE_LIMIT:
        del items[:-NOTIFICATION_CACHE_LIMIT]
    if db is not None:
        await db.notify.insert_one(document)
    await _publish(user)


async def notify_by_username(
    app_state, username: str, notif_type: str, content: NotificationContent
) -> None:
    """Persist a notification without materializing an offline User in the global cache."""
    user = app_state.users.data.get(username)
    if user is not None:
        await notify(app_state.db, user, notif_type, content)
        return

    if app_state.db is not None:
        document = await _notification_document(app_state.db, username, notif_type, content)
        await app_state.db.notify.insert_one(document)
