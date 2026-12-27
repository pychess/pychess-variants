import unittest
from pathlib import Path

import test_logger
from aiohttp.test_utils import AioHTTPTestCase
from mongomock_motor import AsyncMongoMockClient
from settings import URI
from variant_authors import VARIANT_AUTHORS, public_variant_authors

from server import make_app

test_logger.init_test_logger()


class VariantAuthorsRegistryTestCase(unittest.TestCase):
    def test_public_authors_have_complete_attribution(self):
        public = public_variant_authors()

        self.assertGreaterEqual(len(public), 10)
        self.assertTrue(all(author.publishable for author in public))
        credited_names = [name for author in VARIANT_AUTHORS for name in author.credited_names]
        self.assertEqual(len(set(credited_names)), len(credited_names))

        root = Path(__file__).resolve().parents[1]
        for author in public:
            self.assertTrue((root / "static" / author.portrait).is_file())
            for variant in author.variants:
                self.assertTrue((root / "static" / "docs" / f"{variant}.md").is_file())

    def test_representative_images_and_hidden_records(self):
        authors = {author.name: author for author in VARIANT_AUTHORS}
        public = public_variant_authors()
        public_names = {author.name for author in public}
        public_credited_names = {name for author in public for name in author.credited_names}

        self.assertIn("V. R. Parton", authors)
        self.assertIn("alice", authors["V. R. Parton"].variants)
        self.assertIn("racingkings", authors["V. R. Parton"].variants)
        self.assertIn("V. R. Parton", public_names)
        self.assertIn("Jean-Louis Cazaux", public_names)
        self.assertIn("Tamiya Katsuya", public_names)
        self.assertIn("Toyota Genryu", public_names)
        self.assertIn("Peter Michaelsen", public_names)
        self.assertIn("Dr Tim Paulden", public_names)
        self.assertIn("S. D. Streetman", public_names)
        self.assertIn("Jens Bæk Nielsen", public_credited_names)
        self.assertIn("Torben Osted", public_credited_names)
        self.assertEqual(
            [author.name for author in public if "fogofwar" in author.variants],
            ["Jens Bæk Nielsen"],
        )
        self.assertIn("David Bronstein", public_names)
        self.assertIn("Reinhard Scharnagl", public_names)
        self.assertTrue(authors["Reinhard Scharnagl"].portrait_license_unknown)
        self.assertFalse(authors["Reinhard Scharnagl"].representative_artwork)
        self.assertFalse(authors["Reinhard Scharnagl"].portrait_license)
        self.assertTrue(authors["V. R. Parton"].representative_artwork)
        self.assertTrue(authors["Jean-Louis Cazaux"].representative_artwork)
        self.assertTrue(authors["Tamiya Katsuya"].representative_artwork)
        self.assertTrue(authors["Toyota Genryu"].representative_artwork)
        self.assertTrue(authors["Peter Michaelsen"].representative_artwork)
        self.assertTrue(authors["Dr Tim Paulden"].representative_artwork)
        self.assertTrue(authors["S. D. Streetman"].representative_artwork)
        self.assertEqual(authors["Jens Bæk Nielsen"].coauthors, ("Torben Osted",))
        self.assertEqual(
            authors["Jens Bæk Nielsen"].display_name,
            "Jens Bæk Nielsen & Torben Osted",
        )
        self.assertTrue(authors["Jens Bæk Nielsen"].representative_artwork)
        self.assertFalse(authors["David Bronstein"].representative_artwork)
        self.assertIn("Couch Tomato", authors)
        self.assertIn("yokai", authors["Couch Tomato"].variants)
        self.assertNotIn("Couch Tomato", public_names)


class VariantAuthorsPageTestCase(AioHTTPTestCase):
    async def get_application(self):
        return make_app(db_client=AsyncMongoMockClient(tz_aware=True))

    async def tearDownAsync(self):
        await self.client.close()

    async def test_authors_page_lists_publishable_authors_and_variant_links(self):
        response = await self.client.request("GET", "/authors")

        self.assertEqual(response.status, 200)
        text = await response.text()
        self.assertIn("Chess variant authors", text)
        self.assertIn("José Raúl Capablanca", text)
        self.assertIn("Madoka Kitao", text)
        self.assertIn('/variants/capablanca"', text)
        self.assertIn('/variants/dobutsu"', text)
        self.assertIn("V. R. Parton", text)
        self.assertIn("Jean-Louis Cazaux", text)
        self.assertIn("Tamiya Katsuya", text)
        self.assertIn("Toyota Genryu", text)
        self.assertIn("Peter Michaelsen", text)
        self.assertIn("Ralph Betza", text)
        self.assertIn('/variants/cwda"', text)
        self.assertIn("images/variant-authors/ralph-betza.png", text)
        self.assertIn("Fairy-Stockfish variant on PyChess", text)
        self.assertIn('href="https://en.wikipedia.org/wiki/Ralph_Betza"', text)
        self.assertIn('href="https://en.wikipedia.org/wiki/Betza%27s_funny_notation"', text)
        self.assertIn("Dr Tim Paulden", text)
        self.assertIn("S. D. Streetman", text)
        self.assertIn("Jens Bæk Nielsen", text)
        self.assertIn("Torben Osted", text)
        self.assertIn("Jens Bæk Nielsen &amp; Torben Osted", text)
        self.assertEqual(
            text.count(f'<a class="button" href="{URI}/variants/fogofwar"'),
            1,
        )
        self.assertIn("Chess variant authors</p>", text)
        self.assertIn("David Bronstein", text)
        self.assertIn('/variants/alice"', text)
        self.assertIn('/variants/racingkings"', text)
        self.assertIn('/variants/shako"', text)
        self.assertIn('/variants/kyotoshogi"', text)
        self.assertIn('/variants/torishogi"', text)
        self.assertIn('/variants/cannonshogi"', text)
        self.assertIn('/variants/duck"', text)
        self.assertIn('/variants/spartan"', text)
        self.assertIn('/variants/fogofwar"', text)
        self.assertIn('/variants/placement"', text)
        self.assertIn('data-view="authors"', text)
