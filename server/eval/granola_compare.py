"""Compare note-writing strategies against Granola on (granola.md, transcript.txt) pairs.

usage: python eval/granola_compare.py <eval-dir> <out-dir> [--writer gemma4:26b-mlx] [--judge qwen3.8:27b-mlx]

Variants
  A  current production pipeline (oatmeal_server.summarize; since 2026-12-17 the slice-notes pipeline,
     which was D below; earlier it was JSON extraction -> write)
  B  one call: transcript -> notes
  C  two calls, Granola-shaped: themed extraction with detail -> write to a word budget
  D  notes per ~12-minute slice -> combine to a word budget (won; now production)

Results 2026-12-17, 4 Trailblazers episodes (29-54 min), writer gemma4:26b-mlx, judge qwen3.8:27b-mlx:
  variant        words  support  coverage of Granola's facts
  granola         750    0.97     -
  A (old)         250    0.97    0.25
  B               470    0.99    0.30
  C               340    0.97    0.30
  D               750    0.99    0.49
  production      660    0.98    0.39  (D's pipeline with fewer quotes; same episodes, rerun: run-to-run
                                         noise on 4 episodes is about ±0.1)
Granola also saw the host's typed notes, so full coverage isn't reachable from the transcript alone.

Scores (judge model, JSON, thinking off)
  coverage      share of Granola's atomic facts that also appear in our notes (yes = 1, partial = .5)
  support       share of our bullets the transcript supports (Granola's bullets scored the same way)
  + shape stats: words, sections, bullets, sub-bullets, numbers, quotes
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from oatmeal_server import summarize as S  # noqa: E402


def parse_json(text: str) -> dict:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return json.loads(re.search(r"\{.*\}", text, re.S).group(0))

# ---------- variant prompts ----------

STYLE = """\
Write in the style of Granola meeting notes:
- Start with "# <Title>" (at most 6 words, specific), then one or two plain sentences saying what the
  meeting was and who was in it.
- Then 3-6 sections, each "### <Theme>": a specific, descriptive heading (it may be a compound like
  "Pricing: Annual vs Monthly"). Group by theme, not by chronology.
- Under each heading, top-level bullets for the main points, with indented sub-bullets ("  - ") for the
  supporting specifics: numbers, names, examples, reasons, and short distinctive quotes in “curly quotes”.
- Bullets are telegraphic fragments: no subject when obvious, no filler, no adjectives of praise.
  Colons, semicolons and em dashes are fine. Refer to people by first name once they are known.
- Keep every concrete specific that matters: figures, dates, names, decisions, commitments.
- "### Next steps" at the end only if someone explicitly committed to or was asked to do something:
  "- [ ] task — Name" (omit the name if none is spoken). Never invent tasks, owners or dates.
- No preamble, no closing remarks, no timestamps, no "Speaker 1", no code fences, no bold.
- Length: about {words} words."""

ASR = """\
The transcript is automatic speech recognition output: silently fix obvious mishearings (names, products,
homophones) when the right word is clear from context; never guess numbers. Speakers are unlabeled unless
lines say "Me:" or "Them:"; attribute statements only when a name makes the speaker clear."""

B_SYSTEM = "You turn raw meeting transcripts into excellent notes. You never invent facts.\n\n" + ASR

B_USER = """{style}

<transcript>
{transcript}
</transcript>

Now write the notes for the transcript above, following the style exactly. Use only what is in the
transcript. Start with "# "."""

C_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "overview": {"type": "string"},
        "people": {"type": "array", "items": {"type": "string"}},
        "themes": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "points": {"type": "array", "items": {
                    "type": "object",
                    "properties": {
                        "point": {"type": "string"},
                        "details": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["point", "details"]}},
            },
            "required": ["name", "points"]}},
        "action_items": {"type": "array", "items": {
            "type": "object",
            "properties": {"task": {"type": "string"}, "owner": {"type": ["string", "null"]},
                           "quote": {"type": "string"}},
            "required": ["task", "owner", "quote"]}},
    },
    "required": ["title", "overview", "people", "themes", "action_items"],
}

C_EXTRACT_SYSTEM = "You extract everything worth keeping from meeting transcripts. You never invent facts.\n\n" + ASR

C_EXTRACT_USER = """Extract the substance of this meeting as JSON.

- title: at most 6 words, specific. overview: 1-2 sentences on what the meeting was and who was in it.
- people: names actually spoken, with role if stated.
- themes: 3-7 themes that organise the whole meeting (not chronological). For each, points: every
  substantive claim, story, decision, reason or plan, as a terse clause. details: the specifics that make
  the point concrete: numbers, names, examples, causes, and short verbatim quotes in “curly quotes”.
  Be exhaustive: someone who missed the meeting should not miss anything that matters. Skip small talk,
  sponsor reads and housekeeping.
