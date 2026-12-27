import unittest
from unittest.mock import patch

from rated_start import can_rate_start
from variants import (
    DEV_VARIANTS,
    RATED_VARIANTS,
    VARIANTS,
    ServerVariants,
    get_playable_variant,
    get_server_variant,
)


class VariantMetadataTestCase(unittest.TestCase):
    def test_fogofwar_hidden_info_metadata(self):
        self.assertTrue(ServerVariants.FOGOFWAR.hidden_info)
        self.assertEqual(ServerVariants.FOGOFWAR.hidden_info_mode, "fog")

    def test_jieqi_hidden_info_metadata(self):
        self.assertTrue(ServerVariants.JIEQI.hidden_info)
        self.assertEqual(ServerVariants.JIEQI.hidden_info_mode, "covered_pieces")

    def test_chess_hidden_info_metadata_defaults(self):
        self.assertFalse(ServerVariants.CHESS.hidden_info)
        self.assertEqual(ServerVariants.CHESS.hidden_info_mode, "none")

    def test_remaining_playtest_variants_are_dev_only(self):
        for variant in DEV_VARIANTS:
            with self.subTest(variant=variant.server_name):
                with patch("variants.PROD", False):
                    self.assertIs(
                        get_playable_variant(variant.uci_variant, variant.chess960), variant
                    )
                with patch("variants.PROD", True), self.assertRaises(KeyError):
                    get_playable_variant(variant.uci_variant, variant.chess960)

    def test_production_rated_variants(self):
        with patch("variants.PROD", True):
            for variant in (
                ServerVariants.CWDA,
                ServerVariants.CHUSHOGI,
                ServerVariants.LAOTZU960,
                ServerVariants.FOGOFWAR,
            ):
                with self.subTest(variant=variant.server_name):
                    self.assertNotIn(variant, DEV_VARIANTS)
                    self.assertIn(variant.server_name, RATED_VARIANTS)
                    self.assertIs(VARIANTS[variant.server_name], variant)
                    self.assertIs(
                        get_playable_variant(variant.uci_variant, variant.chess960), variant
                    )
                    self.assertTrue(can_rate_start(variant.uci_variant, "", variant.chess960))

    def test_randomized_fog_is_only_available_for_history(self):
        for variant in (
            ServerVariants.FOGOFWAR960,
            ServerVariants.FOGOFWARDOUBLE,
            ServerVariants.FOGOFWARDOUBLE960,
        ):
            with self.subTest(variant=variant.server_name):
                self.assertNotIn(variant.server_name, VARIANTS)
                self.assertFalse(can_rate_start(variant.uci_variant, "", variant.chess960))
                self.assertIs(get_server_variant(variant.uci_variant, variant.chess960), variant)
                for prod in (False, True):
                    with patch("variants.PROD", prod), self.assertRaises(KeyError):
                        get_playable_variant(variant.uci_variant, variant.chess960)


if __name__ == "__main__":
    unittest.main(verbosity=2)
