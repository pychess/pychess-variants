"""Fog games in the public game APIs.

A fog game's position, starting position and moves stay secret until it ends,
and the profile and search endpoints hand back the stored document, so these
tests go through the real responses rather than the redaction helper.
"""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime

import test_logger
from aiohttp.test_utils import AioHTTPTestCase
from compress import R2C
from const import DARK_FEN, MATE, STARTED
from mongomock_motor import AsyncMongoMockClient
from pychess_global_app_state_utils import get_app_state
from user import User
from variants import ServerVariants

from server import make_app

test_logger.init_test_logger()

START_FEN = "qnrbkrbn/pppppppp/8/8/8/8/PPPPPPPP/NQRKRNBB w CEcf - 0 1"
CURRENT_FEN = "qnrbkrbn/ppp1pppp/8/3p4/5P2/8/PPPPP1PP/NQRKRNBB w CEcf - 0 2"


class FogGameApiTestCase(AioHTTPTestCase):
    async def get_application(self):
        return make_app(db_client=AsyncMongoMockClient(tz_aware=True), simple_cookie_storage=True)

    async def tearDownAsync(self):
        await self.client.close()

    async def asyncSetUp(self):
        await super().asyncSetUp()
        app_state = get_app_state(self.app)
        for username in ("White", "Black"):
            app_state.users[username] = User(app_state, username=username)
            await app_state.db.user.insert_one({"_id": username, "enabled": True, "perfs": {}})
        session = {"session": {"user_name": "White"}, "created": int(time.time())}
        self.client.session.cookie_jar.update_cookies({"AIOHTTP_SESSION": json.dumps(session)})

    async def _insert_game(self, game_id: str, variant: ServerVariants, status: int) -> None:
        await get_app_state(self.app).db.game.insert_one(
            {
                "_id": game_id,
                "us": ["White", "Black"],
                "p0": {"e": 1500},
                "p1": {"e": 1500},
                "v": variant.code,
                "z": int(variant.chess960),
                "b": 5,
                "i": 3,
                "m": ["aaaa", "bbbb"],
                "d": datetime(2026, 2, 18, tzinfo=UTC),
                "f": CURRENT_FEN,
                "if": START_FEN,
                "s": status,
                "r": R2C["*"] if status <= STARTED else R2C["1-0"],
            }
        )

    async def _profile_games(self) -> list[dict]:
        resp = await self.client.get("/api/games/user/White")
        self.assertEqual(resp.status, 200)
        return await resp.json()

    async def _search_games(self) -> list[dict]:
        resp = await self.client.get("/api/games/search?player1=White")
        self.assertEqual(resp.status, 200)
        payload = await resp.json()
        return payload["games"] if isinstance(payload, dict) else payload

    def _assert_redacted(self, doc: dict) -> None:
        self.assertEqual(doc["f"], DARK_FEN)
        self.assertEqual(doc["m"], "")
        self.assertEqual(doc["lm"], "")
        self.assertEqual(doc["initialFen"], "")
        self.assertNotIn("if", doc)

    def _assert_revealed(self, doc: dict) -> None:
        self.assertEqual(doc["f"], CURRENT_FEN)
        self.assertEqual(doc["if"], START_FEN)
        self.assertEqual(doc["initialFen"], START_FEN)
        self.assertNotEqual(doc["lm"], "")

    async def test_live_fog_games_are_redacted_in_both_apis(self):
        for variant in (
            ServerVariants.FOGOFWAR,
            ServerVariants.FOGOFWAR960,
            ServerVariants.FOGOFWARDOUBLE960,
        ):
            with self.subTest(variant=variant.server_name):
                game_id = f"live{variant.server_name}"[:8]
                await self._insert_game(game_id, variant, STARTED)

                for name, games in (
                    ("profile", await self._profile_games()),
                    ("search", await self._search_games()),
                ):
                    with self.subTest(api=name):
                        doc = next(d for d in games if d["_id"] == game_id)
                        self._assert_redacted(doc)

                await get_app_state(self.app).db.game.delete_many({})

    async def test_finished_fog_games_are_fully_available(self):
        await self._insert_game("donefog1", ServerVariants.FOGOFWAR960, MATE)

        self._assert_revealed((await self._profile_games())[0])
        self._assert_revealed((await self._search_games())[0])

    async def test_other_variants_are_not_touched(self):
        await self._insert_game("plainche", ServerVariants.CHESS, STARTED)

        self._assert_revealed((await self._profile_games())[0])
        self._assert_revealed((await self._search_games())[0])


if __name__ == "__main__":
    import unittest

    unittest.main(verbosity=2)
