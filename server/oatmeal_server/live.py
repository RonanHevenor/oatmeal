"""Live transcription during a meeting.

Clients post 10-second chunks per track while recording; a dedicated thread transcribes them (live chunks
take priority over the batch worker for the Whisper model) and appends lines. State lives in
<home>/.live/<id>/session.json (+ chunks/ for audio not yet transcribed); it is dropped once the final
recording's transcript is written.

Line `i` is append-only: a chunk that arrives late gets new indices even if its lines are earlier in time,
so `since` always resumes correctly; each response lists its lines in time order."""

from __future__ import annotations

import logging
import os
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import BinaryIO, Callable

from .library import _read_json, _write_json, now_iso
from .transcribe import Segment, drop_lone_hallucinations, format_transcript, merge_tracks

log = logging.getLogger("oatmeal.live")

LiveFn = Callable[[Path, str | None], list[Segment]]
TRACKS = ("mic", "system")


class Live:
    def __init__(self, home: Path, transcribe: LiveFn | None, finished: Callable[[str], bool] = lambda rid: False):
        self.root = Path(home) / ".live"
        self.fn = transcribe
        self.finished = finished
        self.cond = threading.Condition(threading.RLock())
        self.sessions: dict[str, dict] = {}
        self.thread: threading.Thread | None = None
        self._stop = False
        self._last_chunk: dict[str, float] = {}  # rid -> monotonic time of its latest chunk
        self._load()

    # ----- persistence -----

    def _dir(self, rid: str) -> Path:
        return self.root / rid

    def _audio(self, rid: str, key: str) -> Path:
        return self._dir(rid) / "chunks" / f"{key}.m4a"

    def _save(self, rid: str) -> None:
        _write_json(self._dir(rid) / "session.json", self.sessions[rid])

    def _load(self) -> None:
        if not self.root.is_dir():
            return
        for d in self.root.iterdir():
            s = _read_json(d / "session.json", None)
            if not isinstance(s, dict) or s.get("id") != d.name:
                continue
            for key, c in s.get("chunks", {}).items():
                if c.get("status") == "pending" and not self._audio(d.name, key).exists():
                    c["status"] = "failed"
            self.sessions[d.name] = s

    # ----- lifecycle -----

    def start(self) -> None:
        for rid in [r for r in self.sessions if self.finished(r)]:
            self.discard(rid)
        self._stop = False
        self.thread = threading.Thread(target=self._run, name="oatmeal-live", daemon=True)
        self.thread.start()

    def stop(self, timeout: float | None = 5) -> None:
        with self.cond:
            self._stop = True
            self.cond.notify_all()
        if self.thread:
            self.thread.join(timeout)

    # ----- API -----

    def add_chunk(self, rid: str, track: str, seq: int, offset: float, language: str | None,
                  audio: BinaryIO) -> bool:
        """Store a chunk and queue it. Returns False for a repeat (same track+seq) or a finished recording."""
        key = f"{track}-{seq}"
        with self.cond:
            s = self.sessions.get(rid)
            if (s and key in s["chunks"]) or self.finished(rid):
                return False
        folder = self._dir(rid) / "chunks"
        folder.mkdir(parents=True, exist_ok=True)
        tmp = folder / f".{key}.{uuid.uuid4().hex}.part"
        with open(tmp, "wb") as f:
            shutil.copyfileobj(audio, f, 1 << 20)
        with self.cond:
            s = self.sessions.get(rid)
            if (s and key in s["chunks"]) or self.finished(rid):
                tmp.unlink(missing_ok=True)
                return False
            if s is None:
                s = self.sessions[rid] = {"id": rid, "created_at": now_iso(), "has_system": False,
                                          "chunks": {}, "lines": []}
            os.replace(tmp, self._audio(rid, key))
            s["chunks"][key] = {"track": track, "seq": seq, "offset": float(offset), "language": language,
                                "status": "pending"}
            if track == "system":
                s["has_system"] = True
            self._last_chunk[rid] = time.monotonic()
            self._save(rid)
            self.cond.notify_all()
        return True

    def receiving(self, within: float = 30) -> list[str]:
        """Sessions that got a chunk in the last `within` seconds, oldest first."""
        now = time.monotonic()
        with self.cond:
            got = [(t, rid) for rid, t in self._last_chunk.items() if rid in self.sessions and now - t <= within]
        return [rid for _, rid in sorted(got)]

    def pending(self) -> int:
        """Chunks waiting to be transcribed, across sessions."""
        with self.cond:
            return sum(1 for s in self.sessions.values() for c in s["chunks"].values() if c["status"] == "pending")

    def exists(self, rid: str) -> bool:
        with self.cond:
            return rid in self.sessions

    def get(self, rid: str, since: int = 0) -> dict | None:
        with self.cond:
            s = self.sessions.get(rid)
            if s is None:
                return None
            labels = {"mic": "Me", "system": "Them"} if s["has_system"] else {}
            lines = sorted((ln for ln in s["lines"] if ln["i"] >= since), key=lambda ln: (ln["t"], ln["i"]))
            return {
                "id": rid,
                "lines": [{"i": ln["i"], "t": ln["t"], "speaker": labels.get(ln["track"]), "text": ln["text"]}
                          for ln in lines],
                "next": len(s["lines"]),
                "pending": sum(1 for c in s["chunks"].values() if c["status"] == "pending"),
            }

    def transcript(self, rid: str) -> tuple[str, float] | None:
        """(transcript text in the batch format, time of the latest line) or None without a session."""
        with self.cond:
            s = self.sessions.get(rid)
            if s is None:
                return None
            lines = sorted(s["lines"], key=lambda ln: (ln["t"], ln["i"]))
            if s["has_system"]:
                rows = [(ln["t"], ln["end"], "Me" if ln["track"] == "mic" else "Them", ln["text"]) for ln in lines]
            else:
                rows = [(ln["t"], ln["end"], ln["text"]) for ln in lines]
            return format_transcript(rows), max((ln["t"] for ln in lines), default=0.0)

    def discard(self, rid: str) -> None:
        with self.cond:
            self.sessions.pop(rid, None)
            self._last_chunk.pop(rid, None)
            shutil.rmtree(self._dir(rid), ignore_errors=True)

    # ----- worker -----

    def _next(self) -> tuple[str, str, dict] | None:
        """Earliest pending chunk; at the same offset the system track first, so mic echo can be dropped."""
        best = None
        for rid, s in self.sessions.items():
            for key, c in s["chunks"].items():
                if c["status"] == "pending":
                    k = (c["offset"], c["track"] != "system", rid, c["seq"])
                    if best is None or k < best[0]:
                        best = (k, rid, key, dict(c))
        return best[1:] if best else None

    def _run(self) -> None:
        while True:
            with self.cond:
                while not self._stop and (job := self._next()) is None:
                    self.cond.wait()
                if self._stop:
                    return
            rid, key, chunk = job
            try:
                segs = self.fn(self._audio(rid, key), chunk.get("language")) if self.fn else None
                if segs is None:
                    raise RuntimeError("no live transcriber")
                self._finish(rid, key, chunk, drop_lone_hallucinations(list(segs)))
            except Exception:
                log.exception("live chunk %s/%s failed", rid, key)
                self._finish(rid, key, chunk, None)

    def _finish(self, rid: str, key: str, chunk: dict, segs: list[Segment] | None) -> None:
        with self.cond:
            s = self.sessions.get(rid)
            if s is None or key not in s["chunks"]:  # discarded meanwhile
                return
            if segs is None:
                s["chunks"][key]["status"] = "failed"
            else:
                off = chunk["offset"]
                rows = [(off + a, off + b, " ".join(t.split())) for a, b, t in segs if t.strip()]
                if chunk["track"] == "mic" and s["has_system"]:
                    them = [(ln["t"], ln["end"], ln["text"]) for ln in s["lines"] if ln["track"] == "system"
                            and ln["t"] < off + 40 and ln["end"] > off - 30]
                    rows = [(a, b, t) for a, b, who, t in merge_tracks(rows, them) if who == "Me"]
                for a, b, t in sorted(rows):
                    s["lines"].append({"i": len(s["lines"]), "t": round(a, 2), "end": round(b, 2),
                                       "track": chunk["track"], "text": t})
                s["chunks"][key]["status"] = "done"
            self._audio(rid, key).unlink(missing_ok=True)
            self._save(rid)
