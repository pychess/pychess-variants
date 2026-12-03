from __future__ import annotations

import json
import unittest
from types import SimpleNamespace

import pyffish as sf
import test_logger
from const import STARTED
from test_embassy_castling_pgn import make_game
from variants import register_catalogued_server_variant, unregister_catalogued_server_variant
from views import add_game_context

test_logger.init_test_logger()

CATALOGUED_FOW_INI = """[testcatfowctx:chess]
king = -
commoner = k
castlingKingPiece = k
extinctionValue = loss
extinctionPieceTypes = k
pieceDrops = true
capturesToHand = true
chess960 = true
# pychessHiddenInfo = fog
"""

START_FEN = "nrbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBKQBNR[] w HAha - 0 1"


class CataloguedHiddenInfoContextTestCase(unittest.TestCase):
    """Regression for the round page leaking the full (unmasked) position and
    starting FEN for hidden-info variants, independently of get_board()'s own
    (correct) masking - add_game_context() used to compute these separately
    with a literal "fogofwar" check that never matched any other variant."""

    def setUp(self):
        sf.load_variant_config(CATALOGUED_FOW_INI)
        register_catalogued_server_variant(
            "testcatfowctx",
            "Test Catalogued FoW Context",
            random_start=True,
            double_random=True,
            hidden_info=True,
            hidden_info_mode="fog",
        )
        self.addCleanup(unregister_catalogued_server_variant, "testcatfowctx")

    def test_fen_and_initial_fen_are_masked_for_both_players_and_spectator_while_active(self):
        game = make_game("catfowctx-game", "testcatfowctx", START_FEN)
        game.status = STARTED

        for user, label in (
            (game.wplayer, "white"),
            (game.bplayer, "black"),
            (SimpleNamespace(username="spectator"), "spectator"),
        ):
            with self.subTest(user=label):
                context: dict[str, object] = {}
                add_game_context(game, None, user, context)
                self.assertIn("*", context["fen"])
                self.assertIn("*", context["initialFen"])
                board = json.loads(context["board"])
                self.assertEqual(context["fen"], board["fen"])

    def test_full_position_is_revealed_once_the_game_is_over(self):
        game = make_game("catfowctx-done", "testcatfowctx", START_FEN)
        game.status = STARTED + 1
        game.result = "1-0"

        context: dict[str, object] = {}
        add_game_context(game, None, game.wplayer, context)
        self.assertEqual(context["fen"], game.board.fen)
        self.assertEqual(context["initialFen"], game.initial_fen)


if __name__ == "__main__":
    unittest.main(verbosity=2)
