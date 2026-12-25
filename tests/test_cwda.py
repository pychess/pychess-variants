from __future__ import annotations

import unittest
from types import SimpleNamespace
from typing import cast

import fishnet
import pyffish as sf
from aiohttp.test_utils import AioHTTPTestCase
from const import CREATED, STARTED
from fairy.cwda import (
    CWDA_ARMIES,
    CWDA_DEFAULT_FEN,
    CWDA_START_FENS,
    cwda_betza_diagram_groups,
    cwda_engine_variant,
    cwda_start_fen,
)
from fairy.fairy_board import BLACK, WHITE, FairyBoard, modded_variant
from game import Game
from mongomock_motor import AsyncMongoMockClient
from pychess_global_app_state_utils import get_app_state
from pymongo.asynchronous.mongo_client import AsyncMongoClient
from rated_start import can_rate_custom_start
from user import User
from utils import insert_game_to_db, load_game, sanitize_fen
from variants import DEV_VARIANTS, RATED_VARIANTS, ServerVariants
from wsr import handle_army

from server import make_app


class ChessWithDifferentArmiesTestCase(unittest.TestCase):
    def test_movement_diagrams_are_grouped_by_fairy_army(self) -> None:
        groups = cwda_betza_diagram_groups()

        self.assertEqual(
            [group["name"] for group in groups],
            ["Colorbound Clobberers", "Nutty Knights", "Remarkable Rookies"],
        )
        self.assertEqual([len(group["diagrams"]) for group in groups], [4, 4, 4])
        self.assertEqual(
            [diagram["betza"] for group in groups for diagram in group["diagrams"]],
            [
                "BD",
                "WA",
                "FAD",
                "BN",
                "fsRbK",
                "FvN",
                "fhNbKsW",
                "KfsRfhN",
                "R4",
                "WD",
                "FDH",
                "RN",
            ],
        )
        self.assertTrue(
            all("<svg" in diagram["svg"] for group in groups for diagram in group["diagrams"])
        )

    def test_all_ordered_matchups_are_available(self) -> None:
        self.assertEqual(ServerVariants.CWDA.translated_name, "CWDA")
        self.assertEqual(len(CWDA_START_FENS), 16)
        self.assertEqual(len(set(CWDA_START_FENS)), 16)

    def test_variant_remains_dev_only_until_approved(self) -> None:
        self.assertIn(ServerVariants.CWDA, DEV_VARIANTS)
        self.assertNotIn("cwda", RATED_VARIANTS)

    def test_public_variant_routes_to_ten_matchup_profiles(self) -> None:
        profiles = {cwda_engine_variant(fen) for fen in CWDA_START_FENS}

        self.assertEqual(
            profiles,
            {
                "chess",
                "cwda-fide-clobberers",
                "cwda-fide-knights",
                "cwda-fide-rookies",
                "cwda-clobberers",
                "cwda-clobberers-knights",
                "cwda-clobberers-rookies",
                "cwda-knights",
                "cwda-knights-rookies",
                "cwda-rookies",
            },
        )
        self.assertEqual(modded_variant("cwda", False, ""), "cwda-fide-clobberers")
        self.assertEqual(
            modded_variant("cwda", False, CWDA_DEFAULT_FEN),
            "cwda-fide-clobberers",
        )

    def test_reversed_colors_use_the_same_rules_profile(self) -> None:
        normal = "gihokhig/pppppppp/8/8/8/8/PPPPPPPP/DWACKAWD w KQkq - 0 1"
        reversed_colors = "dwackawd/pppppppp/8/8/8/8/PPPPPPPP/GIHOKHIG w KQkq - 0 1"

        self.assertEqual(cwda_engine_variant(normal), "cwda-clobberers-knights")
        self.assertEqual(cwda_engine_variant(reversed_colors), "cwda-clobberers-knights")

    def test_fairy_board_keeps_public_start_but_uses_hidden_profile(self) -> None:
        board = FairyBoard("cwda")

        self.assertEqual(board.initial_fen, CWDA_DEFAULT_FEN)
        self.assertEqual(board.variant, "cwda-fide-clobberers")

    def test_all_curated_starts_pass_the_position_level_rating_check(self) -> None:
        for fen in CWDA_START_FENS:
            with self.subTest(fen=fen):
                self.assertEqual(sf.validate_fen(fen, cwda_engine_variant(fen), False), sf.FEN_OK)
                self.assertEqual(sanitize_fen("cwda", fen, False), (True, fen))
                self.assertTrue(can_rate_custom_start("cwda", fen))

    def test_site_variant_is_explicitly_casual_only(self) -> None:
        self.assertFalse(ServerVariants.CWDA.rating_enabled)
        self.assertNotIn("cwda", RATED_VARIANTS)

    def test_promotion_targets_are_limited_to_the_armies_in_the_game(self) -> None:
        for white in CWDA_ARMIES:
            for black in CWDA_ARMIES:
                profile = cwda_engine_variant(cwda_start_fen(white, black))
                for fen, move in (
                    ("k7/7P/8/8/8/8/8/K7 w - - 0 1", "h7h8"),
                    ("k7/8/8/8/8/8/7p/K7 b - - 0 1", "h2h1"),
                ):
                    with self.subTest(white=white.name, black=black.name, move=move):
                        targets = {
                            m[-1]
                            for m in sf.legal_moves(profile, fen, [], False)
                            if m.startswith(move)
                        }
                        self.assertEqual(targets, set(white.pieces + black.pieces))

    def test_colorbound_queenside_castling_uses_the_b_file(self) -> None:
        fen = "4k3/8/8/8/8/8/8/D3K2D w KQ - 0 1"
        moves = sf.legal_moves("cwda-clobberers", fen, [], False)

        self.assertIn("e1b1", moves)
        self.assertNotIn("e1c1", moves)

    def test_other_armies_use_standard_queenside_castling(self) -> None:
        fen = "4k3/8/8/8/8/8/8/S3K2S w KQ - 0 1"
        moves = sf.legal_moves("cwda-rookies", fen, [], False)

        self.assertIn("e1c1", moves)
        self.assertNotIn("e1b1", moves)

    def test_fishnet_payload_contains_only_the_profile_inheritance_chain(self) -> None:
        app_state = SimpleNamespace(catalogued_variants={})
        ini = fishnet.fishnet_variants_ini(app_state, "cwda-clobberers-knights")

        self.assertLess(
            ini.index("[cwda:chess]"),
            ini.index("[cwda-clobberers-knights:cwda]"),
        )
        self.assertNotIn("[cwda-fide-rookies:cwda]", ini)


