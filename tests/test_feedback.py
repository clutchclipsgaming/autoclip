"""Offline tests for owner feedback steering."""
import datetime, json, os, tempfile, unittest
from unittest import mock

from autoclip import feedback as fb

UTC = datetime.timezone.utc
T0 = datetime.datetime(2027, 1, 2, 3, 0, tzinfo=UTC)


def item(kind, hours):
    return {"fb": kind, "ts": (T0 + datetime.timedelta(hours=hours)).isoformat()}


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.object(fb, "UPLOADS_JSONL", os.path.join(self.tmp.name, "uploads.jsonl"))
        p.start()
        self.addCleanup(p.stop)

    def test_bad_rotates_strategies_one_per_72h(self):
        st = {}
        r1 = fb.apply_feedback([item("bad", 0)], st, T0)
        self.assertEqual(r1[0]["result"], "top_velocity")
        r2 = fb.apply_feedback([item("bad", 24)], st, T0 + datetime.timedelta(hours=24))
        self.assertEqual(r2[0]["result"], "logged_only")
        self.assertIn("already adjusting", r2[0]["note"])
        r3 = fb.apply_feedback([item("bad", 80)], st, T0 + datetime.timedelta(hours=80))
        self.assertEqual(r3[0]["result"], "stronger_hooks")
        r4 = fb.apply_feedback([item("bad", 160)], st, T0 + datetime.timedelta(hours=160))
        self.assertEqual(r4[0]["result"], "scout_share")
        r5 = fb.apply_feedback([item("bad", 240)], st, T0 + datetime.timedelta(hours=240))
        self.assertEqual(r5[0]["result"], "all_slots")
        r6 = fb.apply_feedback([item("bad", 320)], st, T0 + datetime.timedelta(hours=320))
        self.assertEqual(r6[0]["result"], "top_velocity")

    def test_same_feedback_applied_once(self):
        st = {}
        fb.apply_feedback([item("good", 0)], st, T0)
        self.assertEqual(fb.apply_feedback([item("good", 0)], st, T0 + datetime.timedelta(hours=1)), [])
        self.assertEqual(st["active"]["strategy"], "exploit_good")

    def test_stuck_runs_diagnosis(self):
        st = {}
        calls = []
        recs = fb.apply_feedback([item("stuck", 0)], st, T0, stuck_handler=lambda: calls.append(1) or {"cleared": []})
        self.assertEqual(recs[0]["result"], "diagnosis")
        self.assertEqual(len(calls), 1)

    def test_summary_lines(self):
        st = {}
        fb.apply_feedback([item("bad", 0)], st, T0)
        lines = fb.summary_lines(st, T0)
        self.assertIn("Your last feedback", lines["last_feedback"])
        self.assertIn("Trying now", lines["trying_now"])

    def test_missing_secrets_skip(self):
        with mock.patch.dict(os.environ, {"FEEDBACK_URL": "", "FEEDBACK_TOKEN": ""}):
            self.assertEqual(fb.fetch_feedback(), [])

    def test_feedback_never_changes_caps(self):
        src = open(os.path.join(os.path.dirname(__file__), "..", "autoclip", "feedback.py")).read()
        for word in ("MAX_SHORTS_PER_DAY =", "BUDGET =", "blocked.json"):
            self.assertNotIn(word, src)

    def test_apps_script_has_dashboard_and_feedback(self):
        gs = open(os.path.join(os.path.dirname(__file__), "..", "apps-script", "Code.gs"), encoding="utf-8").read()
        for needle in ("function doGet(", "FEEDBACK_TOKEN", "appendDashboard_", "feedbackSetup", "fb=stuck"):
            self.assertIn(needle, gs)


if __name__ == "__main__":
    unittest.main()
