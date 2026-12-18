"""Notes in two passes, which beat one call and JSON extraction against Granola (see eval/):
1. thorough Markdown notes on each ~12-minute slice of the transcript, so the middle and end of a long
   meeting get as much attention as the start;
2. one call that merges the slice notes into themed, Granola-style notes to a word budget.
Commitments are pulled out in pass 1 with a verbatim quote and kept only if the quote is in the transcript.
"""

from __future__ import annotations

import logging
import math
import re

import httpx
from rapidfuzz import fuzz

from . import prompts
from . import templates as tpl
from .store import parse_started_at

log = logging.getLogger(__name__)

CTX_CAP = 49152
CTX_HEADROOM = 8192  # room for the reply
CTX_BUCKETS = (8192, 16384, 32768, 49152)  # few sizes, so Ollama rarely reloads the model
SLICE_MINUTES = 12
MIN_WORDS = 25  # below this a recording gets a transcript but no notes
TEMPERATURE = 0.2


def tokens(text: str) -> int:
    return math.ceil(len(text) / 3.5)


def num_ctx_for(prompt_chars: int) -> int:
    need = math.ceil(prompt_chars / 3.5) + CTX_HEADROOM
    return min(CTX_CAP, next((b for b in CTX_BUCKETS if b >= need), CTX_CAP))


class LLMUnavailable(RuntimeError):
    """Ollama could not be reached."""


class Ollama:
    def __init__(self, url: str = "http://127.0.0.1:11434", timeout: float = 1800,
                 transport: httpx.BaseTransport | None = None):
        self.url = url.rstrip("/")
        self.client = httpx.Client(timeout=httpx.Timeout(timeout, connect=5), transport=transport)

    def chat(self, model: str, messages: list[dict], fmt: dict | None = None, think: bool | None = None,
             temperature: float = TEMPERATURE) -> str:
        chars = sum(len(m["content"]) for m in messages)
        body: dict = {
            "model": model,
            "messages": messages,
            "stream": False,
            "options": {"temperature": temperature, "num_ctx": num_ctx_for(chars)},
        }
        if fmt is not None:
            body["format"] = fmt
        if think is not None:
            body["think"] = think
        try:
            r = self.client.post(f"{self.url}/api/chat", json=body)
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            raise LLMUnavailable(str(e)) from e
        r.raise_for_status()
        data = r.json()
        if data.get("done_reason") == "length":
            log.warning("LLM reply hit the context limit (num_ctx=%s)", body["options"]["num_ctx"])
        return data["message"]["content"]


# ---------- helpers ----------

_STAMP = re.compile(r"^\[(?:(\d+):)?(\d+):(\d{2})\]\s*")
_LABEL = re.compile(r"^(?:Me|Them):\s*")


def plain_text(transcript: str) -> str:
    """Transcript without timestamps/labels, for fuzzy matching quotes."""
    out = []
    for line in transcript.splitlines():
        line = _LABEL.sub("", _STAMP.sub("", line.strip()))
        if line:
            out.append(line)
    return " ".join(out)


def last_timestamp(transcript: str) -> float:
    secs = 0.0
    for line in transcript.splitlines():
        m = _STAMP.match(line)
        if m:
            secs = int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
    return secs


def time_slices(transcript: str, duration_s: float, minutes: float = SLICE_MINUTES) -> list[str]:
    """Consecutive slices of about `minutes` each (by line count), never splitting a line."""
    lines = [line for line in transcript.splitlines() if line.strip()]
    n = max(1, min(len(lines), round(duration_s / 60 / minutes)))
    size = math.ceil(len(lines) / n) if lines else 1
    return ["\n".join(lines[i:i + size]) for i in range(0, len(lines), size)]


def span_of(part: str) -> str:
    stamps = re.findall(r"^\[([\d:]+)\]", part, re.M)
    return f"{stamps[0]}–{stamps[-1]}" if stamps else ""


_ACTION = re.compile(r"^\s*-?\s*ACTION:\s*(.+?)\s*\|\s*(.*?)\s*\|\s*[“\"](.+?)[”\"]\s*$", re.M)


