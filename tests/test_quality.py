"""Quality gates, captions, hooks, transcription and pre-upload QA."""
import os
import subprocess
import tempfile
import unittest
from unittest import mock

import numpy as np

from autoclip import edit, faces, hooks, qa, run, source_captions, transcription
from autoclip.styled_ass import build_styled_ass
from autoclip.variants import HOOK_TYPES, apply_variants, generate_hook
from tests import test_styles
from tests.test_styles import segments, style



def captioned_frame(text="Close I am"):
    import cv2
    f = np.full((1080, 1920, 3), (110, 95, 80), dtype=np.uint8)
    (w, h), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 1.7, 4)
    p = ((1920-w)//2, 1028)
    cv2.putText(f, text, p, cv2.FONT_HERSHEY_SIMPLEX, 1.7, (0, 0, 0), 12, cv2.LINE_AA)
    cv2.putText(f, text, p, cv2.FONT_HERSHEY_SIMPLEX, 1.7, (255, 255, 255), 4, cv2.LINE_AA)
    return f


class HookTests(unittest.TestCase):
    def setUp(self):
        from autoclip.common import load_config
        self.cfg = load_config()
        self.clip = {"login": "lacy", "display": "Lacy", "title": "W rage quit",
                     "url": "https://example.invalid", "views": 1, "duration": 20}

    def test_short_transcript_and_bad_title_use_templates(self):
        short = [{"start": 0, "end": 2, "text": "Okay why he", "words":
                  [{"start": 0, "end": .5, "word": "Okay", "p": .9},
                   {"start": .5, "end": 1, "word": "why", "p": .9},
                   {"start": 1, "end": 1.5, "word": "he", "p": .9}]}]
        self.assertIsNotNone(hooks.grammar_problem("W RAGE QUIT"))
        for ht in HOOK_TYPES:
            hook, origin = generate_hook(ht, self.clip, short)
            self.assertEqual(origin, "template_fallback")
            self.assertTrue(hooks.is_vetted(hook, self.clip))
            m = apply_variants(self.clip, short, self.cfg, style(hook_type=ht))
            self.assertNotIn("rage quit", m["title"].lower())
            self.assertNotIn("RAGE QUIT", m["hook"])
            self.assertIn("Lacy", m["title"])
            self.assertEqual(m["mood"], "rage")

    def test_ungrammatical_phrases_rejected(self):
        for text in ["Who's Ron's dead", "I is going home", "They was at home",
                     "And then we went", "We went to the", "The the game is over"]:
            self.assertIsNotNone(hooks.grammar_problem(text), text)
        self.assertIsNotNone(hooks.title_problem("lacy want ti be pro", "Lacy"))
        self.assertIsNotNone(hooks.grammar_problem("I WANT UH HUH"))
        for text in ["I want to win this tournament.", "Could you really pay 500 dollars?",
                     "Nobody expected the secret plan."]:
            self.assertIsNone(hooks.grammar_problem(text), text)

    def test_templates_for_every_mood(self):
        for mood in hooks.TEMPLATES:
            self.assertEqual(len(hooks.TITLES[mood]), 4)
            for title in hooks.TITLES[mood]:
                self.assertIn("{name}", title)

    def test_legacy_metadata_is_checked(self):
        from autoclip.metadata import make_metadata, vet_legacy_metadata
        m = vet_legacy_metadata(make_metadata(self.clip, [], self.cfg), self.clip, [])
        self.assertTrue(hooks.is_vetted(m["hook"], self.clip))
        self.assertNotIn("rage quit", m["title"].lower())


class FaceTests(unittest.TestCase):
    def data(self, faces_by_frame):
        return {"width": 1920, "height": 1080,
                "frames": [{"t": i+.5, "faces": f} for i, f in enumerate(faces_by_frame)]}

    def test_small_facecam_is_zoomed(self):
        a = self.data([[[100, 650, 120, 120]] for _ in range(12)])
        p = faces.plan_face(a, 12)
        self.assertTrue(p["zoomed"])
        self.assertTrue(p["after"]["passed"])
        self.assertGreaterEqual(p["after"]["median_area"], .12)
        self.assertLess(p["h"], 1080)

    def test_no_face_is_rejected(self):
        a = self.data([[] for _ in range(10)] + [[[500, 200, 200, 200]] for _ in range(2)])
        with self.assertRaises(faces.FaceQualityError):
            faces.plan_face(a, 12)

    def test_large_face_keeps_normal_crop(self):
        a = self.data([[[700, 200, 440, 440]] for _ in range(12)])
        p = faces.plan_face(a, 12)
        self.assertFalse(p["zoomed"])
        self.assertTrue(p["after"]["passed"])


class TranscriptionTests(unittest.TestCase):
    def make(self, n):
        ws = [{"start": i*.5, "end": i*.5+.4, "word": f"word{i}", "p": .9} for i in range(n)]
        return [{"start": 0, "end": n*.5, "text": " ".join(w["word"] for w in ws), "words": ws}] if ws else []

    def test_sparse_first_pass_retries_with_normalized_audio(self):
        audio = np.full(16000*10, .02, dtype=np.float32)
        with mock.patch.object(transcription, "extract_audio", return_value=audio), \
             mock.patch("faster_whisper.WhisperModel") as wm, \
             mock.patch.object(transcription, "_run", side_effect=[self.make(2), self.make(20)]) as tr:
            out = transcription.transcribe("unused", "small.en", threads=1)
        self.assertEqual(sum(len(s["words"]) for s in out), 20)
        self.assertTrue(tr.call_args_list[1].kwargs["fallback"])
        self.assertGreater(float(np.max(tr.call_args_list[1].args[1])), .3)
        self.assertEqual(wm.call_args.kwargs["compute_type"], os.environ.get("WHISPER_COMPUTE_TYPE", "float32"))

    def test_silence_returns_no_transcript(self):
        with mock.patch.object(transcription, "extract_audio", return_value=np.zeros(16000, dtype=np.float32)), \
             mock.patch("faster_whisper.WhisperModel") as wm:
            self.assertEqual(transcription.transcribe("unused", "small.en"), [])
            wm.assert_not_called()

    def test_hallucinated_repetition_and_duplicate_captions_removed(self):
        ws = [{"start": i, "end": i+.8, "word": "you", "p": .8} for i in range(8)]
        ws.append({"start": 9, "end": 10, "word": "...", "p": .9})
        cleaned = transcription.clean_segments([{"words": ws}])
        self.assertEqual(len(cleaned[0]["words"]), 3)
        words = [{"start": 0, "end": 1.2, "word": "hello"},
                 {"start": 0, "end": 1.2, "word": "hello"},
                 {"start": 1, "end": 2, "word": "there"}]
        one = edit.single_caption_words(words)
        self.assertEqual([w["word"] for w in one], ["hello", "there"])
        self.assertLessEqual(one[0]["end"], one[1]["start"])


class VideoQATests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = cls.tmp.name
        cls.good = os.path.join(root, "good.mp4")
        cls.black = os.path.join(root, "black.mp4")
        cls.silent = os.path.join(root, "silent.mp4")
        cls.noaudio = os.path.join(root, "noaudio.mp4")
        cls.captioned = os.path.join(root, "captioned.mp4")

        def make(out, visual, audio="sine=frequency=440:sample_rate=16000:duration=3"):
            cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", visual]
            if audio:
                cmd += ["-f", "lavfi", "-i", audio]
            cmd += ["-t", "3", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p"]
            if audio:
                cmd += ["-c:a", "aac"]
            subprocess.check_call(cmd+[out])

        normal = "testsrc2=size=320x568:rate=10:duration=3"
        make(cls.good, normal)
        make(cls.black, "color=black:size=320x568:rate=10:duration=3")
        make(cls.silent, normal, "anullsrc=r=16000:cl=mono:d=3")
        make(cls.noaudio, normal, None)

        import cv2
        raw = os.path.join(root, "captioned.avi")
        writer = cv2.VideoWriter(raw, cv2.VideoWriter_fourcc(*"MJPG"), 2, (1920, 1080))
        for _ in range(6):
            writer.write(captioned_frame())
        writer.release()
        subprocess.check_call(["ffmpeg", "-v", "error", "-y", "-i", raw, "-f", "lavfi", "-i",
                               "sine=frequency=440:sample_rate=16000:duration=3", "-t", "3",
                               "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
                               "-pix_fmt", "yuv420p", cls.captioned])

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def check(self, path, events=None):
        return qa.check_video(path, {"text_events": events or []}, {"face_gate": False, "qa_frames": 4})

    def ass(self, cap_y=1380):
        words = [{"start": .2, "end": 1.5, "word": "Hello"}]
        return build_styled_ass(words, 3, "LOOK AT THIS|GREAT MOMENT", "@Lacy", 2, cap_y, 300, style())

    def test_good_video_passes(self):
        r = self.check(self.good, qa.text_events(self.ass()))
        self.assertTrue(r["passed"], r["reasons"])
        self.assertGreaterEqual(len(r["frames"]), 4)

    def test_black_missing_and_silent_audio_rejected(self):
        self.assertTrue(any("black" in x for x in self.check(self.black)["reasons"]))
        self.assertIn("missing audio", self.check(self.noaudio)["reasons"])
        self.assertTrue(any("silent" in x for x in self.check(self.silent)["reasons"]))

    def test_overlapping_text_rejected(self):
        r = self.check(self.good, qa.text_events(self.ass(cap_y=400)))
        self.assertFalse(r["passed"])
        self.assertTrue(any("overlapping text" in x for x in r["reasons"]))
        a = self.ass()
        caption = next(line for line in a.splitlines() if line.startswith("Dialogue:") and ",Cap," in line)
        duplicate = qa.text_events(a + caption.replace("1380", "1700") + "\n")
        self.assertTrue(qa.overlapping_text(duplicate))

    def test_video_without_face_rejected(self):
        r = qa.check_video(self.good, {}, {"face_gate": True, "qa_frames": 3})
        self.assertFalse(r["passed"])
        self.assertTrue(any("face detected" in x for x in r["reasons"]))

    def test_source_captions_detected_and_hidden(self):
        import cv2
        box = source_captions.detect_frame(captioned_frame())
        self.assertIsNotNone(box)
        self.assertGreater(box[1], 950)
        self.assertLess(box[1], 1040)
        self.assertIsNone(source_captions.detect_frame(np.full((1080, 1920, 3), 100, dtype=np.uint8)))
        intervals, _ = source_captions.detect_source_captions(self.captioned)
        self.assertTrue(intervals)

        # A face-sized layout is not needed to test removal: render with face gating disabled.
        out = os.path.join(self.tmp.name, "hidden.mp4")
        words = [{"start": .2, "end": 2.8, "word": "Only"}]
        info = edit.render(self.captioned, out, [{"words": words}], "LOOK AT THIS", "@Lacy",
                           {"layout": "crop", "preset": "ultrafast",
                            "quality": {"enabled": True, "face_gate": False}}, max_len=3)
        self.assertTrue(info["source_captions"]["hidden"])
        self.assertEqual(info["caption_tracks"], 1)

        # Apply the same blur filter to the original frame dimensions and inspect the region.
        parts, last = source_captions.blur_filter(intervals, 1920, 1080)
        png = os.path.join(self.tmp.name, "blur.png")
        subprocess.check_call(["ffmpeg", "-v", "error", "-y", "-i", self.captioned, "-filter_complex",
                               "[0:v]null[sc0];" + ";".join(parts), "-map", f"[{last}]",
                               "-frames:v", "1", png])
        blurred = cv2.imread(png)
        self.assertIsNone(source_captions.detect_frame(blurred))


class QualityPipelineTests(test_styles.PipelineTests):
    def test_failed_candidates_continue_to_next_before_upload(self):
        original_render = run.render.side_effect
        calls = {"render": 0, "qa": 0}

        def render(*args, **kwargs):
            calls["render"] += 1
            if calls["render"] == 1:
                raise faces.FaceQualityError("no face")
            return original_render(*args, **kwargs)

        def check(*args, **kwargs):
            calls["qa"] += 1
            if calls["qa"] == 1:
                return {"passed": False, "reasons": ["missing audio"]}
            return {"passed": True, "reasons": []}

        run.render.side_effect = render
        run.check_video.side_effect = check
        summary = self.invoke()
        self.assertEqual(summary["produced"], 3)
        self.assertEqual(len(self.uploads), 3)
        self.assertEqual(calls["render"], 5)
        self.assertEqual(calls["qa"], 4)
        files = sorted(f for f in os.listdir(os.path.join(self.root, "out")) if f.endswith(".mp4"))
        self.assertEqual([f[:2] for f in files], ["01", "02", "03"])


# Avoid rerunning inherited pipeline tests under this subclass.
for _name in list(vars(test_styles.PipelineTests)):
    if _name.startswith("test_"):
        setattr(QualityPipelineTests, _name, None)
