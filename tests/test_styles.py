"""Offline tests: YouTube API, downloads, transcription and rendering in pipeline tests are mocked."""
import pathlib
import contextlib, datetime, io, json, os, random, sys, tempfile, unittest
from collections import Counter
from unittest import mock

from autoclip import common, learning, run, uploadlog, youtube
from autoclip.styled_ass import build_styled_ass
from autoclip.variants import (OPTIONS, CORE, LENGTHS, apply_variants, choose_cut, combo_id,
                               feasible_lengths, generate_hook, slice_segments)

NOW = datetime.datetime(2027, 1, 2, 12, 0, tzinfo=datetime.timezone.utc)


class Req:
    def __init__(self, fn):
        self.fn = fn

    def execute(self):
        return self.fn()


class FakeYouTube:
    def __init__(self, views=None, private=(), fail=False):
        self.views = dict(views or {})
        self.private = set(private)
        self.fail = fail
        self.calls = []

    def videos(self):
        return self

    def list(self, **kw):
        self.calls.append(kw)

        def execute():
            if self.fail:
                raise RuntimeError("mock API failure")
            ids = kw["id"].split(",")
            return {"items": [
                {"id": i, "statistics": {"viewCount": str(self.views[i]), "likeCount": "2", "commentCount": "1"},
                 "status": {"privacyStatus": "private" if i in self.private else "public"}}
                for i in ids if i in self.views]}
        return Req(execute)


def segments():
    lines = [
        "I want to win this tournament.",
        "Could you really pay 500 dollars?",
        "Bro that was absolutely crazy!",
        "Nobody expected the secret plan.",
        "We should try another strategy.",
        "Then everybody started laughing loudly.",
        "This game keeps getting weirder.",
        "I will not hold your hand.",
        "Let us finish the final round.",
        "That was a terrible decision.",
    ]
    out, t = [], 0.2
    for rep in range(2):
        for line in lines:
            ws = []
            for w in line.split():
                ws.append({"start": round(t, 2), "end": round(t + 0.35, 2), "word": w, "p": 0.95})
                t += 0.45
            out.append({"start": ws[0]["start"], "end": ws[-1]["end"], "text": line, "words": ws})
    return out


def style(**kw):
    d = {k: v[0] for k, v in OPTIONS.items()}
    d.update(kw)
    d["combo"] = combo_id(d)
    return d


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        os.makedirs(os.path.join(self.root, "state"))
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(self.stack.close)
        self.cfg = common.load_config()
        self.stack.enter_context(mock.patch.object(learning, "ROOT", self.root))
        self.stack.enter_context(mock.patch.object(uploadlog, "UPLOADS_JSONL", os.path.join(self.root, "state", "uploads.jsonl")))
        for mod in (common, run):
            if hasattr(mod, "STATE_PATH"):
                self.stack.enter_context(mock.patch.object(mod, "STATE_PATH", os.path.join(self.root, "state", "posted.json")))
        self.stack.enter_context(mock.patch.object(common, "LOG_PATH", os.path.join(self.root, "state", "log.md")))
        self.stack.enter_context(contextlib.redirect_stdout(io.StringIO()))

    def add_upload(self, vid, views_style=None, streamer="lacy", hours=24, now=NOW):
        rec = {"posted_at": (now - datetime.timedelta(hours=hours)).isoformat(), "streamer": streamer,
               "youtube": "https://youtube.com/shorts/" + vid, "title": "test", "privacy": "public"}
        if views_style:
            rec["style"] = views_style
        uploadlog.append_upload_record(rec)
        return rec


