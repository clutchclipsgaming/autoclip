"""Offline tests for creator-level automation (comments, playlists, slots, quota, scout, captions)."""
import datetime, json, os, random, tempfile, unittest
from unittest import mock

from autoclip import creator, uploadlog
from autoclip.compilation import rough_caption

UTC = datetime.timezone.utc


class FakeReq:
    def __init__(self, fn):
        self.fn = fn

    def execute(self):
        return self.fn()


class FakeYT:
    def __init__(self, playlists=()):
        self.playlists_ = [{"id": f"PL{i}", "snippet": {"title": t}} for i, t in enumerate(playlists)]
        self.created, self.added, self.comments = [], [], []

    def commentThreads(self):
        yt = self
        class C:
            def insert(self, part, body):
                yt.comments.append(body)
                return FakeReq(lambda: {"id": "c1"})
        return C()

    def playlists(self):
        yt = self
        class P:
            def list(self, **kw):
                return FakeReq(lambda: {"items": list(yt.playlists_)})

            def insert(self, part, body):
                def go():
                    pid = f"NEW{len(yt.created)}"
                    yt.created.append(body["snippet"]["title"])
                    yt.playlists_.append({"id": pid, "snippet": {"title": body["snippet"]["title"]}})
                    return {"id": pid}
                return FakeReq(go)
        return P()

    def playlistItems(self):
        yt = self
        class I:
            def insert(self, part, body):
                yt.added.append((body["snippet"]["playlistId"], body["snippet"]["resourceId"]["videoId"]))
                return FakeReq(lambda: {})
        return I()


class CreatorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.object(uploadlog, "UPLOADS_JSONL", os.path.join(self.tmp.name, "uploads.jsonl"))
        p.start()
        self.addCleanup(p.stop)

    def test_comment_and_playlist_once_and_idempotent(self):
        yt = FakeYT(playlists=["Lacy Best Moments"])
        q = creator.Quota(persist=True, now=datetime.datetime(2027, 1, 5, 1, tzinfo=UTC))
        r = creator.after_upload(yt, "vid1", "UC1", "lacy", "Lacy", q, rng=random.Random(1))
        self.assertIn("comment", r)
        self.assertEqual(r["playlist"], "Lacy Best Moments")
        self.assertEqual(yt.comments[0]["snippet"]["videoId"], "vid1")
        self.assertEqual(yt.added, [("PL0", "vid1")])
        r2 = creator.after_upload(yt, "vid2", "UC1", "newguy", "NewGuy", q, rng=random.Random(2))
        self.assertEqual(r2["playlist"], "NewGuy Best Moments")
        self.assertEqual(yt.created, ["NewGuy Best Moments"])
        creator.after_upload(yt, "vid3", "UC1", "newguy", "NewGuy", q, long=True)
        self.assertEqual(yt.created, ["NewGuy Best Moments", "Weekly Top Moments"])
        self.assertEqual(len(yt.added), 3)

    def test_extras_dropped_before_uploads_when_budget_tight(self):
        yt = FakeYT()
        q = creator.Quota(persist=True, now=datetime.datetime(2027, 1, 5, 1, tzinfo=UTC))
        q.used = 8960
        r = creator.after_upload(yt, "vid1", "UC1", "lacy", "Lacy", q)
        self.assertEqual(r, {"playlist_target": "Lacy Best Moments"})
        self.assertEqual(yt.comments, [])
        self.assertTrue(q.upload_allowed(datetime.datetime(2027, 1, 5, 1, tzinfo=UTC)) is False or q.used + 1600 <= 9000)

    def test_comment_failure_never_raises(self):
        yt = FakeYT()
        yt.commentThreads = mock.Mock(side_effect=RuntimeError("comments disabled"))
        q = creator.Quota(persist=False)
        r = creator.after_upload(yt, "v", "UC1", "lacy", "Lacy", q)
        self.assertNotIn("comment", r)

    def test_cta_varies(self):
        rng = random.Random(3)
        seen = {creator.pick_cta(rng) for _ in range(40)}
        self.assertGreater(len(seen), 3)
        prev = creator.COMMENT_CTAS[0]
        self.assertNotEqual(creator.pick_cta(random.Random(0), previous=prev), None)

    def test_slot_decisions(self):
        self.assertEqual(creator.slot_of(schedule="0 6 * * *"), 6)
        self.assertEqual(creator.best_slots({}), [0, 2])
        scores = {0: {"count": 4, "avg_views_per_day": 10}, 2: {"count": 4, "avg_views_per_day": 20},
                  6: {"count": 3, "avg_views_per_day": 50}, 10: {"count": 3, "avg_views_per_day": 40}}
        self.assertEqual(creator.best_slots(scores), [6, 10])
        self.assertEqual(creator.slot_decision(0, scores, 0)[0], 0)
        self.assertEqual(creator.slot_decision(6, scores, 0)[0], 2)
        self.assertEqual(creator.slot_decision(6, scores, 3)[0], 1)
        self.assertEqual(creator.slot_decision(10, scores, 4)[0], 0)
        # default: 06 catch-up only if later chosen slots remain? 02 is chosen and later than... none later than 10
        self.assertEqual(creator.slot_decision(6, {}, 2)[0], 2)   # chosen slots 0,2 already passed -> catch up
        self.assertEqual(creator.slot_decision(6, {}, 4)[0], 0)

    def test_velocity_prefers_rising_clips(self):
        now = datetime.datetime(2027, 1, 5, 12, tzinfo=UTC)
        ts = now.timestamp()
        cands = [
            {"login": "lacy", "views": 1000, "timestamp": ts - 40 * 3600, "weak_title": False, "preferred": True},
            {"login": "lacy", "views": 800, "timestamp": ts - 2 * 3600, "weak_title": False, "preferred": True},
        ]
        creator.add_velocity(cands, now)
        self.assertEqual(cands[0]["views"], 800)
        v = creator.clip_velocity([{"views": 300, "timestamp": ts - 3 * 3600}], now)
        self.assertEqual(v, 100.0)

    def test_rough_captions(self):
        self.assertTrue(rough_caption("Swear How? got a crack on the"))
        self.assertTrue(rough_caption("Plan you guys know Ron is about"))
        self.assertFalse(rough_caption("Lacy gets attacked"))

    def test_insights_line(self):
        line = creator.write_insights({"features": {"title_template": {"a": {"score": 1}, "b": {"score": 2}}}},
                                      {}, [{"display": "Jynxzi", "velocity": 120}], persist=False)
        self.assertTrue(line.startswith("What the bot learned this week:"))
        self.assertIn("best title style: b", line)
        self.assertIn("Jynxzi", line)

    def test_workflow_slots(self):
        y = open(os.path.join(os.path.dirname(__file__), "..", ".github", "workflows", "autoclip.yml")).read()
        for c in ("0 0 * * *", "0 2 * * *", "0 6 * * *", "0 10 * * *", "SCHEDULE_CRON"):
            self.assertIn(c, y)


if __name__ == "__main__":
    unittest.main()
