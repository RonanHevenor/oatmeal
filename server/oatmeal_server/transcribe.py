"""Whisper backends, hallucination guards, two-track merge and transcript formatting."""

from __future__ import annotations

import ctypes
import glob
import json
import os
import re
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np
from rapidfuzz import fuzz

from .audio import SAMPLE_RATE

Segment = tuple[float, float, str]

# Phrases Whisper emits from silence/music; they never occur in a real meeting.
_HALLUCINATIONS = (
    "thanks for watching", "thank you for watching", "please subscribe", "like and subscribe",
    "subtitles by", "amara.org", "transcribed by", "transcription by", "www.", "©",
)


# ---------- silence guard ----------

def voiced_mask(audio: np.ndarray, frame_s: float = 0.03) -> np.ndarray:
    """Per-frame bool: frame energy above an adaptive noise floor, clamped to [-55, -40] dBFS."""
    n = int(frame_s * SAMPLE_RATE)
    frames = audio[: audio.size // n * n].reshape(-1, n) if audio.size >= n else np.zeros((0, n))
    if not len(frames):
        return np.zeros(0, bool)
    db = 20 * np.log10(np.sqrt(np.mean(frames.astype(np.float64) ** 2, axis=1)) + 1e-10)
    floor = np.percentile(db, 20)
    return db > max(-55.0, min(floor + 10, -40.0))  # quiet room: floor+10 dB; anything over -40 dBFS counts


def voiced_fraction(mask: np.ndarray, start: float, end: float, frame_s: float = 0.03) -> float:
    a, b = int(start / frame_s), max(int(end / frame_s), int(start / frame_s) + 1)
    part = mask[a:b]
    return float(part.mean()) if part.size else 0.0


# ---------- text clean-up ----------

def _norm(text: str) -> str:
    return re.sub(r"[^\w\s]", "", text.casefold()).strip()


def collapse_loops(text: str, min_repeats: int = 4) -> str:
    """Collapse a word n-gram repeated >= min_repeats times in a row ("no no no no no" -> "no")."""
    words = text.split()
    if len(words) < min_repeats:
        return text
    out: list[str] = []
    i = 0
    while i < len(words):
        collapsed = False
        for n in range(1, 9):
            unit = [_norm(w) for w in words[i:i + n]]
            if len(unit) < n:
                break
            k = 1
            while [_norm(w) for w in words[i + k * n:i + (k + 1) * n]] == unit:
                k += 1
            if k >= min_repeats:
                out.extend(words[i:i + n])
                i += k * n
                collapsed = True
                break
        if not collapsed:
            out.append(words[i])
            i += 1
    return " ".join(out)


def clean_segments(segs: list[Segment], audio: np.ndarray | None = None) -> list[Segment]:
    """Drop silent-span segments, known hallucination phrases and repeated-line loops."""
    mask = voiced_mask(audio) if audio is not None and audio.size else None
    out: list[Segment] = []
    run = 0
    for start, end, text in segs:
        text = collapse_loops(" ".join(text.split()))
        key = _norm(text)
        if not key:
            continue
        if any(h in text.casefold() for h in _HALLUCINATIONS):
            continue
        if mask is not None and voiced_fraction(mask, start, end) < 0.08:
            continue
        if out and _norm(out[-1][2]) == key:
            run += 1
            # A long line repeated is a decoder loop; short ones ("Yeah.") may genuinely repeat a little.
            if len(key) > 20 or run >= 2:
                continue
        else:
            run = 0
        out.append((float(start), float(end), text))
    return out


# ---------- merge + format ----------

def merge_tracks(me: list[Segment], them: list[Segment], tolerance: float = 1.0,
                 threshold: float = 80) -> list[tuple[float, float, str, str]]:
    """Label mic as Me and system as Them, drop Me lines that echo an overlapping Them line, sort by start."""
    kept = []
    for s, e, t in me:
        nt = _norm(t)
        echo = False
        for ts, te, tt in them:
            if ts > e + tolerance:
                continue
            if te < s - tolerance:
                continue
            ntt = _norm(tt)
            if nt and ntt and fuzz.partial_ratio(nt, ntt) >= threshold:
                echo = True
                break
        if not echo:
            kept.append((s, e, "Me", t))
    rows = kept + [(s, e, "Them", t) for s, e, t in them]
    rows.sort(key=lambda r: (r[0], r[2] != "Them"))
    return rows


def stamp(seconds: float) -> str:
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"[{h}:{m:02d}:{sec:02d}]" if h else f"[{m}:{sec:02d}]"


def format_transcript(rows) -> str:
    """rows: (start, end, text) for one track, or (start, end, label, text) for two."""
    lines = []
    for r in rows:
        if len(r) == 4:
            lines.append(f"{stamp(r[0])} {r[2]}: {r[3]}")
        else:
            lines.append(f"{stamp(r[0])} {r[2]}")
    return "\n".join(lines) + ("\n" if lines else "")


# ---------- backends ----------

class Backend:
    name = "base"

    def __init__(self, model: str):
        self.model = model

    def _segments(self, audio: np.ndarray, language: str | None = None) -> list[Segment]:
        raise NotImplementedError

    def transcribe(self, audio: np.ndarray, language: str | None = None) -> list[Segment]:
        """language: ISO-639-1 code, or None to detect."""
        mask = voiced_mask(audio)
        if not mask.size or mask.mean() < 0.005:  # essentially silent: skip the model entirely
            return []
        return clean_segments(self._segments(audio, language), audio)


class MlxBackend(Backend):
    name = "mlx"

    def _segments(self, audio, language=None):
        import mlx_whisper

        result = mlx_whisper.transcribe(
            audio,
            path_or_hf_repo=self.model,
            language=language,
            condition_on_previous_text=False,
            no_speech_threshold=0.6,
            compression_ratio_threshold=2.4,
            logprob_threshold=-1.0,
            verbose=None,
        )
        return [
            (s["start"], s["end"], s["text"]) for s in result["segments"]
            if not (s.get("no_speech_prob", 0) > 0.6 and s.get("avg_logprob", 0) < -1.0)
        ]


def _preload_cuda_libs() -> None:
    """Make pip-installed nvidia-cublas/cudnn visible to CTranslate2 (no system CUDA toolkit needed)."""
    try:
        import nvidia  # namespace package from nvidia-*-cu12 wheels
    except ImportError:
        return
    for base in getattr(nvidia, "__path__", []):
        for sub in ("cublas", "cudnn"):
            if sys.platform == "win32":
                d = os.path.join(base, sub, "bin")
                if os.path.isdir(d):
                    os.add_dll_directory(d)
            else:
                for lib in sorted(glob.glob(os.path.join(base, sub, "lib", "lib*.so*"))):
                    try:
                        ctypes.CDLL(lib, mode=ctypes.RTLD_GLOBAL)
                    except OSError:
                        pass


class FasterWhisperBackend(Backend):
    def __init__(self, model: str, device: str):
        super().__init__(model)
        self.name = device
        self.device = device
        self._model = None

    def _load(self):
        if self._model is None:
            if self.device == "cuda":
                _preload_cuda_libs()
            from faster_whisper import WhisperModel

            compute = "float16" if self.device == "cuda" else "int8"
            self._model = WhisperModel(self.model, device=self.device, compute_type=compute)
        return self._model

    def _segments(self, audio, language=None):
        segments, _info = self._load().transcribe(
            audio,
            language=language,
            beam_size=5,
            vad_filter=True,
            condition_on_previous_text=False,
            no_speech_threshold=0.6,
            compression_ratio_threshold=2.4,
            log_prob_threshold=-1.0,
        )
        return [(s.start, s.end, s.text) for s in segments]


class WhisperCppBackend(Backend):
    name = "whispercpp"

    def __init__(self, model: str, exe: str = "whisper-cli"):
        super().__init__(model)
        self.exe = exe

    def _segments(self, audio, language=None):
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / "in.wav"
            pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2")
            with wave.open(str(wav), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(SAMPLE_RATE)
                w.writeframes(pcm.tobytes())
            out = Path(tmp) / "out"
            subprocess.run(
                [self.exe, "-m", self.model, "-f", str(wav), "-l", language or "auto", "-mc", "0",
                 "-oj", "-of", str(out), "-np"],
                check=True, capture_output=True,
            )
            data = json.loads((Path(tmp) / "out.json").read_text(encoding="utf-8", errors="replace"))
        return [
            (t["offsets"]["from"] / 1000, t["offsets"]["to"] / 1000, t["text"])
            for t in data.get("transcription", [])
        ]


def make_backend(name: str, model: str) -> Backend:
    if name == "mlx":
        return MlxBackend(model)
    if name in ("cuda", "cpu"):
        return FasterWhisperBackend(model, name)
    if name == "whispercpp":
        return WhisperCppBackend(model)
    raise ValueError(f"unknown backend {name!r}")


def prefetch(name: str, model: str) -> str:
    """Download the Whisper weights if they aren't cached. Returns a short status line."""
    if name == "mlx":
        from huggingface_hub import snapshot_download

        try:
            snapshot_download(model, local_files_only=True)
            return f"cached {model}"
        except Exception:
            snapshot_download(model)
            return f"downloaded {model}"
    if name in ("cuda", "cpu"):
        from faster_whisper.utils import download_model

        try:
            download_model(model, local_files_only=True)
            return f"cached {model}"
        except Exception:
            download_model(model)
            return f"downloaded {model}"
    return f"using {model}"


def transcribe_tracks(backend: Backend, mic: np.ndarray, system: np.ndarray | None = None,
                      language: str | None = None) -> str:
    me = backend.transcribe(mic, language)
    if system is None:
        return format_transcript(me)
    them = backend.transcribe(system, language)
    return format_transcript(merge_tracks(me, them))


# ---------- live chunks ----------

LIVE_MIN_VOICED = 0.03  # a 10-second chunk with less voiced audio than this is treated as silence
# What Whisper says when a chunk is (nearly) silent. Dropped when that is all a chunk produced.
_LONE = {"you", "thank you", "thanks", "thank you very much", "thank you so much", "bye", "bye bye", "okay",
         "ok", "so", "uh", "um", "hmm", "mm", "oh", "yeah", "the", "i", "a", "and"}


def drop_lone_hallucinations(segs: list[Segment]) -> list[Segment]:
    """A chunk whose only output is filler like "You" or "Thank you." is silence, not speech."""
    if segs and all(_norm(t) in _LONE for _, _, t in segs):
        return []
    return segs


def transcribe_chunk(backend: Backend, audio: np.ndarray, language: str | None = None) -> list[Segment]:
    """One live chunk -> segments with times relative to the chunk."""
    mask = voiced_mask(audio)
    if not mask.size or mask.mean() < LIVE_MIN_VOICED:
        return []
    return drop_lone_hallucinations(backend.transcribe(audio, language))