class VariantTests(Base):
    def test_all_hooks_titles_and_tags(self):
        clip = {"login": "lacy", "display": "Lacy", "title": "Lacy tries a tournament", 
                "url": "https://www.twitch.tv/lacy/clip/x", "views": 10, "duration": 50, "streamer_tags": ["lacy"]}
        hooks = {}
        for ht in OPTIONS["hook_type"]:
            hooks[ht], origin = generate_hook(ht, clip, segments())
            self.assertTrue(hooks[ht])
            self.assertEqual(origin, "transcript")
        self.assertNotIn("WAIT FOR IT", hooks["wait_for_it"])
        self.assertIn("LACY SAID", hooks["wait_for_it"])
        self.assertTrue(hooks["question"].endswith("?"))
        self.assertTrue(hooks["quote"].startswith('"'))
        self.assertRegex(hooks["stakes"].lower(), r"500|tournament|win")
        titles, tagsets = set(), set()
        for i, tt in enumerate(OPTIONS["title_template"]):
            m = apply_variants(clip, segments(), self.cfg, style(title_template=tt, tag_set=OPTIONS["tag_set"][i]))
            self.assertIn("lacy", m["title"].lower())
            self.assertIn("#shorts", m["title"])
            self.assertLessEqual(len(m["title"]), 100)
            self.assertIn("#Lacy", m["description"])
            self.assertIn("#shorts", m["description"])
            self.assertIn("Credit:", m["description"])
            titles.add(m["title"]); tagsets.add(tuple(m["tags"]))
        self.assertGreaterEqual(len(titles), 3)
        self.assertEqual(len(tagsets), 4)

    def test_weak_title_and_empty_transcript(self):
        clip = {"login": "newstreamer", "display": "NewStreamer", "title": "lmao",
                "url": "https://example.invalid", "views": 1, "duration": 20}
        for tt in OPTIONS["title_template"]:
            m = apply_variants(clip, [{"start": 0, "end": 2, "text": "", "words": []}], self.cfg, style(title_template=tt))
            self.assertIn("NewStreamer", m["title"])
            self.assertTrue(m["title"].endswith("#shorts"))
        m = apply_variants(clip, segments(), self.cfg, style())
        self.assertIn("NewStreamer", m["title"])

    def test_length_cuts(self):
        for d in (10, 12, 16, 20, 27, 35, 49, 58, 60):
            for b in feasible_lengths(d):
                st, en = choose_cut(d, segments(), b)
                lo, hi = LENGTHS[b]
                self.assertGreaterEqual(en - st, lo - 0.01, (d, b, st, en))
                self.assertLessEqual(en - st, hi + 0.01, (d, b, st, en))
                self.assertGreaterEqual(st, 0)
                self.assertLessEqual(en, d + 0.01)
        self.assertEqual(feasible_lengths(10), [])

    def test_every_visual_variant_keeps_credit(self):
        words = [w for s in segments()[:2] for w in s["words"]]
        seen = set()
        for hs in OPTIONS["hook_style"]:
            for cs in OPTIONS["caption_style"]:
                ass = build_styled_ass(words, 10, "FIRST LINE|SECOND LINE", "@Lacy", 2.2, 1380, 300,
                                       style(hook_style=hs, caption_style=cs))
                self.assertIn("@Lacy", ass)
                self.assertIn("FIRST LINE", ass)
                seen.add(ass)
        self.assertEqual(len(seen), 12)


