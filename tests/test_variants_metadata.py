import unittest
from unittest.mock import patch

from rated_start import can_rate_start
from variants import DEV_VARIANTS, ServerVariants, get_playable_variant, get_server_variant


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

    def test_new_playtest_variants_are_dev_only(self):
        for variant in (
            ServerVariants.FOGOFWAR960,
            ServerVariants.FOGOFWARDOUBLE,
            ServerVariants.FOGOFWARDOUBLE960,
            ServerVariants.LAOTZU,
            ServerVariants.LAOTZU960,
            ServerVariants.CHUSHOGI,
        ):
            with self.subTest(variant=variant.server_name):
                self.assertIn(variant, DEV_VARIANTS)
                self.assertFalse(can_rate_start(variant.uci_variant, "", variant.chess960))
                with patch("variants.PROD", False):
                    self.assertIs(
                        get_playable_variant(variant.uci_variant, variant.chess960), variant
                    )
                with patch("variants.PROD", True):
                    with self.assertRaises(KeyError):
                        get_playable_variant(variant.uci_variant, variant.chess960)
                    self.assertIs(
                        get_server_variant(variant.uci_variant, variant.chess960), variant
                    )

        with patch("variants.PROD", True):
            self.assertIs(get_playable_variant("fogofwar", False), ServerVariants.FOGOFWAR)
            self.assertTrue(can_rate_start("fogofwar", ""))


if __name__ == "__main__":
    unittest.main(verbosity=2)
