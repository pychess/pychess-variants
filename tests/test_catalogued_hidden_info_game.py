from __future__ import annotations

import unittest
from unittest.mock import patch

import pyffish as sf
import test_logger
from fairy.fairy_board import FairyBoard, _own_piece_squares, _parse_fen_rank, get_fog_fen
from test_embassy_castling_pgn import make_game
from variants import register_catalogued_server_variant, unregister_catalogued_server_variant

test_logger.init_test_logger()

CATALOGUED_FOW_INI = """[testcatfow:chess]
king = -
commoner = k
castlingKingPiece = k
extinctionValue = loss
extinctionPieceTypes = k
pieceDrops = true
capturesToHand = true
# pychessHiddenInfo = fog
# pychessDropsRequireVisibility = true
"""

START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR[] w KQkq - 0 1"
MIDGAME_FEN = "rnqbbnkr/pppppppp/8/8/8/8/PPPPPPPP/QRBNKBRN[P] w BGbh - 0 1"


class CataloguedHiddenInfoGameTestCase(unittest.TestCase):
    """Proves the fog/drop-visibility machinery is already generic: it works
    for a catalogued (user-defined) variant exactly as it already does for a
    built-in one, once hidden_info/drops_require_visibility are set."""

    def setUp(self):
        sf.load_variant_config(CATALOGUED_FOW_INI)
        register_catalogued_server_variant(
            "testcatfow",
            "Test Catalogued FoW",
            hidden_info=True,
            hidden_info_mode="fog",
            drops_require_visibility=True,
        )
        self.addCleanup(unregister_catalogued_server_variant, "testcatfow")

    def test_game_reports_fog_and_drop_visibility_metadata(self):
        game = make_game("catfow-game", "testcatfow", START_FEN)
        self.assertTrue(game.fow)
        self.assertTrue(game.server_variant.hidden_info)
        self.assertTrue(game.server_variant.drops_require_visibility)

    def test_fog_fen_redacts_the_board_for_a_catalogued_variant(self):
        fog = get_fog_fen(MIDGAME_FEN, 0, "testcatfow", False, drops_require_visibility=True)
        ranks = fog.split()[0].split("/")
        # Black's distant ranks stay hidden; white's own back rank is visible.
        self.assertEqual(ranks[0], "********")
        self.assertNotIn("*", ranks[-1])

    def test_drop_visibility_filter_matches_built_in_behavior(self):
        board = FairyBoard("testcatfow", MIDGAME_FEN, False)
        visible = board.visible_drop_squares()
        drop_moves = [move for move in board.legal_moves() if "@" in move]
        blocked = [move for move in drop_moves if move[2:4] not in visible]
        allowed = [move for move in drop_moves if move[2:4] in visible]
        self.assertTrue(allowed)
        self.assertTrue(blocked)

    def test_game_legal_moves_excludes_hidden_drops_but_keeps_visible_ones(self):
        # Regression: the filter used to run only on human move submission,
        # so has_legal_move and the Random-Mover bot (which both read
        # game.legal_moves directly) saw the engine's full, unfiltered list.
        game = make_game("catfow-mixed", "testcatfow", MIDGAME_FEN)
        with (
            patch.object(game.board, "cached_legal_moves", return_value=("e2e4", "P@h8", "P@a3")),
            patch.object(game.board, "visible_drop_squares", return_value={"a3"}),
        ):
            self.assertEqual(set(game.legal_moves), {"e2e4", "P@a3"})
            self.assertTrue(game.has_legal_move)

    def test_game_has_no_legal_move_when_every_option_is_a_hidden_drop(self):
        # A human can't submit any of these drops, a bot (Random-Mover)
        # shouldn't be able to play one either, and the game must recognize
        # it has no legal move rather than hang waiting on an unplayable turn.
        game = make_game("catfow-trapped", "testcatfow", MIDGAME_FEN)
        with (
            patch.object(game.board, "cached_legal_moves", return_value=("P@h8", "N@g6")),
            patch.object(game.board, "visible_drop_squares", return_value=set()),
        ):
            self.assertEqual(game.legal_moves, ())
            self.assertFalse(game.has_legal_move)

    def test_fen_rank_parsing_handles_double_digit_empty_runs(self):
        # Regression: a single-character-at-a-time digit scan read "10" as
        # "1" then "0" (one empty square total instead of ten), corrupting
        # any rank with 10+ consecutive empty squares (e.g. Capablanca's
        # 10-file boards).
        self.assertEqual(_parse_fen_rank("10"), ["."] * 10)
        self.assertEqual(_parse_fen_rank("r8r"), ["r", *["."] * 8, "r"])

    def test_own_piece_squares_uses_actual_board_height_not_eight(self):
        # Regression: rank numbers were hardcoded as "8 - rank_index",
        # misplacing every square on a board that isn't exactly 8 ranks tall.
        placement = "rnbcqkabnr/pppppppppp/10/10/10/10/PPPPPPPPPP/RNBCQKABNR"
        visible = _own_piece_squares(placement, 0)
        self.assertIn("a1", visible)
        self.assertIn("j2", visible)
        self.assertNotIn("a8", visible)

    def test_castling_destination_is_revealed_despite_fog(self):
        # Fairy-Stockfish's chess960 castling notation reports a move as the
        # king "capturing" its own rook, so fog masking otherwise never
        # reveals the king's/rook's actual post-castling squares (c/d or
        # f/g), making a legal castle look illegal to the client.
        fen = "4k3/8/8/8/8/8/8/RK2B1R1[] w GA - 0 1"
        fog = get_fog_fen(fen, 0, "testcatfow", True, drops_require_visibility=True)
        white_rank = fog.split()[0].split("/")[-1]
        self.assertNotIn("*", white_rank)


if __name__ == "__main__":
    unittest.main(verbosity=2)
