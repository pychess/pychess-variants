from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from const import ANON_PREFIX, BUILTIN_BOTS, IMPORTED
from generate_crosstable import _recount, generate_crosstable
from mongomock_motor import AsyncMongoMockClient
from variants import TWO_BOARD_VARIANT_CODES


class GenerateCrosstableTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = AsyncMongoMockClient(tz_aware=True).test
        self.state = SimpleNamespace(db=self.db)
        self.start = datetime(2026, 1, 1, tzinfo=UTC)

    async def game(self, game_id, **fields):
        doc = {"_id": game_id, "us": ["A", "B"], "r": "a", "v": "n", "d": self.start, "p": 10}
        await self.db.game.insert_one({**doc, **fields})

    async def test_only_live_eligible_games_and_pairs_are_rebuilt(self):
        await self.db.user.insert_one({"_id": "Engine", "title": "BOT"})
        await self.game("external", us=["A", "Engine"])
        await self.game("builtin", us=["A", BUILTIN_BOTS[0]])
        await self.game("anon", us=["A", ANON_PREFIX + "player"])
        await self.game("oldanon", us=["A", "Anon-123"])
        await self.game("import", y=IMPORTED)
        await self.game("ongoing", r="d")
        await self.game("bug", v=TWO_BOARD_VARIANT_CODES[0], us=["A", "B", "C", "D"])
        await self.game("short", p=2, sid="simul")
        await self.game("forfeit", p=0, tid="tournament", us=["B", "A"], r="b")
        await self.game("draw", r="c", d=self.start + timedelta(days=1))
        await self.game("other", us=["B", "C"])
        await self.db.crosstable.insert_one(
            {"_id": "A/Engine", "s1": 10, "s2": 0, "r": ["external+"]}
        )
        await self.db.crosstable.insert_one({"_id": "AA/B", "s1": 0, "s2": 10, "r": ["other-"]})

        await generate_crosstable(self.state, "A")
        expected = {"_id": "A/B", "s1": 15, "s2": 5, "r": ["forfeit+", "draw="]}
        self.assertEqual(await self.db.crosstable.find_one({"_id": "A/B"}), expected)
        self.assertIsNone(await self.db.crosstable.find_one({"_id": "A/Engine"}))
        self.assertIsNotNone(await self.db.crosstable.find_one({"_id": "AA/B"}))
        self.assertIsNone(await self.db.crosstable.find_one({"_id": "B/C"}))

        await generate_crosstable(self.state)
        self.assertEqual(await self.db.crosstable.find_one({"_id": "A/B"}), expected)
        self.assertEqual(await self.db.crosstable.count_documents({}), 2)
        self.assertIsNotNone(await self.db.crosstable.find_one({"_id": "B/C"}))

    async def test_keep_twenty_by_finish_then_legacy_last_move_then_start(self):
        await self.game("finished", l=self.start, finishedAt=self.start + timedelta(days=30))
        await self.game("legacy", l=self.start + timedelta(days=25), r="b")
        for day in range(1, 21):
            await self.game(f"game{day}", d=self.start + timedelta(days=day))
        await generate_crosstable(self.state, "B")
        table = await self.db.crosstable.find_one({"_id": "A/B"})
        self.assertEqual((table["s1"], table["s2"]), (210, 10))
        self.assertEqual(table["r"], [f"game{i}+" for i in range(3, 21)] + ["legacy-", "finished+"])

    async def test_concurrent_result_forces_recount(self):
        await self.game("first")
        for existing in (False, True):
            with self.subTest(existing=existing):
                await self.db.game.delete_one({"_id": "second"})
                await self.db.crosstable.delete_many({})
                if existing:
                    await generate_crosstable(self.state)

                async def finish_after_scan(db, players, bots):
                    tables = await _recount(db, players, bots)
                    if players == "A":
                        await self.game("second", r="b", d=self.start + timedelta(days=1))
                        await db.crosstable.update_one(
                            {"_id": "A/B"},
                            {"$inc": {"s2": 10}, "$push": {"r": "second-"}},
                            upsert=True,
                        )
                    return tables

                with patch("generate_crosstable._recount", finish_after_scan):
                    await generate_crosstable(self.state, "A")
                self.assertEqual(
                    await self.db.crosstable.find_one({"_id": "A/B"}),
                    {"_id": "A/B", "s1": 10, "s2": 10, "r": ["first+", "second-"]},
                )
