"""Decode any PyAV-readable file to 16 kHz mono float32."""

from __future__ import annotations

from pathlib import Path

import av
import numpy as np

SAMPLE_RATE = 16000


def decode(path: str | Path, max_seconds: float | None = None) -> np.ndarray:
    """Return mono float32 samples at 16 kHz. Stops early after `max_seconds` if given."""
    limit = int(max_seconds * SAMPLE_RATE) if max_seconds else None
    chunks: list[np.ndarray] = []
    total = 0
    with av.open(str(path)) as container:
        if not container.streams.audio:
            raise ValueError(f"{path}: no audio stream")
        stream = container.streams.audio[0]
        resampler = av.AudioResampler(format="flt", layout="mono", rate=SAMPLE_RATE)

        def take(frames) -> bool:
            nonlocal total
            for f in frames:
                a = f.to_ndarray().reshape(-1)
                chunks.append(a)
                total += a.size
            return limit is not None and total >= limit

        done = False
        for frame in container.decode(stream):
            if take(resampler.resample(frame)):
                done = True
                break
        if not done:
            take(resampler.resample(None))  # flush
    audio = np.concatenate(chunks).astype(np.float32, copy=False) if chunks else np.zeros(0, np.float32)
    return audio[:limit] if limit is not None else audio


def duration(audio: np.ndarray) -> float:
    return audio.size / SAMPLE_RATE
