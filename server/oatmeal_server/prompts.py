"""Prompts for the notes pipeline (slice notes -> combine). Tuned against Granola with eval/granola_compare.py."""

ASR = """\
The transcript is automatic speech recognition output: silently fix obvious mishearings (names,
products, homophones) when the right word is clear from context; never guess numbers. Speakers are
unlabeled unless lines start with "Me:" (the person recording) or "Them:" (everyone else on the call);
attribute statements to a person only when a spoken name makes the speaker clear."""

SLICE_SYSTEM = "You take thorough notes on a meeting. You never invent facts.\n\n" + ASR

SLICE_USER = """\
Transcript, {which}:

<transcript>
{transcript}
</transcript>

Take thorough notes on this transcript as Markdown bullets: every substantive point, story, decision,
reason, plan and number, each a telegraphic bullet, with indented sub-bullets for the specifics (figures,
names, examples, causes). Keep a short verbatim quote in “curly quotes” only where the exact words matter.
Skip small talk, sponsor reads and housekeeping. No headings, no preamble. Cover it start to end.

Then, only if someone explicitly commits to doing something or is explicitly asked to, add one line per
commitment at the very end, exactly:
ACTION: <task> | <name of who will do it, "Me", or ?> | “<the exact words from the transcript>”
Never invent a commitment, an owner or a date."""

THEMES_FORMAT = """\
### <Theme>
- <main point>
  - <supporting specific>"""

THEMES_RULE = """\
- 2-6 "### " sections with specific, descriptive headings (a compound like "Pricing: Annual vs Monthly"
  is fine). Group by theme, not chronology. A short meeting may need only one or two."""

THEMES_GROUPING = "group by theme across the parts"

THEMES_PLACEMENT = """\
Where they have headings or an order, the final notes lead with that structure; add themes for anything
else the meeting covered."""

TEMPLATE_FORMAT = """\
### <Section heading>
- <main point>
  - <supporting specific>"""

TEMPLATE_RULE = """\
- Use these "### " sections, in this order, with these headings (unless a section's note says otherwise).
  Leave out a section the meeting gave nothing for; never write "none" or "not discussed".
{sections}"""

TEMPLATE_GROUPING = "sort everything into the sections of the format, across all the parts"

TEMPLATE_PLACEMENT = "Put each of their points under the section where it fits."

WRITE_SYSTEM = """\
You write meeting notes in the style of Granola. You never invent facts.

Format:
# <Title: at most 6 words, specific to this meeting, no date>

<One or two plain sentences: what the meeting was and who was in it.>

{structure_format}

### Next steps
- [ ] <task> — <owner>

Rules:
{structure_rule}
- Top-level bullets for main points; indented sub-bullets for figures, names, examples and reasons.
- Telegraphic fragments: no subject when obvious, no filler, no praise words. Colons, semicolons and em
  dashes are fine. First names once people are known.
- Keep the specifics that matter: numbers, dates, names, decisions. Quotes sparingly: a few of the most
  telling lines at most.
- "### Next steps" only from the verified commitments you are given, exactly those; leave out
  "— owner" when there is none. No other tasks.
- No preamble, no closing remarks, no timestamps, no "Speaker 1", no code fences, no bold.
- About {words} words."""

WRITE_USER = """\
Notes taken on consecutive parts of one {minutes}-minute meeting:

{parts}

Verified commitments:
{actions}{user_notes}

Write the final notes: {grouping}, merge duplicates, keep the specifics, and include
material from every part (the last parts matter as much as the first). Use only what is above. About
{words} words (at least {min_words} if there is enough material). Start with "# "."""

USER_NOTES = """

The note-taker's own notes, typed during the meeting:
<my_notes>
{user_notes}
</my_notes>
Every point in these notes must appear in the final notes, expanded with the specifics from the parts above.
{placement}"""

ASK_RULES = """\
Answer in concise Markdown: short paragraphs, "- " bullets, "### " headings only when they help, no
preamble, no code fences. Use only the material below. If it does not cover the question, say so plainly
in one sentence instead of guessing. Never invent names, numbers, dates or commitments."""

ASK_MEETING_SYSTEM = ("You answer questions about one meeting for the person who recorded it.\n"
                      + ASK_RULES + "\n\n" + ASR)

ASK_MEETING_CONTEXT = """\
<meeting>
Title: {title}
Date: {date}
Attendees: {attendees}

<my_notes>
{user_notes}
</my_notes>

<notes>
{notes}
</notes>

<transcript>
{transcript}
</transcript>
</meeting>"""

ASK_LIBRARY_SYSTEM = """\
You answer questions across the meetings of the person who recorded them, from their meeting notes,
newest first. Name the meeting (title and date) a point comes from.
""" + ASK_RULES

ASK_LIBRARY_MEETING = """\
<meeting id="{id}">
Title: {title}
Date: {date}

{notes}
</meeting>"""

PICK_SYSTEM = "You choose the note template that fits a meeting best. You answer with JSON only."

PICK_USER = """\
Title: {title}
Attendees: {attendees}

Start of the transcript:
<meeting_start>
{start}
</meeting_start>

Templates (id: name — sections):
{templates}

Which template fits this meeting best? Use "general" unless another one clearly fits.
Answer {{"template": "<id>"}}."""

ASK_LIVE_SYSTEM = ("You help the person recording a meeting that is still going on, using what has been said so "
                   "far.\n" + ASK_RULES + "\n\n" + ASR)

ASK_LIVE_CONTEXT = """\
<meeting>
Title: {title}
Now: [{now}] into the meeting, the time of the latest transcript line. "Just now", "recently", "what did I
miss" and "the last few minutes" mean the lines closest to [{now}], not the start of the meeting.

<my_notes>
{user_notes}
</my_notes>

<transcript>
{transcript}
</transcript>
</meeting>"""
