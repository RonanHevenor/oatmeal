"""Real models. Run with: pytest -m integration (needs mlx-whisper weights cached and Ollama running)."""

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

RECORDING = Path("/Users/red/Code/transcribe/New Recording 19.m4a")  # read-only
REFERENCE = RECORDING.with_suffix(".txt")
SECONDS = 180
LLM = "gemma4:26b-mlx"


def words(text: str) -> set[str]:
    text = re.sub(r"\[[\d:]+\]|\b(Me|Them):", " ", text)
    return {w for w in re.findall(r"[a-z']+", text.lower()) if len(w) > 3}


@pytest.fixture(scope="module")
def audio():
    if not RECORDING.exists():
        pytest.skip("test recording not present")
    from oatmeal_server.audio import decode

    return decode(RECORDING, max_seconds=SECONDS)


@pytest.fixture(scope="module")
def backend():
    from oatmeal_server.transcribe import MlxBackend

    return MlxBackend("mlx-community/whisper-large-v3-turbo")


@pytest.fixture(scope="module")
def transcript(audio, backend):
    from oatmeal_server.transcribe import transcribe_tracks

    return transcribe_tracks(backend, audio)


def test_decode_slice(audio):
    assert audio.dtype.name == "float32" and audio.ndim == 1
    assert audio.size == SECONDS * 16000


def test_mlx_transcript_matches_reference(transcript):
    lines = transcript.strip().splitlines()
    assert len(lines) > 10
    assert all(re.match(r"^\[\d+:\d{2}\] \S", line) for line in lines)
    ref_lines = []
    for line in REFERENCE.read_text().splitlines():
        m = re.match(r"\[(\d+):(\d+):(\d+)\]", line)
        if m and int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3]) < SECONDS - 5:
            ref_lines.append(line)
    ref = words("\n".join(ref_lines))
    overlap = len(words(transcript) & ref) / len(ref)
    assert overlap > 0.8, overlap


def test_echo_bleed_dropped(audio, backend):
    """Mic picks up the far side at -10 dB: every Me line should be dropped as echo."""
    from oatmeal_server.transcribe import transcribe_tracks

    out = transcribe_tracks(backend, audio * 0.3, audio)
    me = [line for line in out.splitlines() if " Me: " in line]
    them = [line for line in out.splitlines() if " Them: " in line]
    assert len(them) > 10
    assert len(me) <= max(1, len(them) // 10), me


def test_ollama_notes(transcript):
    from oatmeal_server import hardware
    from oatmeal_server.summarize import summarize

    if LLM not in (hardware.ollama_models() or []):
        pytest.skip(f"{LLM} not pulled / Ollama down")
    title, notes, extraction = summarize(transcript, SECONDS, LLM)
    print("\n" + notes)
    assert title and len(title.split()) <= 8
    assert notes.startswith(f"# {title}\n")
    assert "###" in notes
    assert "Speaker 1" not in notes and not re.search(r"\[\d+:\d{2}\]", notes)
    assert extraction["parts"]
    assert re.search(r"RPI|Polytechnic|sophomore|engineering", notes, re.I)
