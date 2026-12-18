"""Single background worker: transcribe -> summarize -> rename, one job at a time, in upload order."""

from __future__ import annotations

import inspect
import logging
import queue
import threading
import traceback
from pathlib import Path
from typing import Callable

from .store import Store
from .summarize import LLMUnavailable, set_heading, user_notes_doc

log = logging.getLogger("oatmeal.worker")

# transcribe(mic, system, language=None) -> transcript; `language` is passed only if the function takes it
TranscribeFn = Callable[..., str]
# notes(transcript, duration, user_notes, locked_title, template=, templates=, attendees=)
#   -> (title, notes_md) or (title, notes_md, template_used); keyword arguments only if the function takes them
NotesFn = Callable[..., tuple]


def accepts(fn: Callable, name: str) -> bool:
    try:
        params = inspect.signature(fn).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(p.name == name or p.kind == p.VAR_KEYWORD for p in params)


class Worker:
    def __init__(self, store: Store, transcribe: TranscribeFn, notes: NotesFn,
                 templates: Callable[[], list[dict]] | None = None,
                 on_transcript: Callable[[str], None] | None = None):
        self.store = store
        self.transcribe = transcribe
        self.notes = notes
        self.templates = templates
        self.on_transcript = on_transcript
        self.q: queue.Queue[str | None] = queue.Queue()
        self.thread: threading.Thread | None = None
        self._queued: set[str] = set()
        self._lock = threading.Lock()

    def start(self) -> None:
        for rid in self.store.pending():
            self.store.update(rid, status="queued", error=None)
            self.enqueue(rid)
        self.thread = threading.Thread(target=self._run, name="oatmeal-worker", daemon=True)
        self.thread.start()

    def stop(self, timeout: float | None = 5) -> None:
        self.q.put(None)
        if self.thread:
            self.thread.join(timeout)

    def enqueue(self, rid: str) -> None:
        with self._lock:
            if rid in self._queued:
                return
            self._queued.add(rid)
        self.q.put(rid)

    def try_enqueue(self, rid: str) -> bool:
        """Enqueue unless a job for rid is already queued or running."""
        with self._lock:
            if rid in self._queued:
                return False
            self._queued.add(rid)
        self.q.put(rid)
        return True

    def busy(self, rid: str) -> bool:
        with self._lock:
            return rid in self._queued

    def jobs(self) -> list[str]:
        """Ids queued or running."""
        with self._lock:
            return list(self._queued)

    def idle(self) -> bool:
        with self._lock:
            return not self._queued

    def _run(self) -> None:
        while True:
            rid = self.q.get()
            if rid is None:
                return
            try:
                self.process(rid)
            except Exception as e:  # keep the worker alive; surface the error on the record
                if not self.store.exists(rid):  # deleted while it ran
                    continue
                log.error("job %s failed:\n%s", rid, traceback.format_exc())
                self.store.update(rid, status="error", error=f"{type(e).__name__}: {e}")
            finally:
                with self._lock:
                    self._queued.discard(rid)

    def process(self, rid: str) -> None:
        if not self.store.exists(rid):  # deleted while queued
            return
        meta = self.store.meta(rid)
        transcript = self.store.read_text(rid, "transcript.txt")
        if transcript is None:  # not yet transcribed (a restart mid-summary skips this)
            self.store.update(rid, status="transcribing", error=None)
            folder = self.store.dir(rid)
            system = folder / "system.m4a"
            lang = meta.get("language")
            kw = {"language": None if lang in (None, "", "auto") else lang} if accepts(self.transcribe, "language") else {}
            transcript = self.transcribe(folder / "mic.m4a", system if system.exists() else None, **kw)
            self.store.write_text(rid, "transcript.txt", transcript)
        if self.on_transcript:
            try:
                self.on_transcript(rid)
            except Exception:
                log.exception("after-transcript hook failed for %s", rid)

        user_notes = (self.store.read_text(rid, "user_notes.md") or "").strip() or None
        locked = meta.get("title") if meta.get("title_locked") else None
        if not transcript.strip():
            self.store.write_text(rid, "notes.md", user_notes_doc(locked, user_notes) if user_notes else "")
            self.store.remove(rid, "ai_notes.md")
            self.store.update(rid, status="done", error=None, template_used=None)
            return

        self.store.update(rid, status="summarizing", error=None)
        extra = {}
        if accepts(self.notes, "template"):
            extra["template"] = meta.get("template") or "auto"
        if accepts(self.notes, "templates") and self.templates:
            extra["templates"] = self.templates()
        if accepts(self.notes, "attendees"):
            extra["attendees"] = list(meta.get("attendees") or [])
        try:
            result = self.notes(transcript, float(meta.get("duration") or 0), user_notes, locked, **extra)
        except LLMUnavailable as e:
            log.warning("LLM unavailable for %s (%s); notes = %s", rid, e, "user notes" if user_notes else "transcript")
            self.store.write_text(rid, "notes.md", user_notes_doc(locked, user_notes) if user_notes else transcript)
            self.store.remove(rid, "ai_notes.md")
            self.store.update(rid, status="done", template_used=None)
            return
        title, notes = result[0], result[1]
        used = result[2] if len(result) > 2 else None
        now = self.store.meta(rid)
        if now.get("title_locked"):  # renamed by hand while the notes were being written
            notes = set_heading(notes, now.get("title") or "")
        self.store.write_text(rid, "notes.md", notes)
        if notes.strip():
            self.store.write_text(rid, "ai_notes.md", notes)  # the model's version, to tell edits apart
        else:
            self.store.remove(rid, "ai_notes.md")
        if title and not now.get("title_locked"):
            self.store.set_title(rid, title)
        self.store.update(rid, status="done", template_used=used)