def pull_actions(notes: str) -> tuple[str, list[dict]]:
    """Split `ACTION: task | owner | “quote”` lines out of slice notes."""
    actions = []
    for task, owner, quote in _ACTION.findall(notes):
        owner = owner.strip()
        actions.append({"task": task.strip(), "quote": quote.strip(),
                        "owner": None if owner.casefold() in ("", "?", "none", "null", "unknown", "n/a") else owner})
    rest = _ACTION.sub("", notes)
    rest = re.sub(r"^\s*(#+\s*)?(Commitments|Action items)\s*:?\s*$", "", rest, flags=re.M | re.I)
    return re.sub(r"\n{3,}", "\n\n", rest).strip(), actions


def _key(s: str) -> str:
    return re.sub(r"[^\w]+", " ", s.casefold()).strip()


def verify_actions(actions: list[dict], transcript: str, threshold: float = 80) -> list[dict]:
    """Keep commitments whose quote is (fuzzily) in the transcript; drop duplicates."""
    haystack = _key(plain_text(transcript))
    kept, seen = [], set()
    for a in actions:
        q, k = _key(a.get("quote", "")), _key(a["task"])
        if len(q) >= 8 and k not in seen and fuzz.partial_ratio(q, haystack) >= threshold:
            seen.add(k)
            kept.append(a)
    return kept


def word_budget(duration_s: float) -> int:
    """Granola lands around 650-850 words for 30-60 minutes; short recordings get short notes."""
    return int(max(80, min(850, 18 * duration_s / 60 + 100)))


def clean_notes(md: str, fallback_title: str) -> str:
    md = md.strip()
    md = re.sub(r"^```(?:markdown|md)?\s*\n(.*?)\n```\s*$", r"\1", md, flags=re.S).strip()
    i = md.find("#")
    if i > 0:
        md = md[i:]
    elif i < 0:
        md = f"# {fallback_title or 'Notes'}\n\n{md}"
    if md.startswith("##"):  # model skipped the H1
        md = f"# {fallback_title or 'Notes'}\n\n{md}"
    md = re.sub(r"\n{3,}", "\n\n", md)
    return md.strip() + "\n"


def title_of(md: str) -> str:
    m = re.match(r"#\s+(.+)", md)
    return m.group(1).strip() if m else ""


def set_heading(md: str, title: str) -> str:
    """Make the notes' first "# " line the given title."""
    title = " ".join(title.split())
    if not title:
        return md
    if re.match(r"#\s", md):
        return re.sub(r"^#\s.*", lambda _: f"# {title}", md, count=1)
    return f"# {title}\n\n{md}"


def user_notes_doc(title: str | None, user_notes: str) -> str:
    """Notes made of the person's own notes alone (too little transcript, or no LLM)."""
    return f"# {title or 'Notes'}\n\n{user_notes.strip()}\n"


# Models that think by default. Thinking is off for both steps: with a JSON `format` gemma4 (Ollama MLX
# runner) thinks for minutes or never returns, and the write step gains nothing from it.
THINKING_PREFIXES = ("qwen3", "gemma4", "deepseek-r1", "gpt-oss")


def think_param(model: str) -> bool | None:
    return False if model.casefold().startswith(THINKING_PREFIXES) else None


# ---------- pipeline ----------

def slice_notes(client: Ollama, transcript: str, duration_s: float, model: str) -> tuple[list[str], list[dict]]:
    slices = time_slices(transcript, duration_s)
    parts, actions = [], []
    for i, part in enumerate(slices):
        span = span_of(part)
        messages = [
            {"role": "system", "content": prompts.SLICE_SYSTEM},
            {"role": "user", "content": prompts.SLICE_USER.format(
                which=f"part {i + 1} of {len(slices)} ({span})" if len(slices) > 1 else "the whole meeting",
                transcript=part)},
        ]
        notes, found = pull_actions(client.chat(model, messages, think=think_param(model)))
        label = f"## Part {i + 1} of {len(slices)}" + (f" ({span})" if span else "")
        parts.append(f"{label}\n{notes}" if len(slices) > 1 else notes)
        actions += found
    return parts, verify_actions(actions, transcript)


