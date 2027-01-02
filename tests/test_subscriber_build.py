import datetime
import random
import unittest
from unittest import mock

import numpy as np

from autoclip import creator, edit, hooks, supervisor, metadata, variants
from autoclip.common import load_config
from autoclip.qa import text_events
from tests.test_styles import segments, style


class SubscriberBuildTests(unittest.TestCase):
    def setUp(self):
        self.cfg = load_config()
        self.clip = {"login": "lacy", "display": "Lacy", "title": "Lacy tries a tournament",
                     "url": "https://www.twitch.tv/lacy/clip/x", "views": 10, "duration": 50,
                     "streamer_tags": ["lacy"]}

    def assertClean(self, text):
        normal = text.replace("|", " ").lower()
        for phrase in ["Wait for it", "Watch till the end", "You won't believe this", "Crazy moment",
                       "Thoughts?", "What do you think?", "Like and subscribe", "Drop a comment"]:
            self.assertNotIn(phrase.lower(), normal)

    def test_generic_phrases_never_come_out(self):
        for phrase in metadata.BANNED_PHRASES:
            clip = dict(self.clip, title=phrase.upper() + " Lacy")
            for segs in (segments(), []):
                for ht in variants.HOOK_TYPES:
                    for tt in variants.TITLE_TEMPLATES:
                        st = style(hook_type=ht, title_template=tt)
                        m = metadata.remove_generic(variants.apply_variants(clip, segs, self.cfg, st), clip, segs, st)
                        self.assertClean(m["title"])
                        self.assertClean(m["hook"])
                m = metadata.make_metadata(clip, segs, self.cfg)
                m.update(title=phrase.swapcase(), hook=phrase.upper())
                m = metadata.remove_generic(m, clip, segs)
                self.assertClean(m["title"])
                self.assertTrue(m["title"])
                self.assertClean(m["hook"])
                self.assertTrue(m["hook"])
                with mock.patch.object(creator, "COMMENT_CTAS", [phrase.upper(), creator.COMMENT_CTAS[0]]):
                    # Always exercise the banned first choice.
                    for data in (segs,):
                        rng = mock.Mock()
                        rng.choice.return_value = phrase.upper()
                        self.assertClean(creator.pick_cta(rng, segments=data, display="Lacy"))

        specific = metadata.remove_generic({"title": "Crazy moment", "hook": "Wait for it"}, self.clip, segments())
        self.assertIn(metadata.specific_quote(segments()).lower(), specific["title"].lower())
        empty_clip = dict(self.clip, title="Crazy moment")
        fallback = metadata.remove_generic({"title": "Crazy moment", "hook": "Wait for it"},
                                           empty_clip, [], {"title_template": "streamer_question"})
        self.assertEqual(fallback["title"], hooks.fallback_title(empty_clip, [], "streamer_reaction") + " #shorts")
        with mock.patch.object(creator, "COMMENT_CTAS", ["Thoughts?", "Would you agree with Lacy?"]):
            rng = mock.Mock()
            rng.choice.return_value = "Thoughts?"
            self.assertEqual(creator.pick_cta(rng), "Would you agree with Lacy?")

        for m in (metadata.make_metadata(dict(self.clip, title="What do you think?"), [], self.cfg),):
            clean = metadata.remove_generic(m, dict(self.clip, title="What do you think?"), [])
            self.assertClean(clean["title"])
            self.assertClean(clean["hook"])
        for c in creator.COMMENT_CTAS + creator.LONG_CTAS:
            self.assertClean(c)

    def test_campaign_end_warning(self):
        cfg = {"streamers": [self.cfg["streamers"][0],
                             {"login": "other", "display": "Other", "campaign_end": "2027-01-30"}]}
        message = ("Lacy campaign ends Jan 21. Submit any last Lacy clips; "
                   "after that the channel keeps posting for growth automatically.")
        with mock.patch("requests.sessions.Session.request", side_effect=AssertionError("API call")):
            for day in range(15, 23):
                rep = supervisor.Report()
                supervisor.check_campaign_ends(rep, cfg, datetime.datetime(2027, 1, day, tzinfo=datetime.timezone.utc))
                if day in (16, 17, 18):
                    self.assertEqual(len(rep.actions), 1)
                    self.assertEqual(rep.actions[0]["title"], message)
                    self.assertTrue(rep.actions[0]["link"].startswith("https://"))
                else:
                    self.assertEqual(rep.actions, [])
            rep = supervisor.Report()
            supervisor.check_campaign_ends(rep, cfg, datetime.datetime(2027, 1, 26, tzinfo=datetime.timezone.utc))
            self.assertIn("Other campaign ends Jan 30.", rep.actions[0]["title"])

    def test_peak_cta(self):
        self.assertTrue(self.cfg["creator"]["peak_cta"])
        ass = edit.build_ass([{"start": 0, "end": 20, "word": "Hello"}], 20, "LACY WINS", "@Lacy", 2.2, 1510, 300)
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)

        def render(login, faces=None, **kwargs):
            cfg = dict(login=login, peak_cta=True, **kwargs)
            with mock.patch("cv2.VideoCapture") as capture, mock.patch("autoclip.faces.detect_faces", return_value=faces or []):
                capture.return_value.read.return_value = (True, frame)
                out = edit.add_peak_cta(ass, "seg.mp4", 20, "@" + login, "clip.mp4", cfg,
                                        "fit", {"mode": "fit", "segments": []}, None, 1510)
            return [e for e in text_events(out) if e["style"] == "CTA"]

        c = render("lacy")[0]
        self.assertEqual((c["start"], c["end"], c["text"]), (18.5, 19.5, "Subscribe for daily Twitch moments"))
        c = render("lacy", payoff=10)[0]
        self.assertEqual((c["start"], c["end"]), (10, 11))
        self.assertLess(c["box"][3], 1400)
        self.assertEqual(render("trollheim"), [])
        self.assertEqual(render("tyr")[0]["text"], "Subscribe for more")
        c = render("tyr", logo_box=[0, .1, 1, .3])[0]
        self.assertGreaterEqual(c["box"][1], .4 * 1920)
        face = render("lacy", faces=[[0, 0, 1280, 200]])[0]
        self.assertTrue(face["box"][3] <= 560 or face["box"][1] >= 560 + 200 * 608 / 720)
