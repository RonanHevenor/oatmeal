"""Small JSON-backed collections next to the recordings: templates, recipes, folders, chats; plus search."""

from __future__ import annotations

import json
import os
import re
import secrets
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from . import templates as tpl
from .store import parse_started_at

CHAT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", name.casefold()).strip("_")[:32].strip("_")
    return s or "item"


def new_id(name: str) -> str:
    return f"{slug(name)}_{secrets.token_hex(2)}"


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


class Builtin(Exception):
    """Built-in items can't be changed."""


class JsonList:
    """A list of {"id", ...} dicts in one JSON file, with read-only built-ins in front."""

    builtins: list[dict] = []

    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.RLock()

    def custom(self) -> list[dict]:
        with self.lock:
            data = _read_json(self.path, [])
            return data if isinstance(data, list) else []

    def all(self) -> list[dict]:
        return [dict(b) for b in self.builtins] + [{**c, "builtin": False} for c in self.custom()]

    def get(self, iid: str) -> dict | None:
        return next((x for x in self.all() if x["id"] == iid), None)

    def _check(self, iid: str) -> None:
        if any(b["id"] == iid for b in self.builtins):
            raise Builtin(iid)

    def add(self, item: dict, name: str) -> dict:
        with self.lock:
            items = self.custom()
            taken = {x["id"] for x in self.all()}
            iid = new_id(name)
            while iid in taken:
                iid = new_id(name)
            items.append({"id": iid, **item})
            _write_json(self.path, items)
        return self.get(iid)

    def put(self, iid: str, item: dict) -> dict | None:
        self._check(iid)
        with self.lock:
            items = self.custom()
            for x in items:
                if x["id"] == iid:
                    x.update(item)
                    _write_json(self.path, items)
                    return self.get(iid)
        return None

    def delete(self, iid: str) -> bool:
        self._check(iid)
        with self.lock:
            items = self.custom()
            kept = [x for x in items if x["id"] != iid]
            if len(kept) == len(items):
                return False
            _write_json(self.path, kept)
            return True


class Templates(JsonList):
    builtins = tpl.BUILTINS

    def __init__(self, home: Path):
        super().__init__(Path(home) / "templates.json")

    def all(self) -> list[dict]:
        return [{"id": t["id"], "name": t["name"], "builtin": t["builtin"], "sections": t["sections"]}
                for t in super().all()]


BUILTIN_RECIPES = [
    {"id": "write_followup", "label": "Write follow-up email",
     "prompt": "Write a short follow-up email to the attendees recapping decisions and next steps.", "builtin": True},
    {"id": "tldr", "label": "TL;DR", "prompt": "Give me a TL;DR of this meeting in 3 bullets.", "builtin": True},
    {"id": "action_items", "label": "Action items", "prompt": "List every action item with its owner.",
     "builtin": True},
    {"id": "blind_spots", "label": "Blind spots",
     "prompt": "What risks, open questions or blind spots came up or were missed?", "builtin": True},
    {"id": "longer", "label": "Make notes longer",
     "prompt": "Rewrite the notes in more detail, keeping the same structure.", "builtin": True},
]


class Recipes(JsonList):
    builtins = BUILTIN_RECIPES

    def __init__(self, home: Path):
        super().__init__(Path(home) / "recipes.json")

    def all(self) -> list[dict]:
        return [{"id": r["id"], "label": r["label"], "prompt": r["prompt"], "builtin": r["builtin"]}
                for r in super().all()]


class Folders(JsonList):
    def __init__(self, home: Path):
        super().__init__(Path(home) / "folders.json")

    def all(self) -> list[dict]:
        return [{"id": f["id"], "name": f["name"]} for f in super().all()]


# ----- chats -----

