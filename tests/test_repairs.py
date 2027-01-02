import datetime, json, os, tempfile, unittest
from unittest import mock
from autoclip import creator, supervisor as sv, uploadlog, qa

UTC = datetime.timezone.utc

class Err(Exception):
    def __init__(self, status=409):
        super().__init__("HttpError 409 Requested entity already exists")
        self.resp = mock.Mock(status=status)

class Req:
    def __init__(self, value=None, error=None):
        self.value, self.error = value, error
    def execute(self):
        if self.error:
            raise self.error
        return self.value if self.value is not None else {}

class YT:
    def __init__(self, present=False, failures=0, inserted_despite_error=False):
        self.present = present
        self.failures = failures
        self.inserted_despite_error = inserted_despite_error
        self.inserts = 0
    def playlistItems(self):
        return self
    def videos(self):
        return self
    def list(self, **kw):
        if "id" in kw and "playlistId" not in kw:
            return Req({"items": [{"id": kw["id"], "status": {"privacyStatus": "public"}}]})
        return Req({"items": [{"contentDetails": {"videoId": kw.get("videoId")}}] if self.present else []})
    def insert(self, **kw):
        self.inserts += 1
        if self.failures:
            self.failures -= 1
            if self.inserted_despite_error:
                self.present = True
            return Req(error=Err())
        self.present = True
        return Req()

class RepairTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.object(uploadlog, "UPLOADS_JSONL", os.path.join(self.tmp.name, "uploads.jsonl"))
        p.start(); self.addCleanup(p.stop)
        p = mock.patch.object(sv, "UPLOADS_JSONL", uploadlog.UPLOADS_JSONL)
        p.start(); self.addCleanup(p.stop)
        p = mock.patch("time.sleep")
        p.start(); self.addCleanup(p.stop)
        self.now = datetime.datetime(2027, 1, 6, 12, 30, tzinfo=UTC)

    def test_conflict_retries_only_if_missing(self):
        q = creator.Quota(persist=False, now=self.now)
        yt = YT(failures=1)
        with mock.patch.object(creator.time, "sleep"):
            creator.add_to_playlist(yt, "PL", "v", q)
        self.assertEqual(yt.inserts, 2)
        self.assertTrue(yt.present)
        yt2 = YT(failures=1, inserted_despite_error=True)
        creator.add_to_playlist(yt2, "PL", "v", q)
        self.assertEqual(yt2.inserts, 1)

    def test_supervisor_repairs_missing_playlist(self):
        rows = [
            {"video_id": "a", "streamer": "lacy", "uploaded_at": self.now.isoformat(), "privacy": "public"},
            {"video_id": "b", "streamer": "lacy", "uploaded_at": self.now.isoformat(), "privacy": "private"}]
        with open(uploadlog.UPLOADS_JSONL, "w") as f:
            for r in rows:
                f.write(json.dumps(r)+"\n")
        creator._save(creator.state_file("playlists.json"), {"Lacy Best Moments": "PL"})
        yt = YT()
        sup = {}
        with mock.patch.object(creator.Quota, "extras_allowed", return_value=True):
            sv.check_playlists(yt, sv.Report(), sup, True, self.now)
            self.assertEqual(yt.inserts, 0)
            rep = sv.Report()
            sv.check_playlists(yt, rep, sup, False, self.now)
        self.assertEqual(yt.inserts, 1)
        self.assertEqual(sup["playlist_verified"], {"a": "Lacy Best Moments"})

    def test_supervisor_preserves_quota(self):
        with open(uploadlog.UPLOADS_JSONL, "w") as f:
            f.write(json.dumps({"video_id": "a", "streamer": "lacy",
                                "uploaded_at": "2027-01-05T12:30:00+00:00", "privacy": "public"})+"\n")
        creator._save(creator.state_file("playlists.json"), {"Lacy Best Moments": "PL"})
        creator._save(creator.state_file("quota.json"),
                      {"day": creator.quota_day(self.now).date().isoformat(), "used": 2700})
        yt = YT(); rep = sv.Report()
        sv.check_playlists(yt, rep, {}, False, self.now)
        self.assertEqual(yt.inserts, 0)
        self.assertEqual(rep.level, "warning")

    def test_source_ui_rejection(self):
        with mock.patch.object(qa.shutil, "which", return_value=None):
            self.assertFalse(qa.source_ui_text("x", 10)["available"])
