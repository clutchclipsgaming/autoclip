"""Offline tests for the weekly long-form compilation."""
import json, os, tempfile, unittest
from unittest import mock

from autoclip import compilation as comp, learning


def clip(slug, login="lacy", views=100, dur=40):
    return {"slug": slug, "login": login, "views": views, "duration": dur, "title": "a descriptive clip title",
            "display": "Lacy" if login == "lacy" else "YourRAGE", "url": f"https://www.twitch.tv/{login}/clip/{slug}"}


class CompilationTests(unittest.TestCase):
    def test_ranking_prefers_own_shorts_then_twitch_views(self):
        clips = [clip("a", views=9000), clip("b", views=500), clip("c", views=20000), clip("old", views=50000)]
        ranked = comp.rank_candidates(clips, {"b": 300, "a": 50}, compiled={"old"})
        self.assertEqual([c["slug"] for c in ranked], ["b", "a", "c", "old"])

    def test_streamer_mix_keeps_lacy_majority(self):
        ranked = [clip("a"), clip("b", "yourragegaming")]
        t = comp.streamer_targets(ranked, comp.DEFAULTS, 15)
        self.assertGreaterEqual(t["lacy"], 8)
        self.assertEqual(t["lacy"] + t["yourragegaming"], 15)

    def test_countdown_ends_with_best(self):
        chosen = [dict(clip("x", views=10)), dict(clip("y", views=999)), dict(clip("z", views=5), own_views=400)]
        order = comp.countdown_order(chosen)
        self.assertEqual(order[-1]["slug"], "z")
        self.assertEqual([c["slug"] for c in order[:2]], ["x", "y"])

    def test_metadata_has_chapters_credits_and_hashtags(self):
        ordered = [dict(clip("a"), context="Big play", use_dur=30),
                   dict(clip("b", "yourragegaming"), context="Wow", use_dur=30)]
        timeline = [("Intro", 0.0), ("#2 Big play (Lacy)", 4.0), ("#1 Wow (YourRAGE)", 40.0), ("Subscribe", 75.0)]
        m = comp.make_compilation_metadata(ordered, timeline)
        self.assertLessEqual(len(m["title"]), 100)
        self.assertTrue(m["description"].startswith("The top 2"))
        self.assertIn("0:00 Intro", m["description"])
        self.assertIn("0:40 #1 Wow", m["description"])
        self.assertIn("https://www.twitch.tv/lacy", m["description"])
        self.assertIn("#Lacy", m["description"])
        self.assertIn("#YourRAGE", m["description"])
        self.assertNotIn("<", m["description"])

    def test_titles_vary_by_week(self):
        import datetime
        ordered = [dict(clip("a"), context="c")]
        titles = {comp.make_compilation_metadata(ordered, [("Intro", 0)],
                  datetime.datetime(2027, 1, 3, tzinfo=datetime.timezone.utc) + datetime.timedelta(weeks=i))["title"]
                  for i in range(6)}
        self.assertGreaterEqual(len(titles), 4)

    def test_caption_ass_has_rank_context_and_speech(self):
        c = dict(clip("a"), context="Big play", segments=[{"words": [
            {"start": 0.5, "end": 0.9, "word": "hello"}, {"start": 1.0, "end": 1.4, "word": "world"}]}])
        text, n = comp.clip_ass(c, 3, 10.0)
        self.assertEqual(n, 2)
        self.assertIn("#3", text)
        self.assertIn("Big play", text)
        self.assertIn("HELLO WORLD", text)
        self.assertIn("PlayResX: 1920", text)

    def test_learning_ignores_long_records(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "uploads.jsonl")
            with open(p, "w") as f:
                f.write(json.dumps({"video_id": "short1", "youtube": "https://youtube.com/shorts/short1"}) + "\n")
                f.write(json.dumps({"type": "long", "video_id": "long1", "campaign": "-"}) + "\n")
            with mock.patch.object(learning.uploadlog, "UPLOADS_JSONL", p):
                ids = [r["video_id"] for r in learning.read_uploads()]
        self.assertEqual(ids, ["short1"])

    def test_long_record_does_not_trigger_submission_alert(self):
        # Apps Script only alerts when "campaign" is an object; compilations store a plain label.
        rec = {"type": "long", "campaign": "-"}
        self.assertNotIsInstance(rec["campaign"], dict)
        gs = open(os.path.join(os.path.dirname(__file__), "..", "apps-script", "Code.gs"), encoding="utf-8").read()
        self.assertIn("typeof r.campaign !== 'object'", gs)

    def test_workflow_has_weekly_compilation(self):
        y = open(os.path.join(os.path.dirname(__file__), "..", ".github", "workflows", "autoclip.yml")).read()
        self.assertIn("0 3 * * 0", y)
        self.assertIn("compilation", y)
        self.assertIn("python -m autoclip.compilation --dry-run", y)


if __name__ == "__main__":
    unittest.main()
