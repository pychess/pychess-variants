from __future__ import annotations

import logging
import re
from collections import defaultdict
from datetime import datetime
from heapq import heappush, heappushpop
from typing import Any

from compress import C2R
from const import ANON_PREFIX, BUILTIN_BOTS, IMPORTED
from pymongo.errors import DuplicateKeyError
from typing_defs import Crosstable
from variants import TWO_BOARD_VARIANT_CODES

log = logging.getLogger(__name__)


def crosstable_score(result: str, white_first: bool) -> tuple[int, int, str]:
    if result == "1/2-1/2":
        return 5, 5, "="
    if result == ("1-0" if white_first else "0-1"):
        return 10, 0, "+"
    return 0, 10, "-"


async def _recount(
    db: Any, players: str | dict[str, list[str]] | None, bots: set[str]
) -> dict[str, Crosstable]:
    query: dict[str, object] = {
        "r": {"$in": ["a", "b", "c"]},
        "y": {"$ne": IMPORTED},
        "v": {"$nin": TWO_BOARD_VARIANT_CODES},
    }
    if players is not None:
        query["us"] = players
    fields = {"us": 1, "r": 1, "p": 1, "tid": 1, "d": 1, "l": 1, "finishedAt": 1}
    totals: dict[str, Crosstable] = {}
    recent: defaultdict[str, list[tuple[datetime, str]]] = defaultdict(list)
    async for doc in db.game.find(query, fields):
        # Older game records lack a ply count. Short non-tournament games were
        # normally deleted, but short simul games are retained without scoring.
        if doc.get("p", 3) < 3 and doc.get("tid") is None:
            continue
        if len(doc["us"]) != 2:
            continue
        white, black = doc["us"]
        if any(name in bots or name.startswith((ANON_PREFIX, "Anon-")) for name in (white, black)):
            continue

        first, second = sorted((white, black))
        key = f"{first}/{second}"
        s1, s2, suffix = crosstable_score(C2R[doc["r"]], white == first)
        table = totals.setdefault(key, {"_id": key, "s1": 0, "s2": 0, "r": []})
        table["s1"] += s1
        table["s2"] += s2

        # Correspondence games can finish weeks after other games that started later.
        finished = doc.get("finishedAt") or doc.get("l") or doc["d"]
        entry = (finished, doc["_id"] + suffix)
        history = recent[key]
        if len(history) < 20:
            heappush(history, entry)
        else:
            heappushpop(history, entry)

    for key, history in recent.items():
        totals[key]["r"] = [entry for _, entry in sorted(history)]
    return totals


async def _publish(
    collection: Any, previous: Crosstable | None, rebuilt: Crosstable | None
) -> bool:
    # Compare against the document read BEFORE scanning games. A concurrent
    # result must trigger a recount, even when it created the pair's first row.
    if previous is None:
        if rebuilt is None:
            return True
        try:
            await collection.insert_one(rebuilt)
        except DuplicateKeyError:
            return False
        return True
    if rebuilt is None:
        return (await collection.delete_one(previous)).deleted_count == 1
    return (await collection.replace_one(previous, rebuilt)).matched_count == 1


async def generate_crosstable(app_state: Any, username: str | None = None) -> None:
    db = app_state.db
    log.info("START generate_crosstable %s", username)
    scope = {}
    if username is not None:
        scope = {"_id": re.compile(rf"(^|/){re.escape(username)}(/|$)")}

    previous = {row["_id"]: row async for row in db.crosstable.find(scope)}
    bots = set(BUILTIN_BOTS)
    bots.update(await db.user.distinct("_id", {"title": "BOT"}))
    tables = await _recount(db, username, bots)
    for key in tables.keys() | previous.keys():
        before = previous.get(key)
        rebuilt = tables.get(key)
        retries = 0
        while not await _publish(db.crosstable, before, rebuilt):
            if retries == 3:
                raise RuntimeError(f"Crosstable for {key} kept changing during regeneration")
            retries += 1
            before = await db.crosstable.find_one({"_id": key})
            pair = {"$all": key.split("/")}
            rebuilt = (await _recount(db, pair, bots)).get(key)
    log.info("DONE generate_crosstable %s", username)
