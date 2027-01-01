"""Offline checks for the published index and small in-memory exports."""
import io
import json
import unittest
import zlib
from contextlib import redirect_stdout

from tools import research


ROOT = "https://github.com/kuzkicom/worlddata/issues/"
REVISIONS = {
    "1": (455, "035cfe8dcf82372fb0dc6993d4665b8001b9839d3acb32e0905ce830e7fac40e"),
    "2": (17, "253effbd97dc37d652e4a3051837e5af8da862ef33485a2693e142ca2b177b20"),
}


class PublishedIndex(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = json.loads(zlib.decompress(research.INDEX.read_bytes()).decode("utf-8"))

    def test_complete_revisions_and_metadata_only(self):
        self.assertEqual(set(self.index), {"1", "2"})
        for number, count in enumerate(research.COUNTS, 1):
            self.assertGreaterEqual(count, (8404, 380)[number - 1])
            source = self.index[str(number)]
            self.assertEqual(set(source), {"post_count", "revision_sha256", "items"})
            self.assertEqual((source["post_count"], source["revision_sha256"]), REVISIONS[str(number)])
            items = source["items"]
            self.assertEqual([row["id"] for row in items], list(range(1, count + 1)))
            keys = {"id", "title", "url", "updated_at"}
            if number == 2:
                keys.update(("endpoint_host", "license_url", "claimed_tier"))
            for row in items:
                self.assertEqual(set(row), keys)
                self.assertTrue(row["title"].isprintable() and 0 < len(row["title"]) <= 200)
                self.assertRegex(
                    row["url"],
                    rf"^https://github\.com/kuzkicom/worlddata/issues/{number}(#issuecomment-\d+)?$",
                )
                if number == 2:
                    self.assertIn(row["claimed_tier"], research.TIERS)
                    self.assertRegex(row["endpoint_host"], r"^[a-z0-9.-]+$")
                    self.assertRegex(row["license_url"], r"^https?://\S+$")

    def test_provenance_and_claims(self):
        concepts, feeds = self.index["1"]["items"], self.index["2"]["items"]
        self.assertEqual(concepts[36]["url"], ROOT + "1")
        self.assertEqual(concepts[143]["url"], ROOT + "1#issuecomment-8136465345")
        self.assertEqual(concepts[401]["url"], ROOT + "1#issuecomment-8140608226")
        self.assertEqual(concepts[8403]["url"], ROOT + "1#issuecomment-8248602872")
        self.assertEqual(feeds[71]["endpoint_host"], "data-api.ecb.europa.eu")
        self.assertEqual(feeds[73]["license_url"], "https://fiscaldata.treasury.gov/api-documentation/")
        self.assertEqual(feeds[379]["url"], ROOT + "2#issuecomment-8204217234")
        for ordinal in (72, 74):
            self.assertEqual(feeds[ordinal - 1]["url"], ROOT + "2#issuecomment-8181767021")
            self.assertEqual(feeds[ordinal - 1]["claimed_tier"], "open")
        for ordinal in (23, 125, 145, 148, 155):
            self.assertEqual(feeds[ordinal - 1]["claimed_tier"], "unclear")
        self.assertEqual(feeds[136]["claimed_tier"], "mixed")

    def test_search(self):
        concept, feed = research.search(self.index, "EURO_EXCHANGE")
        self.assertEqual((concept["issue"], concept["id"], concept["related_channel"]),
                         (1, 1319, "euro_exchange"))
        self.assertEqual((feed["issue"], feed["id"], feed["matching_feed_channel"]),
                         (2, 72, "euro_exchange"))
        self.assertEqual([r["id"] for r in research.search(self.index, "tax_receipts")], [41, 402])
        self.assertFalse(list(research.search(self.index, issue=1, tier="open")))
        output = io.StringIO()
        with redirect_stdout(output):
            status = research.main(["search", "ECB", "--issue", "2", "--id", "72", "--tier", "open"])
        self.assertEqual(status, 0)
        self.assertEqual(json.loads(output.getvalue()), feed)

    def test_channel_hints_resolve_and_are_searchable(self):
        related = "related_channel"
        matching = "matching_feed_channel"
        expected = {
            "cultural_work": [(1, 37, related)],
            "tax_receipts": [(1, 41, related), (1, 402, related)],
            "material_cycles": [(1, 47, related)],
            "income_finance": [(1, 89, related)],
            "ocean_heat": [(1, 127, related)],
            "fiscal_balance": [(1, 144, related)],
            "income_shares": [(1, 162, related), (1, 269, related)],
            "renewable_shares": [(1, 180, related)],
            "age_dependency": [(1, 197, related), (1, 1674, related)],
            "international_tourism": [(1, 200, related), (1, 492, related)],
            "consumer_prices": [(1, 291, related)],
            "price_levels": [(1, 310, related), (1, 457, related)],
            "grid_week": [(1, 470, related), (2, 59, matching)],
            "gender_parity": [(1, 635, related)],
            "reef_heat": [(1, 1356, related), (2, 49, related)],
            "seismology": [(1, 1903, related), (2, 38, matching)],
            "air_quality": [(1, 1983, related)],
            "potomac_gauges": [(2, 39, matching)],
            "euro_exchange": [(1, 1319, related), (2, 72, matching)],
            "treasury_debt": [(2, 74, matching)],
            "daylight": [(2, 93, matching)],
            "river_gauge": [(2, 154, matching)],
        }
        for channel, references in expected.items():
            with self.subTest(channel=channel):
                hits = [
                    (row["issue"], row["id"], field)
                    for row in research.search(self.index, channel)
                    for field in (related, matching)
                    if row.get(field) == channel
                ]
                self.assertEqual(hits, references)

        seen = set()
        for hints in research.CHANNEL_HINTS.values():
            for (issue, ordinal), channel in hints.items():
                self.assertIn(channel, expected)
                self.assertNotIn((issue, ordinal), seen)
                seen.add((issue, ordinal))
                items = self.index[str(issue)]["items"]
                self.assertTrue(1 <= ordinal <= len(items))


def post(issue, body, fragment=""):
    return {
        "url": ROOT + str(issue) + fragment,
        "created_at": "2026-12-28T12:00:00Z",
        "updated_at": "2026-12-29T12:00:00Z",
        "body": body,
    }


FEED = """**#1 Montréal**
- Endpoint/docs: https://example.org/omit-this?sample=1
- License: **omit-this** - https://example.org/terms
- Tier: mixed: `open` for some sources
"""


class SyntheticExports(unittest.TestCase):
    def test_summary_and_edits_affect_revision_only(self):
        issue = post(2, FEED + "### **#1 repeated**\n1. **#1 repeated**")
        comment = post(2, "Summary pick **#1 omit-this**", "#issuecomment-123")
        source = research.extract(2, [issue, comment], 1)
        self.assertNotIn("omit-this", json.dumps(source))
        self.assertEqual(source["items"][0]["title"], "Montréal")
        self.assertEqual(source["items"][0]["claimed_tier"], "mixed")
        for change in ({"body": "new summary"}, {"updated_at": "2026-12-30T12:00:00Z"}):
            edited = research.extract(2, [issue, {**comment, **change}], 1)
            self.assertEqual(source["items"], edited["items"])
            self.assertNotEqual(source["revision_sha256"], edited["revision_sha256"])

    def test_feed_boundaries_and_tiers(self):
        second = FEED.replace("#1", "#2").replace("mixed: `open` for some sources", "`open`")
        rows = research.extract(2, [post(2, FEED + second)], 2)["items"]
        self.assertEqual([r["claimed_tier"] for r in rows], ["mixed", "open"])
        for label in ("unknown", "unclear - open?", "`open` (metadata only)", "open | mixed"):
            self.assertEqual(research.claimed_tier(label), "unclear")
        for body in (FEED + "- Tier: open", FEED.split("- Tier:")[0] + second,
                     FEED.replace("https://example.org/", "file://example.org/")):
            with self.assertRaises(ValueError):
                research.extract(2, [post(2, body)], 2 if "#2" in body else 1)

    def test_numbering_and_count_guards(self):
        first = post(1, "1. **First**")
        for n in ("0", "1", "3", "02"):
            with self.assertRaises(ValueError):
                research.extract(1, [first, post(1, f"{n}. **Next**", "#issuecomment-1")], 2)
        with self.assertRaises(ValueError):
            research.extract(1, [first], 2)
        with self.assertRaises(ValueError):
            research.extract(2, [post(2, FEED + FEED)], 2)
        for counts in ((8403, 380), (8404, 379)):
            with self.assertRaises(ValueError):
                research.build(research.INDEX.parent, counts)

    def test_bad_posts(self):
        first = post(1, "1. **First**")
        comment = post(1, "Summary", "#issuecomment-7")
        for posts in (None, [], [None], [first, comment, comment], [dict(first, body=None)],
                      [dict(first, updated_at="yesterday")], [dict(first, url=ROOT + "2")],
                      [dict(first, url=ROOT + "1#issuecomment-5")], [post(1, "1. **   **")]):
            with self.assertRaises(ValueError):
                research.extract(1, posts, 1)


if __name__ == "__main__":
    unittest.main()
