"""Hidden-information redaction across previews, spectator views and page context.

Fog of War hides *board occupancy*, so every surface that exposes a position
must redact it while the game is running. Jieqi hides only *piece identities*,
which its FEN already encodes as '~'-marked covered pieces, so it must keep
showing up normally - redacting it would be a regression.
"""

from __future__ import annotations

import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import patch

import test_logger
from compress import R2C
from const import DARK_FEN, STARTED
from fairy.fairy_board import FairyBoard, get_fog_fen
from game import Game
from game_api import _is_live_fog_game, _redact_live_fog_doc
from glicko2.glicko2 import new_default_perf_map
from user import User
from utils import corr_games, simul_games
from variants import VARIANTS, ServerVariants
from views import add_game_context
from wsl import UNSUPPORTED_BOT_API_VARIANTS

test_logger.init_test_logger()

FOG_VARIANTS = ("fogofwar", "fogofwardouble")
PERFS = new_default_perf_map(VARIANTS)


def make_game(game_id: str, variant: str, *, chess960: bool = False) -> Game:
    """A started game with the clock stubbed out, like test_embassy_castling_pgn's
    helper, but able to pick the randomized (960) form of a variant."""
    app_state = SimpleNamespace(anon_as_test_users=False)
    wplayer = User(app_state, username="White", perfs=PERFS)
    bplayer = User(app_state, username="Black", perfs=PERFS)
    stopwatch = SimpleNamespace(mins=10, stop=lambda: None)
    with (
        patch("game.Clock", return_value=stopwatch),
        patch("game.CorrClock", return_value=stopwatch),
    ):
        game = Game(
            app_state,
            game_id,
            variant,
            "",
            wplayer,
            bplayer,
            base=10,
            inc=0,
            rated=False,
            chess960=chess960,
            create=False,
        )
    game.date = datetime(2026, 2, 18, tzinfo=UTC)
    game.status = STARTED
    return game


def _spectator():
    return SimpleNamespace(username="spectator")


class FogRedactionTestCase(unittest.TestCase):
    def test_fog_games_are_redacted_for_players_and_spectators(self):
        for variant in FOG_VARIANTS:
            with self.subTest(variant=variant):
                game = make_game(f"fog-{variant}", variant, chess960=True)
                self.assertTrue(game.fow)

                for user, label in (
                    (game.wplayer, "white"),
                    (game.bplayer, "black"),
                    (_spectator(), "spectator"),
                ):
                    with self.subTest(viewer=label):
                        context: dict[str, object] = {}
                        add_game_context(game, None, user, context)
                        self.assertIn("*", context["fen"])

    def test_fog_games_are_redacted_in_previews_and_lists(self):
        game = make_game("fog-lists", "fogofwar")
        for serializer in (corr_games, simul_games):
            with self.subTest(serializer=serializer.__name__):
                entry = serializer([game])[0]
                self.assertEqual(entry["fen"], DARK_FEN)
                self.assertEqual(entry["lastMove"], "")

    def test_randomized_fog_start_is_not_leaked_through_the_page_context(self):
        # A double-random start FEN names both back ranks, so an in-progress
        # game must never ship it unmasked to any viewer.
        game = make_game("fog-start", "fogofwardouble", chess960=True)
        real_start = game.initial_fen
        self.assertTrue(real_start, "chess960 games snapshot their start FEN")

        for user, label in ((game.wplayer, "white"), (_spectator(), "spectator")):
            with self.subTest(viewer=label):
                context: dict[str, object] = {}
                add_game_context(game, None, user, context)
                self.assertNotEqual(context["initialFen"], real_start)
                self.assertIn("*", context["initialFen"])

    def test_finished_fog_game_is_fully_revealed(self):
        game = make_game("fog-done", "fogofwardouble", chess960=True)
        game.status = STARTED + 1
        game.result = "1-0"

        context: dict[str, object] = {}
        add_game_context(game, None, game.wplayer, context)
        self.assertEqual(context["fen"], game.board.fen)
        self.assertEqual(context["initialFen"], game.initial_fen)
        self.assertNotIn("*", context["fen"])


class JieqiNotRedactedTestCase(unittest.TestCase):
    """Jieqi has hidden_info too, but covered pieces are already safe in the
    FEN. Keying redaction on hidden_info instead of fog mode silently hid it
    from TV, game lists and previews."""

    def test_jieqi_is_not_treated_as_fog(self):
        game = make_game("jieqi-game", "jieqi")
        self.assertTrue(game.server_variant.hidden_info)
        self.assertFalse(game.fow)

    def test_jieqi_keeps_showing_its_position_in_previews_and_lists(self):
        game = make_game("jieqi-lists", "jieqi")
        for serializer in (corr_games, simul_games):
            with self.subTest(serializer=serializer.__name__):
                entry = serializer([game])[0]
                self.assertNotEqual(entry["fen"], DARK_FEN)
                self.assertEqual(entry["fen"], game.board.fen)

    def test_jieqi_page_context_is_unredacted(self):
        game = make_game("jieqi-ctx", "jieqi")
        context: dict[str, object] = {}
        add_game_context(game, None, _spectator(), context)
        self.assertEqual(context["fen"], game.board.fen)
        self.assertNotIn("*", context["fen"])