- action_items: only explicit commitments or requests; owner only if a name is spoken; quote verbatim.

<transcript>
{transcript}
</transcript>

Reminder: exhaustive themes with concrete details; never guess numbers; no invented owners. JSON only."""

C_WRITE_USER = """{style}

Write the notes from this extraction. Merge, trim and order for a reader; drop anything trivial so the
notes fit the length. Use only what is in the extraction.

{extraction}

Start with "# "."""


def word_budget(minutes: float) -> int:
    return int(max(250, min(850, 18 * minutes + 150)))


def variant_a(client, transcript, minutes, model):
    _, notes, _ = S.summarize(transcript, minutes * 60, model, client=client)
    return notes


def variant_b(client, transcript, minutes, model):
    style = STYLE.format(words=word_budget(minutes))
    msgs = [{"role": "system", "content": B_SYSTEM},
            {"role": "user", "content": B_USER.format(style=style, transcript=transcript)}]
    return S.clean_notes(client.chat(model, msgs, think=S.think_param(model)), "Meeting")


def variant_c(client, transcript, minutes, model):
    msgs = [{"role": "system", "content": C_EXTRACT_SYSTEM},
            {"role": "user", "content": C_EXTRACT_USER.format(transcript=transcript)}]
    ex = parse_json(client.chat(model, msgs, fmt=C_SCHEMA, think=S.think_param(model)))
    ex["action_items"] = [a for a in ex.get("action_items", [])
                          if S.fuzz.partial_ratio(S._key(a.get("quote", "")), S._key(transcript)) >= 80]
    for a in ex["action_items"]:
        a.pop("quote", None)
    msgs = [{"role": "user", "content": C_WRITE_USER.format(
        style=STYLE.format(words=word_budget(minutes)), extraction=json.dumps(ex, ensure_ascii=False, indent=1))}]
    return S.clean_notes(client.chat(model, msgs, think=S.think_param(model)), ex.get("title") or "Meeting")


D_SLICE_SYSTEM = "You take thorough notes on one part of a meeting. You never invent facts.\n\n" + ASR

D_SLICE_USER = """This is part {i} of {n} of a meeting transcript ({span}).

<transcript>
{transcript}
</transcript>

Take thorough notes on this part as Markdown bullets: every substantive point, story, decision, reason,
plan and commitment, each a telegraphic bullet, with indented sub-bullets for the specifics (numbers,
names, examples, causes, and short verbatim quotes in “curly quotes”). Skip small talk, sponsor reads and
housekeeping. No headings, no preamble. Cover the whole part, start to end."""

D_COMBINE_USER = """{style}

Below are thorough notes on consecutive parts of one meeting. Turn them into the final notes: group by
theme across parts, merge duplicates, keep the specifics, and include material from every part (the last
parts matter as much as the first). Use only what is in the notes. Write at least {min_words} words.

{parts}