_NEXT_STEPS = re.compile(r"^(next steps?|action items?|actions|to-?dos?|follow-?ups?)( and next steps)?$", re.I)


def template_sections(template: dict | None) -> list[dict]:
    """Sections the writer fills; a next-steps section is left to the verified commitments."""
    out = []
    for s in (template or {}).get("sections") or []:
        heading = " ".join(str(s.get("heading") or "").split()).lstrip("#").strip()
        if heading and not _NEXT_STEPS.match(heading):
            out.append({"heading": heading, "guidance": " ".join(str(s.get("guidance") or "").split())})
    return out


def combine(client: Ollama, parts: list[str], actions: list[dict], duration_s: float, model: str,
            user_notes: str | None = None, template: dict | None = None) -> str:
    words = word_budget(duration_s)
    sections = template_sections(template)
    if sections:
        # heading and guidance on separate lines so the guidance never gets copied into the heading
        listed_sections = "\n".join(f"  ### {s['heading']}" + (f"\n    (what goes here: {s['guidance']})" if s["guidance"] else "")
                                    for s in sections)
        structure = {"structure_format": prompts.TEMPLATE_FORMAT,
                     "structure_rule": prompts.TEMPLATE_RULE.format(sections=listed_sections)}
        grouping, placement = prompts.TEMPLATE_GROUPING, prompts.TEMPLATE_PLACEMENT
    else:
        structure = {"structure_format": prompts.THEMES_FORMAT, "structure_rule": prompts.THEMES_RULE}
        grouping, placement = prompts.THEMES_GROUPING, prompts.THEMES_PLACEMENT
    if actions:
        listed = "\n".join(f"- {a['task']}" + (f" — {a['owner']}" if a["owner"] else "") for a in actions)
    else:
        listed = "(none: leave out Next steps)"
    messages = [
        {"role": "system", "content": prompts.WRITE_SYSTEM.format(words=words, **structure)},
        {"role": "user", "content": prompts.WRITE_USER.format(
            minutes=max(1, round(duration_s / 60)), words=words, min_words=int(words * 0.7),
            parts="\n\n".join(parts), actions=listed, grouping=grouping,
            user_notes=prompts.USER_NOTES.format(user_notes=user_notes.strip(), placement=placement)
            if user_notes else "")},
    ]
    md = client.chat(model, messages, think=think_param(model))
    return strip_guidance(md, sections)


def strip_guidance(md: str, sections: list[dict]) -> str:
    """If the model copied a template's guidance into a heading ("### Updates — Progress and…"), keep just the heading."""
    if not sections:
        return md
    out = []
    for line in md.splitlines():
        m = re.match(r"^(#{2,4})\s+(.*)$", line)
        if m:
            for sec in sections:
                h = sec["heading"]
                rest = m.group(2)
                if rest.lower().startswith(h.lower()) and len(rest) > len(h) and rest[len(h):].lstrip()[:1] in ("—", "-", ":", "–", "("):
                    line = f"{m.group(1)} {h}"
                    break
        out.append(line)
    return "\n".join(out) + ("\n" if md.endswith("\n") else "")


PICK_START_CHARS = 6000


def pick_template(client: Ollama, model: str, transcript: str, templates: list[dict],
                  title: str | None = None, attendees: list[str] | None = None) -> str:
    """One short call on the start of the transcript: which template fits. Falls back to "general"."""
    ids = [t["id"] for t in templates]
    if not ids:
        return tpl.FALLBACK
    listed = "\n".join(f"- {t['id']}: {t['name']} — " + ", ".join(s.get("heading", "") for s in t.get("sections", []))
                       for t in templates)
    start = transcript.strip()[:PICK_START_CHARS]
    messages = [
        {"role": "system", "content": prompts.PICK_SYSTEM},
        {"role": "user", "content": prompts.PICK_USER.format(
            title=title or "(none)", attendees=", ".join(attendees or []) or "(not given)", start=start,
            templates=listed)},
    ]
    fmt = {"type": "object", "properties": {"template": {"type": "string", "enum": ids}}, "required": ["template"]}
    reply = client.chat(model, messages, fmt=fmt, think=think_param(model), temperature=0)
    try:
        import json

        choice = json.loads(reply).get("template")
    except (ValueError, AttributeError):
        m = re.search(r"[\w-]+", reply or "")
        choice = m.group(0) if m else None
    if choice in ids:
        return choice
    return tpl.FALLBACK if tpl.FALLBACK in ids else ids[0]


