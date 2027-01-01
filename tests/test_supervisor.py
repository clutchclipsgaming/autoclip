"""Offline tests for the self-supervisor."""
import datetime, json, os, tempfile, unittest
from unittest import mock

from autoclip import supervisor as sv

UTC = datetime.timezone.utc
NOW = datetime.datetime(2027, 1, 6, 12, 30, tzinfo=UTC)


class SupervisorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = self.tmp.name
        for name in ("HEALTH", "SUP", "BLOCKED", "INSIGHTS"):
            p = mock.patch.object(sv, name, os.path.join(d, os.path.basename(getattr(sv, name))))
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(sv, "STATE", d)
        p.start()
        self.addCleanup(p.stop)

    def test_classify(self):
        self.assertEqual(sv.classify("Connection reset by peer", "failure"), "transient")
        self.assertEqual(sv.classify("ERROR: unable to download video data", "failure"), "transient")
        self.assertEqual(sv.classify("", "timed_out"), "transient")
        self.assertEqual(sv.classify("invalid_grant: Token has been expired or revoked.", "failure"), "auth")
        self.assertEqual(sv.classify('"reason": "quotaExceeded"', "failure"), "quota")
        self.assertEqual(sv.classify("KeyError: x", "failure"), "other")

    def test_transient_failure_retried_once_per_slot(self):
        runs = [{"id": 1, "conclusion": "failure", "created_at": "2027-01-06T02:05:00Z", "html_url": "u1"}]
        sup = {}
        with mock.patch.object(sv, "recent_runs", return_value=runs), \
             mock.patch.object(sv, "run_log_text", return_value="Read timed out"), \
             mock.patch.object(sv, "dispatch", return_value=True) as disp:
            rep = sv.Report()
            sv.check_runs(rep, sup, "o/r", False, NOW)
            self.assertEqual(disp.call_count, 1)
            rep = sv.Report()
            sv.check_runs(rep, sup, "o/r", False, NOW)
            self.assertEqual(disp.call_count, 1)   # same slot is not retried twice

    def test_dry_run_never_dispatches(self):
        runs = [{"id": 1, "conclusion": "failure", "created_at": "2027-01-06T02:05:00Z", "html_url": "u1"}]
        with mock.patch.object(sv, "recent_runs", return_value=runs), \
             mock.patch.object(sv, "run_log_text", return_value="Read timed out"), \
             mock.patch.object(sv, "dispatch") as disp:
            sv.check_runs(sv.Report(), {}, "o/r", True, NOW)
            disp.assert_not_called()

    def test_quota_reduction_expires(self):
        sup = {}
        rep = sv.Report()
        sv.check_quota(rep, sup, {"quota": True}, NOW)
        self.assertEqual(sup["max_shorts_per_day"], 2)
        sv.check_quota(sv.Report(), sup, None, NOW + datetime.timedelta(days=4))
        self.assertIsNone(sup["max_shorts_per_day"])

    def test_performance_downweights_zero_view_styles(self):
        vids = {}
        for i in range(4):
            vids[f"a{i}"] = {"eligible": True, "age_hours": 80, "views": 0, "style": {"hook_style": "red_accent"},
                             "posted_at": (NOW - datetime.timedelta(hours=80 + i * 24)).isoformat(), "privacy": "public"}
        for i in range(4):
            vids[f"b{i}"] = {"eligible": True, "age_hours": 90, "views": 300, "style": {"hook_style": "top_yellow"},
                             "posted_at": (NOW - datetime.timedelta(hours=90)).isoformat(), "privacy": "public"}
        with open(os.path.join(sv.STATE, "style_stats.json"), "w") as f:
            json.dump({"videos": vids}, f)
        sup = {}
        sv.check_performance(sv.Report(), sup, NOW)
        self.assertEqual(sup["downweight"]["styles"].get("hook_style"), ["red_accent"])

    def test_auth_action_has_steps(self):
        rep = sv.Report()
        sv.auth_action(rep)
        self.assertEqual(rep.level, "action")
        self.assertTrue(rep.actions[0]["steps"])
        self.assertTrue(rep.actions[0]["link"].startswith("https://"))

    def test_broken_upload_dry_run_does_not_change_privacy(self):
        up = os.path.join(self.tmp.name, "uploads.jsonl")
        with open(up, "w") as f:
            f.write(json.dumps({"video_id": "v1", "uploaded_at": NOW.isoformat(), "privacy": "public",
                                "streamer": "lacy", "source": "https://www.twitch.tv/lacy/clip/abc"}) + "\n")
        yt = mock.Mock()
        yt.videos().list().execute.return_value = {"items": [{"id": "v1", "status": {"uploadStatus": "rejected",
                                                                                  "rejectionReason": "claim"}}]}
        rep = sv.Report()
        with mock.patch.object(sv, "UPLOADS_JSONL", up):
            sv.check_uploads(yt, rep, {}, True, NOW)
        yt.videos().update.assert_not_called()
        self.assertTrue(any("would set broken video" in l for l in rep.lines))


if __name__ == "__main__":
    unittest.main()