class LearningTests(Base):
    def test_zero_history_uniform(self):
        yt = FakeYouTube()
        stats = learning.refresh(yt, self.cfg, state={"used": {}}, persist=True, now=NOW)
        self.assertEqual(yt.calls, [])
        self.assertEqual(stats["features"]["hook_type"], {})
        counts = Counter()
        sel = learning.Selector(stats, [], self.cfg, random.Random(1))
        for _ in range(2000):
            c = sel.pick()
            self.assertEqual(c["selection"], "random")
            counts[c["hook_style"]] += 1
        for v in OPTIONS["hook_style"]:
            self.assertGreater(counts[v], 400)
            self.assertLess(counts[v], 600)

    def test_fetch_normalise_persist_and_manual_history(self):
        good = style(hook_type="question", hook_style="white_box")
        bad = style(hook_type="quote", hook_style="red_accent")
        self.add_upload("good", good, "lacy", hours=24)
        self.add_upload("same_rate", bad, "yourragegaming", hours=48)
        self.add_upload("private", bad, "lacy", hours=24)
        self.add_upload("new", bad, "lacy", hours=1)
        manual = {"used": {"m": {"status": "posted", "streamer": "Lacy", "posted_at": (NOW-datetime.timedelta(hours=24)).isoformat(),
                                  "youtube": "https://youtube.com/shorts/oaIgMgQJz-0"}}}
        yt = FakeYouTube({"good": 400, "same_rate": 100, "private": 0, "new": 9000, "oaIgMgQJz-0": 200}, private=["private"])
        stats = learning.refresh(yt, self.cfg, state=manual, persist=True, now=NOW)
        self.assertEqual(len(yt.calls), 1)
        self.assertIn("statistics", yt.calls[0]["part"])
        self.assertEqual(stats["videos"]["good"]["score"], 400)
        self.assertEqual(stats["videos"]["same_rate"]["score"], 50)
        self.assertFalse(stats["videos"]["private"]["eligible"])
        self.assertFalse(stats["videos"]["new"]["eligible"])
        self.assertEqual(stats["videos"]["oaIgMgQJz-0"]["style"]["hook_style"], "top_yellow")
        self.assertGreater(stats["features"]["hook_type"]["question"]["score"],
                           stats["features"]["hook_type"]["quote"]["score"])
        self.assertEqual(learning.load_stats(), stats)
        self.assertEqual(stats["streamers"]["lacy"]["avg_views"], 300)

        # API failure keeps the previous persisted statistics.
        failed = learning.refresh(FakeYouTube(fail=True), self.cfg, state=manual, persist=True, now=NOW)
        self.assertEqual(failed, stats)
        # Dry-run mode writes nothing.
        os.remove(learning.stats_path())
        learning.refresh(yt, self.cfg, state=manual, persist=False, now=NOW)
        self.assertFalse(os.path.exists(learning.stats_path()))

    def test_batches_of_fifty(self):
        yt = FakeYouTube({f"v{i}": i for i in range(101)})
        got = learning.fetch_statistics(yt, [f"v{i}" for i in range(101)])
        self.assertEqual(len(got), 101)
        self.assertEqual([len(c["id"].split(",")) for c in yt.calls], [50, 50, 1])

    def test_exploit_explore_and_combo_cap(self):
        good = style(hook_type="question", hook_style="white_box", caption_style="two_line_subtitle", length="20-35")
        bad = style(hook_type="quote", hook_style="red_accent", caption_style="word_pop", length="12-20")
        history = []
        self.add_upload("good", good)
        self.add_upload("bad", bad)
        stats = learning.refresh(FakeYouTube({"good": 2000, "bad": 10}), self.cfg, state={"used": {}}, now=NOW)
        independent = learning.Selector(stats, [], self.cfg, random.Random(4))
        modes, chosen = Counter(), Counter()
        for _ in range(1500):
            c = independent.pick()
            modes[c["selection"]] += 1
            chosen[c["hook_type"]] += 1
        self.assertTrue(0.65 <= modes["exploit"] / 1500 <= 0.75, modes)
        self.assertGreater(chosen["question"], chosen["quote"] * 2)

        sel = learning.Selector(stats, history, self.cfg, random.Random(5))
        all_styles = []
        for i in range(120):
            if i % 3 == 0:
                sel.run_used.clear()
            c = sel.pick()
            sel.record(c)
            all_styles.append(c)
            window = all_styles[-20:]
            count = Counter(combo_id(x) for x in window)[combo_id(c)]
            self.assertLessEqual(count, 6)
            if len(window) >= 4:
                self.assertLessEqual(count, max(1, int(0.3 * len(window) + 1e-9)))
        self.assertGreater(len(set(combo_id(x) for x in all_styles)), 10)

    def test_streamer_mix_and_new_streamers(self):
        initial = learning.streamer_weights(self.cfg, {})
        self.assertGreater(initial["lacy"], initial["yourragegaming"])
        self.assertGreater(initial["lacy"], 0.5)
        stats = {"streamers": {
            "lacy": {"count": 5, "avg_views": 100, "avg_views_per_day": 100},
            "yourragegaming": {"count": 5, "avg_views": 50, "avg_views_per_day": 50}}}
        base = learning.streamer_weights(self.cfg, stats)
        stats["streamers"]["yourragegaming"] = {"count": 5, "avg_views": 300, "avg_views_per_day": 300}
        changed = learning.streamer_weights(self.cfg, stats)
        self.assertGreater(changed["yourragegaming"], base["yourragegaming"])
        self.assertGreaterEqual(changed["lacy"], 0.549)

        self.cfg["streamers"].append({"login": "another", "display": "Another"})
        w = learning.streamer_weights(self.cfg, stats)
        self.assertIn("another", w)
        self.assertAlmostEqual(sum(w.values()), 1, places=2)
        self.cfg["streamers"][-1]["enabled"] = False
        self.assertNotIn("another", learning.streamer_weights(self.cfg, stats))

        candidates = [{"login": s, "slug": f"{s}{i}"} for i in range(30) for s in ("lacy", "yourragegaming")]
        results, out = [], []
        it = learning.StreamerQueue(candidates, initial).iter(results)
        for _ in range(20):
            c = next(it)
            out.append(c["login"])
            results.append({"source": c})
        self.assertGreater(out.count("lacy"), out.count("yourragegaming"))
        self.assertGreater(out.count("yourragegaming"), 0)


