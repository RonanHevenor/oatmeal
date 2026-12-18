"""Folder-per-recording storage: <home>/<YYYY-MM-DD HHMM> <title or short id>/meta.json + audio + text."""

from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import BinaryIO

ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
ACTIVE = ("queued", "transcribing", "summarizing")
STATUSES = ACTIVE + ("done", "error")
_BAD_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')


def parse_started_at(value: str) -> datetime:
    return datetime.fromisoformat(value.strip().replace("Z", "+00:00"))


def folder_prefix(started_at: str) -> str:
    return parse_started_at(started_at).strftime("%Y-%m-%d %H%M")


def safe_title(title: str, limit: int = 80) -> str:
    t = _BAD_CHARS.sub(" ", title)
    t = " ".join(t.split()).strip(" .")
    return t[:limit].rstrip(" .")


class Store:
    def __init__(self, home: Path):
        self.home = Path(home)
        self.home.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self._dirs: dict[str, Path] = {}
        self._scan()

    def _scan(self) -> None:
        for partial in self.home.glob("*.partial"):  # interrupted upload
            shutil.rmtree(partial, ignore_errors=True)
        for meta in self.home.glob("*/meta.json"):
            if meta.parent.name.startswith("."):  # .trash and other hidden folders
                continue
            try:
                rid = json.loads(meta.read_text())["id"]
            except (OSError, ValueError, KeyError):
                continue
            self._dirs[rid] = meta.parent

    # ----- reads -----

    def exists(self, rid: str) -> bool:
        return rid in self._dirs

    def dir(self, rid: str) -> Path:
        return self._dirs[rid]

    def meta(self, rid: str) -> dict:
        with self.lock:
            return json.loads((self._dirs[rid] / "meta.json").read_text())

    def read_text(self, rid: str, name: str) -> str | None:
        with self.lock:
            p = self._dirs[rid] / name
            return p.read_text(encoding="utf-8") if p.exists() else None

    def all(self) -> list[dict]:
        with self.lock:
            metas = [self.meta(r) for r in list(self._dirs)]

        def key(m):
            try:
                return parse_started_at(m["started_at"]).timestamp()
            except (ValueError, KeyError):
                return 0.0

        return sorted(metas, key=key, reverse=True)

    def pending(self) -> list[str]:
        """Unfinished jobs in upload order (for re-queue on boot)."""
        with self.lock:
            metas = [self.meta(r) for r in self._dirs]
        metas = [m for m in metas if m.get("status") in ACTIVE]
        return [m["id"] for m in sorted(metas, key=lambda m: m.get("created_at", 0))]

    # ----- writes -----

    def _write_meta(self, folder: Path, meta: dict) -> None:
        tmp = folder / "meta.json.tmp"
        tmp.write_text(json.dumps(meta, indent=2, ensure_ascii=False))
        os.replace(tmp, folder / "meta.json")

    def _unique(self, name: str, current: Path | None = None) -> Path:
        path = self.home / name
        n = 2
        while path.exists() and path != current:
            path = self.home / f"{name} ({n})"
            n += 1
        return path

    def create(self, rid: str, started_at: str, duration: float, device: str,
               mic: BinaryIO, system: BinaryIO | None = None, title: str | None = None,
               attendees: list[str] | None = None, user_notes: str | None = None,
               **extra) -> tuple[dict, bool]:
        """Returns (meta, created). Re-creating an existing id is a no-op.
        A title given here is the person's own: it is locked against the LLM title."""
        title = (title or "").strip() or None
        with self.lock:
            if rid in self._dirs:
                return self.meta(rid), False
            folder = self._unique(f"{folder_prefix(started_at)} {safe_title(title or '') or rid[:8]}")
            partial = folder.with_name(folder.name + ".partial")
            shutil.rmtree(partial, ignore_errors=True)
            partial.mkdir(parents=True)
        try:
            # Copy uploads outside the lock; they can be large.
            with open(partial / "mic.m4a", "wb") as f:
                shutil.copyfileobj(mic, f, 1 << 20)
            if system is not None:
                with open(partial / "system.m4a", "wb") as f:
                    shutil.copyfileobj(system, f, 1 << 20)
        except BaseException:
            shutil.rmtree(partial, ignore_errors=True)
            raise
        meta = {
            "id": rid, "title": None, "status": "queued", "error": None,
            "started_at": started_at, "duration": float(duration), "device": device,
            "has_system": system is not None, "created_at": time.time(),
            "attendees": list(attendees or []),
            **extra,
        }
        if title:
            meta.update(title=title, title_locked=True)
        if user_notes and user_notes.strip():
            (partial / "user_notes.md").write_text(user_notes, encoding="utf-8")
        self._write_meta(partial, meta)
        with self.lock:
            if rid in self._dirs:  # lost a race with a concurrent identical upload
                shutil.rmtree(partial, ignore_errors=True)
                return self.meta(rid), False
            folder = self._unique(folder.name)
            os.replace(partial, folder)
            self._dirs[rid] = folder
        return meta, True

    def update(self, rid: str, **fields) -> dict:
        with self.lock:
            meta = self.meta(rid)
            meta.update(fields)
            self._write_meta(self._dirs[rid], meta)
            return meta

    def write_text(self, rid: str, name: str, text: str) -> None:
        with self.lock:
            p = self._dirs[rid] / name
            tmp = p.with_name(p.name + ".tmp")
            tmp.write_text(text, encoding="utf-8")
            os.replace(tmp, p)

    def remove(self, rid: str, name: str) -> None:
        with self.lock:
            (self._dirs[rid] / name).unlink(missing_ok=True)

    def set_title(self, rid: str, title: str) -> dict:
        """Store the title and rename the folder to '<prefix> <title>'."""
        with self.lock:
            meta = self.meta(rid)
            clean = safe_title(title)
            if clean:
                old = self._dirs[rid]
                new = self._unique(f"{folder_prefix(meta['started_at'])} {clean}", current=old)
                if new != old:
                    os.replace(old, new)
                    self._dirs[rid] = new
            return self.update(rid, title=title.strip() or None)

    def trash(self, rid: str) -> Path:
        """Move the recording's folder into <home>/.trash/ and forget it. Nothing is deleted."""
        with self.lock:
            folder = self._dirs[rid]
            bin_ = self.home / ".trash"
            bin_.mkdir(exist_ok=True)
            dest = bin_ / folder.name
            n = 2
            while dest.exists():
                dest = bin_ / f"{folder.name} ({n})"
                n += 1
            os.replace(folder, dest)
            del self._dirs[rid]
            return dest