class ArmySelectionTestCase(AioHTTPTestCase):
    async def get_application(self):
        return make_app(db_client=cast(AsyncMongoClient, AsyncMongoMockClient(tz_aware=True)))

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.state = get_app_state(self.app)
        self.white = User(self.state, username="WhiteArmy")
        self.black = User(self.state, username="BlackArmy")
        for player in (self.white, self.black):
            self.state.users[player.username] = player

    async def test_private_choices_survive_reload_and_lock_until_reveal(self):
        game = Game(self.state, "ArmyTest", "cwda", "", self.white, self.black)
        await insert_game_to_db(game, self.state)
        fide, other = CWDA_ARMIES[:2]
        await game.play_move("e2e4")
        self.assertEqual(game.ply, 0)
        self.assertEqual(game.status, CREATED)
        await game.choose_army(WHITE, "invalid")
        await handle_army(
            User(self.state, username="Viewer"),
            {"type": "chooseArmy", "gameId": game.id, "army": other.back_rank},
            game,
        )
        self.assertEqual(game.armies, ["", ""])
        await game.choose_army(WHITE, fide.back_rank)
        await game.choose_army(WHITE, other.back_rank)
        self.assertEqual(
            game.get_board(full=True, persp_color=WHITE).get("armySetup"), fide.back_rank
        )
        self.assertEqual(game.get_board(full=True, persp_color=BLACK).get("armySetup"), "")
        self.assertEqual(game.get_board(full=True).get("armySetup"), "")
        await game.stopwatch.cancel()
        restored = await load_game(self.state, game.id)
        assert isinstance(restored, Game)
        self.assertIsNot(restored, game)
        self.addAsyncCleanup(restored.stopwatch.cancel)
        self.assertEqual(restored.armies, [fide.back_rank, ""])
        await restored.choose_army(BLACK, fide.back_rank)
        self.assertEqual(restored.status, STARTED)
        self.assertEqual(restored.board.variant, "chess")
        self.assertEqual(restored.initial_fen, cwda_start_fen(fide, fide))
        self.assertNotIn("armySetup", restored.get_board(full=True))
        doc = await self.state.db.game.find_one({"_id": game.id})
        self.assertNotIn("armies", doc)
        self.assertEqual(doc["if"], restored.initial_fen)
        await restored.choose_army(BLACK, other.back_rank)
        await restored.play_move("e2e4")
        self.assertEqual(restored.board.move_stack, ["e2e4"])

    async def test_bot_game_skips_setup_and_uses_selected_pair(self):
        bot = User(self.state, username="ArmyBot", bot=True)
        fen = cwda_start_fen(CWDA_ARMIES[2], CWDA_ARMIES[3])
        game = Game(self.state, "ArmyBots", "cwda", fen, self.white, bot)
        self.addAsyncCleanup(game.stopwatch.cancel)
        self.assertIsNone(game.armies)
        self.assertNotIn("armySetup", game.get_board(full=True))
        self.assertEqual(game.initial_fen, fen)
        self.assertEqual(game.board.variant, cwda_engine_variant(fen))


if __name__ == "__main__":
    unittest.main(verbosity=2)