class PipelineTests(Base):
    def setUp(self):
        super().setUp()
        self.yt = FakeYouTube({"old": 123})
        now = common.utcnow()
        self.add_upload("old", style(), now=now, hours=24)
        self.clips = []
        for i in range(4):
            for login, display in (("lacy", "Lacy"), ("yourragegaming", "YourRAGE")):
                self.clips.append({"slug": f"{login}{i}", "login": login, "display": display,
                                   "title": f"{display} tournament moment {i}", "duration": 55,
                                   "url": f"https://www.twitch.tv/{login}/clip/{login}{i}", "views": 100,
                                   "streamer_tags": []})
        self.uploads = []

        def upload(yt, path, meta, ucfg):
            if not yt.calls:
                raise AssertionError("statistics should be fetched before uploads")
            self.uploads.append(meta)
            n = len(self.uploads)
            return f"new{n}", f"https://youtube.com/shorts/new{n}"

        def render(src, out, segs, hook, credit, rcfg, max_len=58.0, style=None, start=0.0):
            with open(out, "wb") as f:
                f.write(b"video")
            return {"out": out, "duration": round(max_len, 2), "start": start}

        patches = [
            mock.patch.object(run, "gather_candidates", side_effect=lambda cfg, st: [dict(c) for c in self.clips]),
            mock.patch.object(run, "download_clip", side_effect=lambda url, dest: dest),
            mock.patch.object(run, "transcribe", side_effect=lambda src, model: segments()),
            mock.patch.object(run, "find_duplicate", return_value=None),
            mock.patch.object(run, "render", side_effect=render),
            mock.patch.object(run, "check_video", return_value={"passed": True, "reasons": []}),
            mock.patch("autoclip.faces.analyse", return_value={"width": 1920, "height": 1080,
                        "frames": [{"t": i, "faces": [[500, 300, 300, 300]]} for i in range(6)]}),
            mock.patch.object(run, "notify", return_value=True),
            mock.patch("autoclip.edit.duration_of", return_value=55.0),
            mock.patch.object(youtube, "youtube_client", return_value=self.yt),
            mock.patch.object(youtube, "check_channel", return_value=("UCtjwzaBO1A0p4OHulGyU9-A", "Clutch Clips Gaming")),
            mock.patch.object(youtube, "upload", side_effect=upload),
            mock.patch.object(youtube, "video_privacy", return_value="public"),
            mock.patch.dict(os.environ, {"YT_CLIENT_ID": "", "YT_CLIENT_SECRET": "", "YT_REFRESH_TOKEN": "",
                                         "UPLOADS_PER_RUN": "", "NTFY_TOPIC": ""}),
        ]
        self.mocks = [self.stack.enter_context(p) for p in patches]

    def invoke(self, *args):
        out = os.path.join(self.root, "out")
        with mock.patch.object(sys, "argv", ["run", "--limit", "3", "--out", out, "--seed", "3"] + list(args)):
            rc = run.main()
        self.assertEqual(rc, 0)
        with open(os.path.join(out, "summary.json")) as f:
            return json.load(f)

    def test_upload_records_styles_and_stats(self):
        summary = self.invoke()
        self.assertEqual(summary["produced"], 3)
        rows = learning.read_uploads()[1:]
        self.assertEqual(len(rows), 3)
        combos = set()
        for r in rows:
            for k in OPTIONS:
                self.assertIn(k, r["style"])
            self.assertIn("shorts", r["tags"])
            self.assertEqual(r["url"], "https://youtube.com/shorts/" + r["video_id"])
            self.assertTrue(r["uploaded_at"].endswith("+00:00"))
            self.assertIn(r["streamer"], ("lacy", "yourragegaming"))
            from autoclip.campaigns import campaign_for
            c = campaign_for(r["streamer"])
            if c:
                self.assertEqual(r["campaign"]["name"], c["name"])
                self.assertEqual(r["campaign"]["url"], c["url"])
            else:
                self.assertIsNone(r["campaign"])
            self.assertIn("#shorts", r["title"])
            combos.add(r["style"]["combo"])
        self.assertEqual(len(combos), 3)
        self.assertTrue(os.path.exists(learning.stats_path()))
        self.assertEqual(learning.load_stats()["videos"]["old"]["views"], 123)
        posted = common.load_state()["used"]
        self.assertTrue(all(v.get("style") for v in posted.values()))

    def test_dry_run_does_not_write_state(self):
        before = pathlib.Path(uploadlog.UPLOADS_JSONL).read_text()
        with mock.patch("autoclip.contact.write_contact_sheets", return_value=[]) as sheets:
            summary = self.invoke("--dry-run")
        self.assertEqual(summary["produced"], 3)
        sheets.assert_called_once()
        self.assertEqual(self.uploads, [])
        self.assertFalse(os.path.exists(learning.stats_path()))
        self.assertFalse(os.path.exists(common.STATE_PATH))
        self.assertEqual(pathlib.Path(uploadlog.UPLOADS_JSONL).read_text(), before)
        self.assertEqual(len({o["style"]["combo"] for o in summary["outputs"]}), 3)

    def test_legacy_interface(self):
        summary = self.invoke("--dry-run", "--legacy-style")
        self.assertEqual(summary["produced"], 3)
        self.assertTrue(all("style" not in o for o in summary["outputs"]))


if __name__ == "__main__":
    unittest.main()