class OrdinaryVariantContextTestCase(unittest.TestCase):
    def test_default_start_keeps_an_empty_initial_fen(self):
        # An empty initialFen means "default start" to the client; filling it
        # in changes alternateStartName() and the cgCtrl/gameCtrl fallback.
        game = make_game("plain-chess", "chess")
        context: dict[str, object] = {}
        add_game_context(game, None, game.wplayer, context)
        self.assertEqual(context["initialFen"], game.initial_fen)
        self.assertEqual(context["fen"], game.board.fen)


class FogCastlingVisibilityTestCase(unittest.TestCase):
    """Fairy-Stockfish encodes chess960 castling as the king capturing its own
    rook, so fog_area() never reports the squares the king and rook land on.
    The client only sees the masked FEN, so castling looked illegal there."""

    CASTLING_FEN = "4k3/8/8/8/8/8/8/RK2B1R1 w GA - 0 1"

    def test_castling_destinations_are_revealed(self):
        for variant in FOG_VARIANTS:
            with self.subTest(variant=variant):
                fog = get_fog_fen(self.CASTLING_FEN, 0, variant, True)
                white_rank = fog.split()[0].split("/")[-1]
                self.assertNotIn("*", white_rank)

    def test_castling_actually_executes_from_the_revealed_position(self):
        # Revealing the squares is only useful if the move is then playable:
        # queenside castling must land the king on c1 and the rook on d1.
        for variant in FOG_VARIANTS:
            with self.subTest(variant=variant):
                board = FairyBoard(variant, self.CASTLING_FEN, True)
                self.assertIn("b1a1", board.legal_moves())
                board.push("b1a1")
                self.assertEqual(board.fen.split()[0].split("/")[-1], "2KRB1R1")

    def test_opponent_half_of_the_board_stays_hidden(self):
        fog = get_fog_fen(self.CASTLING_FEN, 0, "fogofwar", True)
        self.assertIn("*", fog.split()[0].split("/")[0])


class LiveFogResponsePrivacyTestCase(unittest.TestCase):
    """Blanking the derived fields is not enough: the serializers hand back the
    stored game document, so the raw keys it was derived from ship too.

    The serializers rewrite doc["v"] from the stored code to the variant name
    before redacting, which is why the variant is passed in. See
    test_fog_game_api for the same thing through the real API responses."""

    VARIANT = "fogofwardouble"

    def _doc(self, status=STARTED):
        return {
            "_id": "g1",
            "v": ServerVariants.FOGOFWARDOUBLE960.code,
            "z": 1,
            "s": status,
            "us": ["White", "Black"],
            "r": R2C["*"],
            "if": "qnrbkrbn/pppppppp/8/8/8/8/PPPPPPPP/NQRKRNBB w CEcf - 0 1",
            "f": "qnrbkrbn/ppp1pppp/8/3p4/5P2/8/PPPPP1PP/NQRKRNBB w CEcf - 0 2",
            "m": ["aaaa", "bbbb"],
            "d": datetime(2026, 2, 18, tzinfo=UTC),
            "b": 5,
            "i": 3,
        }

    def test_live_fog_game_keeps_its_start_and_moves_private(self):
        doc = _redact_live_fog_doc(self._doc(), self.VARIANT)
        self.assertNotIn("if", doc)
        self.assertEqual(doc["initialFen"], "")
        self.assertEqual(doc["f"], DARK_FEN)
        self.assertEqual(doc["m"], "")

    def test_finished_fog_game_is_left_untouched(self):
        original = self._doc(status=STARTED + 1)
        doc = _redact_live_fog_doc(dict(original), self.VARIANT)
        self.assertEqual(doc["if"], original["if"])
        self.assertEqual(doc["f"], original["f"])
        self.assertEqual(doc["m"], original["m"])

    def test_live_fog_games_are_skipped_by_pgn_export(self):
        self.assertTrue(_is_live_fog_game(self._doc(), self.VARIANT))
        self.assertFalse(_is_live_fog_game(self._doc(status=STARTED + 1), self.VARIANT))

    def test_other_variants_are_exported_normally(self):
        self.assertFalse(_is_live_fog_game(self._doc(), "chess"))


class BotApiAccessTestCase(unittest.TestCase):
    """The BOT API streams the full position and skips Game.legal_moves, so it
    cannot honour fog visibility or the Lao Tzu drop rule."""

    def test_randomized_fog_is_closed_to_external_bots(self):
        # Keyed on the server name, so the mirrored 960 form is covered
        # without changing plain Fog of War, which BOTs already play.
        self.assertIn("fogofwar960", UNSUPPORTED_BOT_API_VARIANTS)
        self.assertIn("fogofwardouble960", UNSUPPORTED_BOT_API_VARIANTS)
        self.assertNotIn("fogofwar", UNSUPPORTED_BOT_API_VARIANTS)

    def test_ordinary_variants_stay_open(self):
        self.assertNotIn("chess", UNSUPPORTED_BOT_API_VARIANTS)
        self.assertNotIn("crazyhouse", UNSUPPORTED_BOT_API_VARIANTS)


if __name__ == "__main__":
    unittest.main(verbosity=2)
