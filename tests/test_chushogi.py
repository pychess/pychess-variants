import unittest
from unittest.mock import patch

from const import STARTED, VARIANTEND
from fairy.fairy_board import FairyBoard
from test_embassy_castling_pgn import make_game
from utils import sanitize_fen
from variants import get_server_variant

LION_FEN = "1r9k/12/12/12/12/3pp7/3N8/12/12/12/12/K11 w - 1"
LION_MOVE = "d6d7e7"


class ChuShogiTestCase(unittest.TestCase):
    def test_move_codec_and_reloaded_board(self):
        variant = get_server_variant("chushogi", False)
        for move in (LION_MOVE, "i12j11k10", "k11l12+", "f9e10f9"):
            self.assertEqual(variant.move_decoding(variant.move_encoding(move)), move)

        board = FairyBoard("chushogi", LION_FEN)
        self.assertIn(LION_MOVE, board.cached_legal_moves())
        self.assertFalse(board.push("9g9f8f", raise_on_error=False))
        self.assertEqual(board.move_stack, [])
        board.push(LION_MOVE)

        restored = FairyBoard("chushogi", LION_FEN)
        restored.move_stack = board.move_stack.copy()
        restored.fen, restored.ply, restored.color = board.fen, board.ply, board.color
        self.assertEqual(restored.cached_legal_moves(), board.cached_legal_moves())
        restored.pop()
        self.assertEqual(restored.fen, LION_FEN)
        self.assertEqual(restored.move_stack, [])

    def test_custom_start_and_royal_capture(self):
        fen = "11k/12/12/12/12/12/12/12/12/12/12/+E10R w - 1"
        self.assertEqual(sanitize_fen("chushogi", fen, False), (True, fen))
        self.assertFalse(sanitize_fen("chushogi", fen.replace("+E10R", "KK10"), False)[0])

        game = make_game(
            "chulast", "chushogi", "12/12/12/12/12/6k5/6R5/12/12/12/12/K11 w - 1", corr=True
        )
        game.status = STARTED
        game.board.push("g6g7")
        game.update_status()
        self.assertEqual((game.status, game.result), (VARIANTEND, "1-0"))

    def test_server_replay_and_notation_reuse(self):
        game = make_game("chureply", "chushogi", LION_FEN)
        game.status = STARTED
        game.board.push(LION_MOVE)
        snapshot = game.get_board(full=True)
        self.assertEqual(snapshot["steps"][-1]["move"], LION_MOVE)
        self.assertEqual(snapshot["steps"][-1]["san"], "Lnx9fx8f")
        self.assertEqual(snapshot["legalMoves"], list(game.legal_moves))
        self.assertTrue(game.uci_usi.endswith(" moves 9g9f8f"))
        with patch("game.get_san_moves", side_effect=AssertionError("replayed SAN")):
            self.assertIn("Lnx9fx8f", game.pgn)
