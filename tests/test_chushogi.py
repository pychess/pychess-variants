import unittest
from unittest.mock import patch

from analysis_advice import prepare_analysis_line
from const import STARTED, VARIANTEND
from fairy.fairy_board import FairyBoard
from test_embassy_castling_pgn import make_game
from utils import sanitize_fen
from variants import get_server_variant

LION_FEN = "1r9k/12/12/12/12/3pp7/3N8/12/12/12/12/K11 w - 1"
LION_MOVE = "d6d7e7"


class ChuShogiTestCase(unittest.TestCase):
    def test_analysis_line_uses_chu_shogi_notation_for_both_fields(self):
        board = FairyBoard("chushogi", LION_FEN)
        with patch.object(board.sf, "get_san", side_effect=AssertionError("native SAN")) as native:
            (step,) = prepare_analysis_line(board, [LION_MOVE])

        native.assert_not_called()
        self.assertEqual(step["san"], "Lnx9fx8f")
        self.assertEqual(step["sanSAN"], "Lnx9fx8f")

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

        game = make_game("chulast", "chushogi", "12/12/12/12/12/6k5/6R5/12/12/12/12/K11 w - 1")
        game.status = STARTED
        game.board.push("g6g7")
        game.update_status()
        self.assertEqual((game.status, game.result), (VARIANTEND, "1-0"))
        self.assertEqual(game.get_board(full=True)["endReason"], "royals_captured")

    def test_repetition_reason_survives_reload(self):
        fen = "10k1/2r9/12/12/12/12/12/12/12/12/9R2/1K10 w - 1"
        game = make_game("churepeat", "chushogi", fen)
        game.status = STARTED
        self.assertNotIn("endReason", game.get_board(full=True))
        for move in ("j2j3", "c11c10", "j3j2", "c10c11") * 3:
            game.board.push(move)
        game.update_status()
        self.assertEqual((game.status, game.result), (VARIANTEND, "1/2-1/2"))
        self.assertEqual(game.get_board(full=True)["endReason"], "repetition")

        restored = make_game("churepeat", "chushogi", fen)
        restored.status, restored.result = game.status, game.result
        restored.board.move_stack = game.board.move_stack.copy()
        restored.board.fen = game.board.fen
        restored.board.ply = game.board.ply
        self.assertEqual(
            restored.get_board(full=True, client_history=True)["endReason"], "repetition"
        )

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
