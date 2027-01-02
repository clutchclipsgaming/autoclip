"""Audio extraction and multi-pass speech transcription."""
import os
import re
import subprocess
import numpy as np
from .common import log

SR = 16000


def extract_audio(path):
    """Extract 16 kHz mono float audio, preserving timing and avoiding stereo cancellation."""
    raw = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", path, "-map", "0:a:0", "-vn",
        "-af", "aresample=16000:async=1:first_pts=0", "-ac", "2", "-ar", str(SR),
        "-f", "f32le", "-"])
    if not raw:
        return np.zeros(0, dtype=np.float32)
    stereo = np.frombuffer(raw, dtype=np.float32).reshape(-1, 2)
    stereo = np.nan_to_num(stereo)
    mono = stereo.mean(axis=1)
    channel_rms = np.sqrt(np.mean(stereo.astype(np.float64)**2, axis=0))
    mono_rms = float(np.sqrt(np.mean(mono.astype(np.float64)**2)))
    if channel_rms.max() > 1e-5 and mono_rms < .5 * channel_rms.max():
        mono = stereo[:, int(np.argmax(channel_rms))]
    return np.ascontiguousarray(mono, dtype=np.float32)


def normalize_audio(audio):
    """Raise quiet speech without clipping peaks."""
    if not len(audio):
        return audio
    peak = float(np.percentile(np.abs(audio), 99.5))
    if peak <= 1e-6:
        return audio
    gain = min(20.0, .85 / peak)
    return np.clip(audio * gain, -1.0, 1.0).astype(np.float32)


def _norm(w):
    return re.sub(r"[^a-z0-9']", "", w.lower())


def clean_segments(segments, duration=None):
    out = []
    previous, repeat = None, 0
    for s in segments:
        words = []
        for w in s.get("words", []):
            n = _norm(w.get("word", ""))
            if not n:
                continue
            if float(w.get("p", 1)) < .08:
                continue
            if n == previous:
                repeat += 1
            else:
                previous, repeat = n, 1
            if repeat > 3:
                continue
            w = dict(w)
            w["start"] = max(0.0, float(w["start"]))
            w["end"] = max(w["start"], float(w["end"]))
            if duration is not None:
                w["start"] = min(duration, w["start"])
                w["end"] = min(duration, w["end"])
            words.append(w)
        if words:
            out.append({"start": words[0]["start"], "end": words[-1]["end"],
                        "text": " ".join(w["word"] for w in words), "words": words})
    return out


def score(segments):
    words = [w for s in segments for w in s.get("words", [])]
    return sum(float(w.get("p", 1)) for w in words)


def sparse(segments, duration):
    reliable = sum(1 for s in segments for w in s.get("words", []) if float(w.get("p", 1)) >= .45)
    return reliable < max(3, min(25, int(duration * .8)))


def _run(model, audio, fallback=False):
    opts = dict(word_timestamps=True, beam_size=5, language="en",
                no_speech_threshold=1.0, temperature=0.0,
                condition_on_previous_text=not fallback)
    if fallback:
        opts.update(vad_filter=False, log_prob_threshold=-1.5, repetition_penalty=1.05)
    else:
        opts.update(vad_filter=True, vad_parameters=dict(
            threshold=.35, min_silence_duration_ms=1000, speech_pad_ms=500))
    segs, _ = model.transcribe(audio, **opts)
    out = []
    for s in segs:
        out.append({"start": s.start, "end": s.end, "text": s.text.strip(),
                    "words": [{"start": w.start, "end": w.end, "word": w.word.strip(),
                               "p": round(w.probability, 3)} for w in (s.words or [])]})
    return clean_segments(out, len(audio) / SR)


def transcribe(path, model_name, threads=None):
    from faster_whisper import WhisperModel
    threads = threads or (os.cpu_count() or 4)
    audio = extract_audio(path)
    if not len(audio) or float(np.max(np.abs(audio))) < 1e-4:
        log("transcription: audio is empty or silent")
        return []
    duration = len(audio) / SR
    # int8 dropped or distorted substantial amounts of speech in mixed game/stream audio.
    compute = os.environ.get("WHISPER_COMPUTE_TYPE", "float32")
    model = WhisperModel(model_name, device="cpu", compute_type=compute, cpu_threads=threads)
    first_error = None
    try:
        best = _run(model, audio, fallback=False)
    except Exception as e:
        first_error = e
        log(f"transcription: first pass failed: {e}")
        best = []
    log(f"transcription: relaxed VAD returned {sum(len(s['words']) for s in best)} words")
    if sparse(best, duration):
        try:
            retry = _run(model, normalize_audio(audio), fallback=True)
            log(f"transcription: normalized retry without VAD returned {sum(len(s['words']) for s in retry)} words")
            if score(retry) > score(best):
                best = retry
        except Exception as e:
            if not best and first_error is not None:
                raise first_error
            if not best:
                raise
            log(f"transcription: retry failed, keeping first pass: {e}")
    return collapse_repeats(best)


def collapse_repeats(segments):
    """Drop Whisper stutter loops like 'when when when' -> 'when' (3+ identical words in a row)."""
    norm = lambda w: re.sub(r"[^\w']", "", w.get("word", "")).lower()
    for seg in segments:
        ws, out = seg.get("words", []), []
        for w in ws:
            if len(out) >= 1 and norm(w) and norm(w) == norm(out[-1]) and len(out) >= 2 and norm(out[-2]) == norm(w):
                continue
            out.append(w)
        if len(out) != len(ws):
            # also remove the 2nd copy so a triple becomes one word
            final = []
            for w in out:
                if final and norm(w) and norm(w) == norm(final[-1]):
                    continue
                final.append(w)
            seg["words"] = final
            if "text" in seg:
                seg["text"] = "".join(w["word"] for w in final).strip() if final and final[0]["word"].startswith(" ") else " ".join(w["word"].strip() for w in final)
    return segments
