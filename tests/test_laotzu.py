"""Lao Tzu's visible-drop rule.

A drop is only legal onto a square already reachable by an ordinary move. That
changes which moves exist, so move acceptance, game-end adjudication, bot move
selection and the destinations offered in the browser must all agree on one
filtered list.
"""

from __future__ import annotations

import unittest
from unittest.mock import patch

import test_logger
from const import STALEMATE, STARTED
from fairy.fairy_board import FairyBoard, get_fog_fen
from test_hidden_info_redaction import make_game
from wsl import UNSUPPORTED_BOT_API_VARIANTS

test_logger.init_test_logger()

# White has a pawn in hand and has not moved; only ranks 3 and 4 are reachable.
HAND_FEN = "nrqbbnkr/pppppppp/8/8/8/8/PPPPPPPP/QRBNKBRN[P] w BGbh - 0 1"
# Queenside castling available, with a queen in hand.
CASTLING_HAND_FEN = "4k3/8/8/8/8/8/8/RK2B1R1[Q] w GA - 0 1"


class VisibleDropSquaresTestCase(unittest.TestCase):
    def test_drops_are_limited_to_squares_reachable_without_dropping(self):
        board = FairyBoard("laotzu", HAND_FEN, True)
        visible = board.visible_drop_squares()
        self.assertIn("a3", visible)
        self.assertIn("d4", visible)
        self.assertNotIn("a5", visible)
        self.assertNotIn("h6", visible)

        drops = [move for move in board.legal_moves() if "@" in move]
        self.assertTrue([m for m in drops if m[2:4] in visible], "some drops stay legal")
        self.assertTrue([m for m in drops if m[2:4] not in visible], "some are filtered out")


class GameLegalMovesTestCase(unittest.TestCase):
    def test_hidden_drops_are_filtered_out_and_visible_ones_kept(self):
        game = make_game("laotzu-mixed", "laotzu", chess960=True)
        with (
            patch.object(game.board, "cached_legal_moves", return_value=("e2e4", "P@h8", "P@a3")),
            patch.object(game.board, "visible_drop_squares", return_value={"a3"}),
        ):
            self.assertEqual(set(game.legal_moves), {"e2e4", "P@a3"})
            self.assertTrue(game.has_legal_move)

    def test_game_has_no_legal_move_when_only_hidden_drops_remain(self):
        # A human could not move here, so the game must not stay alive, and
        # Random-Mover (which picks from game.legal_moves) must not be handed
        # a move the server would reject.
        game = make_game("laotzu-trapped", "laotzu", chess960=True)
        with (
            patch.object(game.board, "cached_legal_moves", return_value=("P@h8", "N@g6")),
            patch.object(game.board, "visible_drop_squares", return_value=set()),
        ):
            self.assertEqual(game.legal_moves, ())
            self.assertFalse(game.has_legal_move)

    def test_the_game_ends_in_stalemate_without_asking_the_engine(self):
        # pyffish.game_result() requires its own move list to be empty and
        # asserts on that in assertion-enabled builds, but the engine still
        # sees the drops we filtered out, so we must adjudicate ourselves.
        game = make_game("laotzu-stalemate", "laotzu", chess960=True)
        with (
            patch.object(game.board, "cached_legal_moves", return_value=("P@h8",)),
            patch.object(game.board, "visible_drop_squares", return_value=set()),
            patch.object(game.board, "game_result", side_effect=AssertionError("asked the engine")),
        ):
            game.update_status()

        self.assertEqual(game.status, STALEMATE)
        self.assertEqual(game.result, "1/2-1/2")

    def test_other_variants_are_untouched(self):
        game = make_game("fog-plain", "fogofwar")
        self.assertFalse(game.server_variant.drops_require_visibility)
        self.assertEqual(game.legal_moves, game.board.cached_legal_moves())


class FogMaskTestCase(unittest.TestCase):
    def test_drop_only_terrain_stays_hidden(self):
        # The engine treats anything droppable as visible, which would reveal
        # the empty board as soon as you hold a piece. Lao Tzu must not.
        laotzu = get_fog_fen(HAND_FEN, 0, "laotzu", True, True)
        engine = get_fog_fen(HAND_FEN, 0, "laotzu", True, False)
        self.assertEqual(laotzu.split()[0].split("/")[3], "********")
        self.assertEqual(engine.split()[0].split("/")[3], "8")

    def test_hand_and_side_to_move_survive_masking(self):
        fields = get_fog_fen(HAND_FEN, 0, "laotzu", True, True).split()
        self.assertTrue(fields[0].endswith("[P]"))
        self.assertEqual(fields[1], "w")


class ServerAuthoritativeDestsTestCase(unittest.TestCase):
    """Revealing the castling squares makes them look empty to the browser, so
    its own move generator would offer a drop there that the server rejects.
    The mover therefore gets the server's list instead."""

    def test_castling_square_is_not_offered_as_a_drop(self):
        board = FairyBoard("laotzu", CASTLING_HAND_FEN, True)
        fog = get_fog_fen(CASTLING_HAND_FEN, 0, "laotzu", True, True)

        # d1 reads as an empty square in the masked FEN (needed for castling)
        self.assertNotIn("*", fog.split()[0].split("/")[-1])
        # but it is not a legal drop target.
        self.assertNotIn("d1", board.visible_drop_squares())

        game = make_game("laotzu-castle", "laotzu", chess960=True)
        game.board = board
        self.assertNotIn("Q@d1", game.legal_moves)
        self.assertIn("b1a1", game.legal_moves, "queenside castling stays legal")

    def test_board_response_carries_legal_moves_for_the_player_to_move(self):
        game = make_game("laotzu-dests", "laotzu", chess960=True)
        game.status = STARTED

        mover = game.get_board(full=True, persp_color=game.board.color)
        waiting = game.get_board(full=True, persp_color=1 - game.board.color)
        spectator = game.get_board(full=True, persp_color=None)

        self.assertEqual(mover["legalMoves"], list(game.legal_moves))
        self.assertNotIn("legalMoves", waiting)
        self.assertNotIn("legalMoves", spectator)

    def test_board_response_omits_legal_moves_for_variants_without_the_rule(self):
        game = make_game("fog-dests", "fogofwar")
        game.status = STARTED
        board = game.get_board(full=True, persp_color=game.board.color)
        self.assertNotIn("legalMoves", board)


class BotApiTestCase(unittest.TestCase):
    def test_external_bots_cannot_be_challenged_to_lao_tzu(self):
        # The BOT API streams the full position and does not run submitted
        # moves through Game.legal_moves, so it cannot honour the drop rule.
        # The guard is keyed on the server name, so both forms are listed.
        self.assertIn("laotzu", UNSUPPORTED_BOT_API_VARIANTS)
        self.assertIn("laotzu960", UNSUPPORTED_BOT_API_VARIANTS)


if __name__ == "__main__":
    unittest.main(verbosity=2)