class Chats:
    """<home>/chats/{id}.json: {id, title, note_id, created_at, updated_at, turns: [{role, content, at}]}."""

    TITLE_CHARS = 60
    PREVIEW_CHARS = 140

    def __init__(self, home: Path):
        self.dir = Path(home) / "chats"
        self.lock = threading.RLock()

    def _path(self, cid: str) -> Path | None:
        return self.dir / f"{cid}.json" if CHAT_ID_RE.match(cid or "") else None

    def get(self, cid: str) -> dict | None:
        p = self._path(cid)
        if p is None or not p.exists():
            return None
        with self.lock:
            data = _read_json(p, None)
        return data if isinstance(data, dict) else None

    def all(self) -> list[dict]:
        if not self.dir.is_dir():
            return []
        out = []
        with self.lock:
            for p in self.dir.glob("*.json"):
                data = _read_json(p, None)
                if isinstance(data, dict) and "id" in data:
                    out.append(data)
        return sorted(out, key=lambda c: c.get("updated_at") or "", reverse=True)

    def create(self, note_id: str | None, first_question: str, turns: list[dict] | None = None) -> dict:
        title = " ".join(first_question.split())
        if len(title) > self.TITLE_CHARS:
            title = title[:self.TITLE_CHARS - 1].rstrip() + "…"
        at = now_iso()
        chat = {"id": str(uuid.uuid4()), "title": title, "note_id": note_id, "created_at": at, "updated_at": at,
                "turns": [{"role": t["role"], "content": t["content"], "at": at} for t in (turns or [])]}
        with self.lock:
            _write_json(self._path(chat["id"]), chat)
        return chat

    def append(self, cid: str, question: str, answer: str) -> dict:
        with self.lock:
            chat = self.get(cid)
            at = now_iso()
            chat["turns"] += [{"role": "user", "content": question, "at": at},
                              {"role": "assistant", "content": answer, "at": at}]
            chat["updated_at"] = at
            _write_json(self._path(cid), chat)
            return chat

    def delete(self, cid: str) -> bool:
        p = self._path(cid)
        with self.lock:
            if p is None or not p.exists():
                return False
            p.unlink()
            return True

    def find_by_history(self, note_id: str | None, history: list[dict]) -> dict | None:
        """The chat an old client (sending its own history, no chat_id) is continuing, if any."""
        if not history:
            return None
        want = [(h["role"], h["content"].strip()) for h in history]
        for c in self.all():
            if c.get("note_id") != note_id:
                continue
            have = [(t["role"], t["content"].strip()) for t in c.get("turns", [])]
            if have and have == want[-len(have):] and len(have) == len(want):
                return c
        return None

    def preview(self, chat: dict) -> str:
        answer = next((t["content"] for t in reversed(chat.get("turns", [])) if t["role"] == "assistant"), "")
        text = " ".join(plain_markdown(answer).split())
        return text if len(text) <= self.PREVIEW_CHARS else text[:self.PREVIEW_CHARS - 1].rstrip() + "…"


# ----- search -----

_STAMP_LINE = re.compile(r"^\s*\[\d+:\d{2}(?::\d{2})?\]\s*(?:(?:Me|Them):\s*)?")
_MD_PREFIX = re.compile(r"^\s*(?:#{1,6}\s+|[-*+]\s+(?:\[[ xX]\]\s+)?|\d+[.)]\s+|>\s*)")


def plain_markdown(md: str) -> str:
    lines = []
    for line in md.splitlines():
        line = _MD_PREFIX.sub("", line)
        line = re.sub(r"(\*\*|__|`)", "", line)
        line = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"\1", line)
        if re.fullmatch(r"\s*(-{3,}|\*{3,}|_{3,})\s*", line):
            continue
        lines.append(line.strip())
    return "\n".join(x for x in lines if x)


def plain_transcript(text: str) -> str:
    return "\n".join(_STAMP_LINE.sub("", line).strip() for line in text.splitlines() if line.strip())


def query_words(q: str) -> list[str]:
    return [w.casefold() for w in q.split() if w.strip()]


def matches(text: str, words: list[str]) -> bool:
    low = text.casefold()
    return bool(words) and all(w in low for w in words)


def snippet(text: str, words: list[str], size: int = 120) -> str:
    """About `size` characters of text around the first hit, cut at word boundaries."""
    flat = " ".join(text.split())
    if len(flat) <= size:
        return flat
    low = flat.casefold()
    hits = [low.find(w) for w in words if low.find(w) >= 0]
    at = min(hits) if hits else 0
    start = max(0, at - size // 3)
    end = min(len(flat), start + size)
    start = max(0, end - size)
    if start > 0 and flat[start - 1] != " ":  # don't start mid-word
        sp = flat.find(" ", start, at)
        start = sp + 1 if sp != -1 else start
    if end < len(flat) and flat[end] != " ":  # don't end mid-word
        sp = flat.rfind(" ", at, end)
        end = sp if sp > at else end
    out = flat[start:end].strip()
    return ("…" if start > 0 else "") + out + ("…" if end < len(flat) else "")


FIELDS = ("title", "notes", "user_notes", "transcript")


def search(store, q: str, limit: int = 30) -> list[dict]:
    words = query_words(q)
    if not words:
        return []
    found = []
    for m in store.all():
        rid = m.get("id")
        if not store.exists(rid):
            continue
        texts = {
            "title": m.get("title") or "",
            "notes": lambda: plain_markdown(store.read_text(rid, "notes.md") or ""),
            "user_notes": lambda: plain_markdown(store.read_text(rid, "user_notes.md") or ""),
            "transcript": lambda: plain_transcript(store.read_text(rid, "transcript.txt") or ""),
        }
        for rank, field in enumerate(FIELDS):
            text = texts[field]
            text = text() if callable(text) else text
            if matches(text, words):
                found.append((rank, m, field, snippet(text, words)))
                break

    def when(m):
        try:
            return parse_started_at(m["started_at"]).timestamp()
        except (ValueError, KeyError):
            return 0.0

    found.sort(key=lambda x: (x[0], -when(x[1])))
    return [{"id": m["id"], "title": m.get("title"), "started_at": m.get("started_at"), "status": m.get("status"),
             "folder": m.get("folder"), "match": field, "snippet": snip}
            for _, m, field, snip in found[:max(0, limit)]]