def resolve_template(client: Ollama, model: str, transcript: str, template, templates: list[dict] | None,
                     title: str | None, attendees: list[str] | None) -> dict | None:
    """template: None (free themes), "auto", a template id, or a template dict."""
    if template is None:
        return None
    if isinstance(template, dict):
        return template
    pool = templates if templates is not None else tpl.BUILTINS
    if template == tpl.AUTO:
        template = pick_template(client, model, transcript, pool, title, attendees)
    return tpl.find(pool, template) or tpl.find(tpl.BUILTINS, tpl.FALLBACK)


def summarize(transcript: str, duration_s: float | None, model: str,
              client: Ollama | None = None, url: str = "http://127.0.0.1:11434",
              user_notes: str | None = None, title: str | None = None, template=None,
              templates: list[dict] | None = None, attendees: list[str] | None = None) -> tuple[str, str, dict]:
    """Returns (title, notes_md, details). Raises LLMUnavailable if Ollama is down.
    user_notes: what the person typed during the meeting; the notes are built around them.
    title: a title the person chose; it heads the notes and is returned as the title.
    template: None (themed sections), "auto" (picked by the LLM from `templates`), an id or a template dict.
    details["template"] is the id of the template used (None without one)."""
    user_notes = (user_notes or "").strip() or None
    title = (title or "").strip() or None
    if len(re.findall(r"\w+", plain_text(transcript))) < MIN_WORDS:  # too little said to write notes about
        notes = user_notes_doc(title, user_notes) if user_notes else ""
        return title or "", notes, {"parts": [], "action_items": [], "template": None}
    client = client or Ollama(url)
    if not duration_s:
        duration_s = last_timestamp(transcript) or 60
    chosen = resolve_template(client, model, transcript, template, templates, title, attendees)
    parts, actions = slice_notes(client, transcript, duration_s, model)
    notes = clean_notes(combine(client, parts, actions, duration_s, model, user_notes, chosen), title or "Notes")
    if title:
        notes = set_heading(notes, title)
    return title_of(notes), notes, {"parts": parts, "action_items": actions,
                                    "template": chosen.get("id") if chosen else None}


# ---------- ask ----------

ASK_HISTORY = 12  # most recent turns kept


def _history(history: list[dict] | None) -> list[dict]:
    out = [{"role": h["role"], "content": str(h["content"])} for h in (history or [])
           if h.get("role") in ("user", "assistant") and str(h.get("content") or "").strip()]
    return out[-ASK_HISTORY:]


def _budget_chars(*fixed: str) -> int:
    """Characters of context left for meeting material once the fixed text and reply room are counted."""
    return max(4000, int((CTX_CAP - CTX_HEADROOM) * 3.5) - sum(len(f) for f in fixed) - 2000)


def trim_middle(text: str, limit: int) -> str:
    """Keep the start and end of text within limit characters, cutting whole lines from the middle."""
    if len(text) <= limit:
        return text
    marker = "\n[… middle of the transcript left out …]\n"
    lines = text.splitlines()
    head, tail = [], []
    used = len(marker)
    i, j = 0, len(lines) - 1
    while i <= j:
        take_head = len(head) <= len(tail)
        line = lines[i] if take_head else lines[j]
        if used + len(line) + 1 > limit:
            break
        used += len(line) + 1
        if take_head:
            head.append(line)
            i += 1
        else:
            tail.append(line)
            j -= 1
    return "\n".join(head) + marker + "\n".join(reversed(tail))