Start with "# "."""


def time_slices(transcript: str, minutes: float, target_minutes: float = 12) -> list[str]:
    n = max(1, round(minutes / target_minutes))
    lines = transcript.splitlines()
    size = -(-len(lines) // n)
    return ["\n".join(lines[i * size:(i + 1) * size]) for i in range(n) if lines[i * size:(i + 1) * size]]


def variant_d(client, transcript, minutes, model):
    slices = time_slices(transcript, minutes)
    parts = []
    for i, part in enumerate(slices):
        first = re.search(r"\[(\d[\d:]*)\]", part)
        last = re.findall(r"\[(\d[\d:]*)\]", part)
        span = f"{first.group(1)}–{last[-1]}" if first and last else ""
        msgs = [{"role": "system", "content": D_SLICE_SYSTEM},
                {"role": "user", "content": D_SLICE_USER.format(i=i + 1, n=len(slices), span=span, transcript=part)}]
        parts.append(f"## Part {i + 1} of {len(slices)} ({span})\n" + client.chat(model, msgs, think=S.think_param(model)))
    words = word_budget(minutes)
    msgs = [{"role": "user", "content": D_COMBINE_USER.format(
        style=STYLE.format(words=words), min_words=int(words * 0.8), parts="\n\n".join(parts))}]
    return S.clean_notes(client.chat(model, msgs, think=S.think_param(model)), "Meeting")


VARIANTS = {"A": variant_a, "B": variant_b, "C": variant_c, "D": variant_d}

# ---------- judging ----------

FACTS_SCHEMA = {"type": "object", "properties": {"facts": {"type": "array", "items": {"type": "string"}}},
                "required": ["facts"]}
VERDICTS_SCHEMA = {"type": "object", "properties": {"verdicts": {"type": "array", "items": {
    "type": "object", "properties": {"n": {"type": "integer"}, "v": {"type": "string", "enum": ["yes", "partial", "no"]}},
    "required": ["n", "v"]}}}, "required": ["verdicts"]}


def granola_facts(client, judge, notes):
    msgs = [{"role": "user", "content": (
        "List the 30 most important atomic facts in these meeting notes, one short self-contained sentence "
        "each, most important first. Ignore links and footers.\n\n" + notes)}]
    return parse_json(client.chat(judge, msgs, fmt=FACTS_SCHEMA, think=False, temperature=0))["facts"][:30]


def check(client, judge, items, reference, ask):
    numbered = "\n".join(f"{i + 1}. {x}" for i, x in enumerate(items))
    msgs = [{"role": "user", "content": f"{ask}\n\n<reference>\n{reference}\n</reference>\n\n<items>\n{numbered}\n</items>\n\n"
             "Answer for every item: yes, partial or no. JSON only."}]
    out = parse_json(client.chat(judge, msgs, fmt=VERDICTS_SCHEMA, think=False, temperature=0))
    v = {d["n"]: d["v"] for d in out.get("verdicts", [])}
    score = sum({"yes": 1, "partial": 0.5}.get(v.get(i + 1, "no"), 0) for i in range(len(items)))
    return round(score / max(len(items), 1), 3)


def bullets(md):
    return [re.sub(r"^\s*-\s*(\[ \]\s*)?", "", line).strip() for line in md.splitlines()
            if re.match(r"^\s*-\s", line) and "granola.ai" not in line]


def shape(md):
    body = "\n".join(line for line in md.splitlines() if "granola.ai" not in line and "trailblazerspod" not in line)
    return {
        "words": len(re.findall(r"\w+", body)),
        "sections": len(re.findall(r"^###\s", body, re.M)),
        "bullets": len(re.findall(r"^-\s", body, re.M)),
        "sub_bullets": len(re.findall(r"^\s{2,}-\s", body, re.M)),
        "numbers": len(re.findall(r"\d", body)),
        "quotes": len(re.findall(r"[“\"][^”\"]{6,}[”\"]", body)),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("eval_dir", type=Path)
    ap.add_argument("out_dir", type=Path)
    ap.add_argument("--writer", default="gemma4:26b-mlx")
    ap.add_argument("--judge", default="qwen3.8:27b-mlx")
    ap.add_argument("--variants", default="ABCD")
    ap.add_argument("--skip-granola", action="store_true", help="don't re-score granola.md")
    a = ap.parse_args()
    S.CTX_CAP = 49152
    S.SLICE_TOKENS = 30000
    client = S.Ollama()
    a.out_dir.mkdir(parents=True, exist_ok=True)
    results = []
    for ep in sorted(d for d in a.eval_dir.iterdir() if (d / "granola.md").exists() and not d.name.startswith("control")):
        transcript = (ep / "transcript.txt").read_text()
        granola = "\n".join(line for line in (ep / "granola.md").read_text().splitlines() if not line.startswith("<!--"))
        minutes = S.last_timestamp(transcript) / 60
        out = a.out_dir / ep.name
        out.mkdir(exist_ok=True)
        facts_path = out / "granola_facts.json"
        if facts_path.exists():
            facts = json.loads(facts_path.read_text())
        else:
            facts = granola_facts(client, a.judge, granola)
            facts_path.write_text(json.dumps(facts, indent=1, ensure_ascii=False))
        notes = {} if a.skip_granola else {"granola": granola}
        timings = {}
        for v in a.variants:
            p = out / f"{v}.md"
            if not p.exists():
                t0 = time.time()
                p.write_text(VARIANTS[v](client, transcript, minutes, a.writer))
                timings[v] = round(time.time() - t0)
            notes[v] = p.read_text()
        for name, md in notes.items():
            row = {"episode": ep.name, "minutes": round(minutes), "variant": name, **shape(md),
                   "seconds": timings.get(name)}
            row["support"] = check(client, a.judge, bullets(md), transcript,
                                   "Is each item (a bullet from meeting notes) supported by the transcript? "
                                   "yes = clearly stated or directly implied; partial = mostly right with a wrong or "
                                   "unsupported detail; no = not there or contradicted.")
            row["coverage"] = 1.0 if name == "granola" else check(
                client, a.judge, facts, md,
                "Does the reference (meeting notes) contain each item (a fact)? yes = stated; partial = gist "
                "but missing a key specific; no = absent.")
            results.append(row)
            print(json.dumps(row), flush=True)
        (a.out_dir / f"results-{a.variants}.json").write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
