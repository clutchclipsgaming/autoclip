import datetime, unittest
from autoclip import campaigns, common, metadata
from autoclip.variants import OPTIONS, apply_variants
from tests.test_styles import segments, style

class CampaignTests(unittest.TestCase):
    def test_captions_for_all_styles_and_streamers(self):
        cfg = common.load_config()
        day = datetime.date(2027, 1, 2)
        for login, name in (("lacy", "Lacy"), ("yourragegaming", "YourRAGE")):
            clip = {"login": login, "display": name, "title": "A surprising moment happened",
                    "url": "https://example.invalid/clip", "views": 10, "duration": 50, "streamer_tags": []}
            outputs = [metadata.make_metadata(clip, segments(), cfg)]
            for ts in OPTIONS["tag_set"]:
                outputs.append(apply_variants(clip, segments(), cfg, style(tag_set=ts)))
            for m in outputs:
                self.assertIn("#" + name, m["description"].split())
                self.assertIn(name + " clip.", m["description"])
                self.assertIn(name, m["tags"])
                before = dict(m)
                campaigns.ensure_campaign_caption(login, m, day)
                self.assertEqual(before, m)
            broken = {"description": "#" + name, "tags": [], "hashtags": []}
            campaigns.ensure_campaign_caption(login, broken, day)
            self.assertIn(name + " clip.", broken["description"])

    def test_closed_and_unknown_campaigns(self):
        self.assertIsNotNone(campaigns.campaign_for("lacy", datetime.date(2027, 1, 21)))
        self.assertIsNone(campaigns.campaign_for("lacy", datetime.date(2027, 1, 22)))
        self.assertIsNone(campaigns.campaign_for("yourragegaming", datetime.date(2027, 1, 23)))
        self.assertIsNone(campaigns.campaign_for("tyr", datetime.date(2027, 1, 2)))

if __name__ == "__main__":
    unittest.main()
