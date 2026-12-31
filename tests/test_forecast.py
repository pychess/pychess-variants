from __future__ import annotations

import asyncio
import json
from itertools import count
from unittest.mock import AsyncMock, patch

import chushogi
import forecast
from aiohttp.test_utils import AioHTTPTestCase
from game import Game, StaleMovePersistenceError
from mongomock_motor import AsyncMongoMockClient
from newid import id8
from pychess_global_app_state_utils import get_app_state
from user import User
from utils import insert_game_to_db, load_game, notification_items_for_user, play_move
from wsr import handle_takeback

from server import make_app


class ForecastTests(AioHTTPTestCase):
    async def get_application(self):
        return make_app(db_client=AsyncMongoMockClient(tz_aware=True))

    async def setUpAsync(self):
        await super().setUpAsync()
        self.state = get_app_state(self.app)
        self.white = User(self.state, username="alice")
        self.black = User(self.state, username="bob")
        for player in (self.white, self.black):
            self.state.users[player.username] = player
        game = Game(self.state, id8(), "chess", "", self.white, self.black, corr=True)
        self.state.games[game.id] = self.game = game
        await insert_game_to_db(game, self.state)

    async def post(self, user, lines, **kwargs):
        data = {
            "ply": self.game.ply,
            "positionId": self.game.position_id(),
            "previous": [],
            "lines": lines,
            **kwargs,
        }
        with patch("views.analysis.get_user_context", return_value=(user, {})):
            response = await self.client.post(f"/corranalysis/{self.game.id}/forecasts", json=data)
            return response.status

    async def move(self, move):
        async with self.game.move_lock:
            player = self.game.get_player_at(self.game.board.color, self.game.board)
            await play_move(self.state, player, self.game, move)

    async def test_turn_alert_expires_on_reply_before_the_next_conditional_turn(self):
        # White's saved moves each leave Black a real decision. Only the most
        # recent unanswered move should remain in the bell, including after reload.
        await self.move("e2e4")
        self.assertEqual(await self.post(self.white, [["e7e5", "g1f3", "b8c6", "f1c4"]]), 200)
        tabs = [asyncio.Queue(maxsize=1), asyncio.Queue(maxsize=1)]
        self.black.notify_channels.update(tabs)
        await self.move("e7e5")
        for tab in tabs:
            alerts = json.loads(tab.get_nowait())
            self.assertEqual([item["content"]["san"] for item in alerts], ["Nf3"])
        self.assertFalse(self.white.notifications)
        await self.move("b8c6")
        self.assertEqual(self.game.ply, 5)
        for tab in tabs:
            alerts = json.loads(tab.get_nowait())
            self.assertEqual([item["content"]["san"] for item in alerts], ["Bc4"])
        self.black.notifications = None
        alerts = await notification_items_for_user(self.state, self.black)
        self.assertEqual([item["content"]["san"] for item in alerts], ["Bc4"])
        await self.move("g8f6")
        for tab in tabs:
            self.assertEqual(json.loads(tab.get_nowait()), [])
        self.assertEqual(
            await self.state.db.notify.count_documents({"notifies": self.black.username}), 0
        )

    async def test_new_turn_replaces_only_unread_alerts_for_this_game(self):
        await self.move("e2e4")
        await self.black.notified()
        await self.black.notify_corr_move(self.game, "older")
        other = Game(self.state, id8(), "chess", "", self.white, self.black, corr=True)
        self.state.games[other.id] = other
        await self.black.notify_corr_move(other, "d4")
        await self.black.notify_corr_move(self.game, "latest")
        self.assertEqual(
            [item["content"]["san"] for item in self.black.notifications if not item["read"]],
            ["d4", "latest"],
        )
        await self.state.db.inbox_thread.insert_one(
            {"users": ["bob", "charlie"], "lastMsg": {"user": "charlie"}}
        )
        tab = asyncio.Queue()
        self.black.notify_channels.add(tab)
        await self.move("e7e5")
        alerts = json.loads(tab.get_nowait())
        self.assertEqual({item["type"] for item in alerts}, {"corrMove", "inboxMsg"})
        self.assertEqual(
            {item["content"]["san"]: item["read"] for item in alerts if item["type"] == "corrMove"},
            {"e4": True, "d4": False},
        )
        self.black.notifications = None
        reloaded = await notification_items_for_user(self.state, self.black)
        self.assertEqual(
            {item["content"]["id"] for item in reloaded}, {self.game.id, other.id, "charlie"}
        )
        self.assertEqual(len(reloaded), 3)
        await other.cancel_clocks_for_eviction()

    async def test_game_end_expires_an_unanswered_turn_alert(self):
        await self.move("e2e4")
        self.assertEqual(self.black.notifications[-1]["type"], "corrMove")
        await self.game.game_ended(self.black, "resign")
        self.assertFalse(self.black.notifications)
        self.assertEqual(self.white.notifications[-1]["type"], "gameEnd")
        self.assertEqual(await self.state.db.notify.count_documents({"type": "corrMove"}), 0)

    async def test_failed_automatic_reply_notifies_the_player_on_the_reloaded_board(self):
        self.assertEqual(await self.post(self.black, [["e2e4", "e7e5"]]), 200)
        save_move = Game.save_move

        async def conflict_on_reply(game, move, *args, **kwargs):
            if move == "e7e5":
                raise StaleMovePersistenceError
            await save_move(game, move, *args, **kwargs)

        with patch.object(Game, "save_move", conflict_on_reply):
            await self.move("e2e4")
        current = self.state.games[self.game.id]
        self.assertIsNot(current, self.game)
        self.assertEqual(current.board.move_stack, ["e2e4"])
        self.assertEqual([item["content"]["san"] for item in self.black.notifications], ["e4"])
        self.assertFalse(self.white.notifications)

    async def test_notification_failure_does_not_interrupt_board_delivery(self):
        sockets = [AsyncMock(), AsyncMock()]
        for player, ws in zip((self.white, self.black), sockets):
            player.add_ws_for_game(self.game.id, ws)
        with (
            patch.object(
                self.black, "notify_corr_move", side_effect=RuntimeError("DB unavailable")
            ),
            self.assertLogs("game", level="ERROR"),
        ):
            await self.move("e2e4")
        for ws in sockets:
            board = json.loads(ws.send_str.await_args.args[0])
            self.assertEqual(board["ply"], 1)
            self.assertEqual(board["type"], "board")
        self.assertEqual(self.game.result, "*")

    async def test_storage_failure_is_not_reported_as_a_saved_plan(self):
        with (
            patch("forecast.save", side_effect=RuntimeError("storage unavailable")),
            self.assertLogs("forecast", level="ERROR"),
        ):
            self.assertEqual(await self.post(self.white, [["e7e5", "g1f3"]], play="e2e4"), 503)
        self.assertEqual(self.game.board.move_stack, ["e2e4"])
        self.assertEqual(self.game.result, "*")
        self.assertEqual(self.black.notifications[-1]["type"], "corrMove")

    async def test_auto_checkmate_finishes_and_discards_the_remaining_lines(self):
        plan = [["f2f3", "e7e5", "g2g4", "d8h4"], ["e2e4", "c7c5"]]
        self.assertEqual(await self.post(self.black, plan), 200)
        await self.move("f2f3")
        await self.move("g2g4")
        self.assertEqual(self.game.result, "0-1")
        self.assertEqual(self.game.ply, 4)
        self.assertEqual(await self.state.db.forecast.count_documents({}), 0)

    async def test_reply_offline_after_reload_and_branch_pruning(self):
        lines = [["e2e4", "e7e5", "g1f3", "b8c6"], ["d2d4", "d7d5"]]
        self.assertEqual(await self.post(self.black, lines), 200)
        self.assertEqual(await forecast.load(self.game, self.white), [])
        self.assertNotIn("forecast", self.game.get_board(full=True))
        self.state.games.pop(self.game.id)
        await self.game.cancel_clocks_for_eviction()
        self.game = await load_game(self.state, self.game.id)
        await self.move("e2e4")
        self.assertEqual(self.game.board.move_stack, ["e2e4", "e7e5"])
        self.assertEqual(await forecast.load(self.game, self.black), [["g1f3", "b8c6"]])
        self.assertFalse(self.black.notifications)
        self.assertEqual(self.white.notifications[-1]["type"], "corrMove")
        await self.move("d2d4")
        self.assertEqual(self.game.ply, 3)
        self.assertEqual(await forecast.load(self.game, self.black), [])

    async def test_play_and_save_chains_both_sides(self):
        self.assertEqual(await self.post(self.black, [["e2e4", "e7e5", "g1f3", "b8c6"]]), 200)
        self.assertEqual(await self.post(self.white, [["e7e5", "g1f3"]], play="e2e4"), 200)
        self.assertEqual(self.game.board.move_stack, ["e2e4", "e7e5", "g1f3", "b8c6"])
        self.assertEqual(self.game.stopwatch.ply, 4)
        self.assertEqual(await self.state.db.forecast.count_documents({}), 0)
        self.assertEqual(len(self.white.notifications), 1)
        self.assertFalse(self.black.notifications)

    async def test_reject_stale_wrong_turn_and_spectator(self):
        lines = [["e2e4", "c7c5"]]
        self.assertEqual(await self.post(User(self.state, username="other"), lines), 403)
        self.assertEqual(await self.post(self.white, lines), 409)
        self.assertEqual(await self.post(self.black, lines, play="e2e4"), 409)
        self.assertEqual(await self.post(self.black, lines, positionId="old"), 409)
        self.assertEqual(await self.post(self.black, lines), 200)
        self.assertEqual(await self.post(self.black, []), 409)
        self.assertEqual(await self.post(self.black, [], previous=lines), 200)
        self.assertEqual(self.game.ply, 0)
        self.assertEqual(await forecast.load(self.game, self.black), [])

    async def test_validation_yields_and_reuses_shared_prefixes(self):
        lines = [["e2e4", "e7e5", "g1f3", "b8c6"], ["e2e4", "e7e5", "f1c4", "g8f6"]]
        # Simulate expensive plies without depending on the machine's engine speed.
        board_type = type(self.game.board)
        with (
            patch("forecast.monotonic", side_effect=count()),
            patch.object(board_type, "push", autospec=True, side_effect=board_type.push) as push,
        ):
            task = asyncio.create_task(forecast.validate(self.game, lines, None))
            await asyncio.sleep(0)
            self.assertFalse(task.done())
            self.assertEqual(await task, lines)
            self.assertEqual(push.call_count, 6)
        self.assertEqual(self.game.board.move_stack, [])

    async def test_move_during_validation_prevents_saving_a_stale_plan(self):
        validate = forecast.validate

        async def validate_and_move(game, lines, play):
            plans = await validate(game, lines, play)
            self.assertFalse(game.move_lock.locked())
            await self.move("d2d4")
            return plans

        with patch("forecast.validate", validate_and_move):
            self.assertEqual(await self.post(self.black, [["e2e4", "e7e5"]]), 409)
        self.assertEqual(await self.state.db.forecast.count_documents({}), 0)

    async def test_illegal_ambiguous_and_overlong_lines(self):
        for lines in [
            [["e2e4"]],
            [["e2e4", "b7b4"]],
            [["e2e4", "e7e5"], ["e2e4", "c7c5"]],
            [["e2e4", "e7e5"]] * 31,
            [["e2e4", "e7e5"] * 16],
        ]:
            self.assertEqual(await self.post(self.black, lines), 400)
        self.assertEqual(await self.post(self.white, [["e7e5", "f2f5"]], play="e2e4"), 400)
        self.assertEqual(self.game.ply, 0)
        self.assertEqual(self.game.board.move_stack, [])
        self.assertEqual(await self.state.db.forecast.count_documents({}), 0)

    async def test_cancel_and_takeback_do_not_resurrect_a_plan(self):
        lines = [["e2e4", "e7e5"]]
        self.assertEqual(await self.post(self.black, lines), 200)
        self.assertEqual(await self.post(self.black, [], previous=lines), 200)
        await self.move("e2e4")
        self.assertEqual(self.game.ply, 1)
        await self.move("c7c5")
        self.assertEqual(await self.post(self.black, [["g1f3", "b8c6"]]), 200)
        self.assertTrue(self.white.notifications)
        spectator = User(self.state, username="charlie")
        self.game.spectators.add(spectator)
        sockets = [AsyncMock() for _ in range(3)]
        for player, ws in zip((self.white, self.black, spectator), sockets):
            player.add_ws_for_game(self.game.id, ws)
        await handle_takeback(sockets[1], self.black, self.game)
        await handle_takeback(sockets[0], self.white, self.game)
        self.assertEqual(await self.state.db.forecast.count_documents({}), 0)
        self.assertFalse(self.white.notifications)
        self.assertEqual(await self.state.db.notify.count_documents({"type": "corrMove"}), 0)
        for ws in sockets:
            board = json.loads(ws.send_str.await_args.args[0])
            self.assertTrue(board["takeback"])
            if ws is sockets[2]:
                self.assertNotIn("forecastCount", board)
            else:
                self.assertEqual(board["forecastCount"], 0)

    async def test_game_end_clears_plans_and_rejects_writes(self):
        self.assertEqual(await self.post(self.black, [["e2e4", "e7e5"]]), 200)
        await self.game.game_ended(self.white, "resign")
        self.assertEqual(await self.state.db.forecast.count_documents({}), 0)
        self.assertEqual(await self.post(self.black, []), 403)

    async def test_recheck_reply_legality_before_execution(self):
        await forecast.save(self.game, self.black, [["e2e4", "e7e3"]])
        await self.move("e2e4")
        self.assertEqual(self.game.board.move_stack, ["e2e4"])
        self.assertEqual(self.game.result, "*")
        self.assertEqual(self.black.notifications[-1]["type"], "corrMove")

    async def test_other_modes_and_hidden_games(self):
        self.game.corr = False
        self.assertEqual(await self.post(self.black, []), 403)
        self.game.corr = True
        for variant in ["fogofwar", "jieqi"]:
            game = Game(self.state, id8(), variant, "", self.white, self.black, corr=True)
            self.assertFalse(forecast.available(game))
            await game.cancel_clocks_for_eviction()

    async def chu_game(self, fen: str) -> Game:
        game = Game(self.state, id8(), "chushogi", fen, self.white, self.black, corr=True)
        self.state.games[game.id] = self.game = game
        await insert_game_to_db(game, self.state)
        return game

    async def test_chu_lion_branches_are_private_and_play_as_complete_moves(self):
        fen = "1r9k/12/12/12/12/3pp7/3N8/12/12/12/12/K11 w - 1"
        game = await self.chu_game(fen)
        lines = [["d6d7e7", "b12b11"], ["d6d7d6", "e7e6"]]
        legal = game.legal_moves
        self.assertEqual(await self.post(self.black, lines), 200)
        self.assertEqual(await forecast.load(game, self.black), lines)
        self.assertEqual(await self.post(self.black, [["d6d7e7", "e7e6"]], previous=lines), 400)
        self.assertEqual(await self.post(self.black, [["9g9f8f", "b12b11"]], previous=lines), 400)
        self.assertEqual(game.board.move_stack, [])
        assert game.board._chu is not None
        self.assertEqual(game.board._chu.fen(), fen)
        self.assertEqual(game.legal_moves, legal)
        await self.move("d6d7e7")
        self.assertEqual(game.board.move_stack, lines[0])
        self.assertEqual(await forecast.load(game, self.black), [])

    async def test_chu_play_and_save_validates_replies_after_the_lion_move(self):
        fen = "1r9k/12/12/12/12/3pp7/3N8/12/12/12/12/K11 w - 1"
        game = await self.chu_game(fen)
        lines = [["b12b11", "e7d6"], ["b12b10", "e7d6"]]
        self.assertEqual(await self.post(self.white, lines, play="9g9f8f"), 400)
        self.assertEqual(await self.post(self.white, lines, play="d6d7e7"), 200)
        self.assertEqual(game.board.move_stack, ["d6d7e7"])
        self.assertEqual(await forecast.load(game, self.white), lines)
        self.state.games.pop(game.id)
        await game.cancel_clocks_for_eviction()
        self.game = await load_game(self.state, game.id)
        # On reload the saved move stack may be ahead of the live Chu engine.
        self.assertEqual(await forecast.validate(self.game, lines, None), lines)
        await self.move("b12b11")
        self.assertEqual(self.game.board.move_stack, ["d6d7e7", *lines[0]])

    async def test_chu_snapshot_validates_only_new_moves_and_preserves_repetition(self):
        fen = "10k1/2r9/12/12/12/12/12/12/12/12/9R2/1K10 w - 1"
        game = Game(self.state, id8(), "chushogi", fen, self.white, self.black, corr=True)
        self.state.games[game.id] = self.game = game
        cycle = ["j2j3", "c11c10", "j3j2", "c10c11"]
        for move in cycle * 2:
            game.board.push(move)
        with (
            patch("forecast.monotonic", side_effect=count()),
            patch.object(
                chushogi.Game, "push", autospec=True, side_effect=chushogi.Game.push
            ) as push,
        ):
            task = asyncio.create_task(forecast.validate(game, [cycle], None))
            await asyncio.sleep(0)
            self.assertFalse(task.done())
            # Rewinding the live game must not rewind the in-flight validation.
            game.board.pop()
            self.assertEqual(await task, [cycle])
            self.assertEqual(push.call_count, len(cycle))
            self.assertEqual(game.board.move_stack, (cycle * 2)[:-1])
        game.board.push(cycle[-1])
        # The next cycle ends the game. A snapshot of just the FEN would allow more moves.
        with self.assertRaises(ValueError):
            await forecast.validate(game, [cycle + cycle[:2]], None)
        self.assertEqual(game.board.move_stack, cycle * 2)
        self.assertIsNone(game.board.chushogi_outcome())

    async def test_castling_promotion_and_drop_coordinates(self):
        for variant, fen, chess960, line in [
            ("chess", "4k3/P7/8/8/8/8/8/4K3 w - - 0 1", False, ["a7a8q", "e8d7"]),
            ("chess", "4k3/8/8/8/8/8/8/R3K2R w KQ - 0 1", True, ["e1h1", "e8e7"]),
            ("crazyhouse", "4k3/8/8/8/8/8/8/4K3[PNp] w - - 0 1", False, ["N@f3", "P@d4"]),
        ]:
            with self.subTest(variant=variant, fen=fen):
                game = Game(
                    self.state,
                    id8(),
                    variant,
                    fen,
                    self.white,
                    self.black,
                    corr=True,
                    chess960=chess960,
                )
                self.state.games[game.id] = self.game = game
                await insert_game_to_db(game, self.state)
                self.assertEqual(await self.post(self.black, [line]), 200)
                await self.move(line[0])
                self.assertEqual(game.board.move_stack, line)
                await game.cancel_clocks_for_eviction()

    async def test_only_the_owner_sees_lines_and_only_on_correspondence_analysis(self):
        lines = [["e2e4", "e7e5"]]
        self.assertEqual(await self.post(self.black, lines), 200)
        for user, path, panel, moves in [
            (self.black, f"/corranalysis/{self.game.id}", True, True),
            (self.white, f"/corranalysis/{self.game.id}", True, False),
            (User(self.state, username="observer"), f"/corranalysis/{self.game.id}", False, False),
            (self.black, f"/{self.game.id}?ply=0", False, False),
        ]:
            with patch("views.analysis.get_user_context", return_value=(user, {})):
                response = await self.client.get(path)
                self.assertEqual(response.status, 200)
                html = await response.text()
                self.assertEqual("data-forecast=" in html, panel)
                self.assertEqual("e7e5" in html, moves)

    async def test_concurrent_play_and_save_commits_once(self):
        async def submit():
            return await self.client.post(
                f"/corranalysis/{self.game.id}/forecasts",
                json={
                    "play": "e2e4",
                    "lines": [["e7e5", "g1f3"]],
                    "previous": [],
                    "ply": 0,
                    "positionId": self.game.position_id(),
                },
            )

        with patch("views.analysis.get_user_context", return_value=(self.white, {})):
            results = await asyncio.gather(submit(), submit())
        self.assertEqual(sorted(response.status for response in results), [200, 409])
        self.assertEqual(self.game.board.move_stack, ["e2e4"])
        self.assertEqual(await forecast.load(self.game, self.white), [["e7e5", "g1f3"]])