def _date(started_at: str | None) -> str:
    try:
        dt = parse_started_at(started_at or "")
    except ValueError:
        return started_at or "unknown"
    return (f"{dt.strftime('%A %B')} {dt.day}, {dt.year}, "
            f"{dt.hour % 12 or 12}:{dt.minute:02d} {'AM' if dt.hour < 12 else 'PM'}")


def ask_meeting(client: Ollama, model: str, question: str, meta: dict, transcript: str,
                notes: str | None = None, user_notes: str | None = None,
                history: list[dict] | None = None) -> str:
    """Answer a question about one meeting, from its notes and transcript only."""
    hist = _history(history)
    attendees = ", ".join(meta.get("attendees") or []) or "not given"
    head = prompts.ASK_MEETING_CONTEXT.format(
        title=meta.get("title") or "Untitled", date=_date(meta.get("started_at")), attendees=attendees,
        user_notes=(user_notes or "").strip() or "(none)", notes=(notes or "").strip() or "(none yet)",
        transcript="")
    room = _budget_chars(prompts.ASK_MEETING_SYSTEM, head, question, *(h["content"] for h in hist))
    context = prompts.ASK_MEETING_CONTEXT.format(
        title=meta.get("title") or "Untitled", date=_date(meta.get("started_at")), attendees=attendees,
        user_notes=(user_notes or "").strip() or "(none)", notes=(notes or "").strip() or "(none yet)",
        transcript=trim_middle(transcript.strip(), room))
    messages = [{"role": "system", "content": prompts.ASK_MEETING_SYSTEM + "\n\n" + context},
                *hist, {"role": "user", "content": question.strip()}]
    return client.chat(model, messages, think=think_param(model), temperature=0.3).strip()


def ask_library(client: Ollama, model: str, question: str, meetings: list[tuple[dict, str]],
                history: list[dict] | None = None) -> tuple[str, list[str]]:
    """Answer across meetings [(meta, notes_md)], newest first. Returns (answer, ids put in context)."""
    hist = _history(history)
    room = _budget_chars(prompts.ASK_LIBRARY_SYSTEM, question, *(h["content"] for h in hist))
    blocks, used = [], []
    for meta, notes in meetings:
        block = prompts.ASK_LIBRARY_MEETING.format(
            id=meta.get("id"), title=meta.get("title") or "Untitled", date=_date(meta.get("started_at")),
            notes=notes.strip())
        if len(block) > room:
            if not blocks:  # always include the newest meeting, cut to fit
                blocks.append(block[:room])
                used.append(meta["id"])
            break
        room -= len(block)
        blocks.append(block)
        used.append(meta["id"])
    context = "\n\n".join(blocks) or "(no meetings yet)"
    messages = [{"role": "system", "content": prompts.ASK_LIBRARY_SYSTEM + "\n\n" + context},
                *hist, {"role": "user", "content": question.strip()}]
    return client.chat(model, messages, think=think_param(model), temperature=0.3).strip(), used


def ask_live(client: Ollama, model: str, question: str, transcript: str, now_s: float,
             title: str | None = None, user_notes: str | None = None,
             history: list[dict] | None = None) -> str:
    """Answer during a meeting from the transcript so far. now_s: time of the latest line (the meeting's "now")."""
    from .transcribe import stamp

    hist = _history(history)
    now = stamp(now_s).strip("[]")

    def context(t: str) -> str:
        return prompts.ASK_LIVE_CONTEXT.format(title=title or "Untitled", now=now,
                                               user_notes=(user_notes or "").strip() or "(none)", transcript=t)

    room = _budget_chars(prompts.ASK_LIVE_SYSTEM, context(""), question, *(h["content"] for h in hist))
    body = transcript.strip() or "(nothing transcribed yet)"
    messages = [{"role": "system", "content": prompts.ASK_LIVE_SYSTEM + "\n\n" + context(trim_middle(body, room))},
                *hist, {"role": "user", "content": question.strip()}]
    return client.chat(model, messages, think=think_param(model), temperature=0.3).strip()
