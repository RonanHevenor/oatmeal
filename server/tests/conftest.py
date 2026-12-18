import io
import math
import struct
import wave

import numpy as np
import pytest

SR = 16000


def tone(seconds: float, freq: float = 220.0, amp: float = 0.3, sr: int = SR) -> np.ndarray:
    t = np.arange(int(seconds * sr)) / sr
    return (amp * np.sin(2 * math.pi * freq * t)).astype(np.float32)


def wav_bytes(samples: np.ndarray, sr: int = SR) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
    return buf.getvalue()


@pytest.fixture
def home(tmp_path):
    return tmp_path / "Oatmeal"


@pytest.fixture(autouse=True)
def no_discovery(monkeypatch):
    """No Bonjour adverts and no tailscale calls from tests."""
    monkeypatch.setenv("OATMEAL_BONJOUR", "0")
    monkeypatch.setattr("oatmeal_server.discovery.tailnet_status", lambda timeout=5: None)
