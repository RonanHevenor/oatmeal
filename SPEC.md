# Oatmeal spec

A personal, local meeting recorder. Clients record audio and upload it over Tailscale to a server, which
transcribes it (Whisper) and writes notes with a local LLM (Ollama). Notes land as Markdown files on the
server machine. Clients have one screen and no navigation.

```
client/apple/     SwiftUI: Oatmeal for macOS + Oatmeal for iOS, one shared source folder (XcodeGen)
client/android/   Kotlin + Jetpack Compose
server/           one Python package (oatmeal_server) + per-OS installers
  macos/ linux/ windows/
```

## HTTP API (server, default port 8765)

Optional auth: if the server has `OATMEAL_TOKEN` set, every request must send `Authorization: Bearer <token>`.

- `GET /health` → `{"status":"ok","version":"0.1.0","backend":"mlx|cuda|cpu|whispercpp","whisper_model":"…","llm_model":"…|null","time":"2026-12-18T09:41:07-05:00","tailnet":{"name":"fractal.tail1234.ts.net","host":"fractal","ip":"100.101.102.103"}|null,"port":8765}`
  - `time`: server clock, ISO 8601 with offset (clients show it as last seen). No model calls
  - `tailnet`: from `tailscale status --json` (MagicDNS name without the trailing dot, short hostname, first
    100.x IPv4), looked up in the background at startup and at most every 5 minutes; null without Tailscale.
    `port`: the port the server listens on
- `POST /recordings` multipart/form-data
  - `id` (string, client-generated UUID; re-uploading the same id is idempotent: returns the existing record)
  - `started_at` (ISO 8601 with offset), `duration` (seconds, float), `device` (e.g. "iPhone", "Mac", "Pixel")
  - `mic` (file, required): the microphone track (m4a/AAC, or any format PyAV decodes)
  - `system` (file, optional, Mac only): system audio track recorded over the same span
  - `title` (string, optional): a title the person chose. Non-empty → stored and locked (`title_locked` in
    meta.json): the LLM title never replaces it and it heads the notes (`# <title>`)
  - `attendees` (string, optional): comma-separated names; stored as a list (trimmed, empty and duplicate
    names dropped)
  - `user_notes` (string, optional): Markdown the person typed during the meeting; saved as `user_notes.md`
  - `template` (string, optional): a template id or `auto` (default). `422` if unknown
  - `folder` (string, optional): a folder id. `422` if unknown
  - `language` (string, optional): `auto` (default) or an ISO-639-1 code (case-insensitive, stored
    lowercase). `422` otherwise. Passed to Whisper; `auto` detects
  - → `201 {"id":…, "status":"queued"}` (`200` with current status if the id already exists; the optional
    fields are then ignored)
- `GET /recordings[?folder=ID]` → `[summary]` newest first. Summary:
  `{id, title, status, started_at, duration, device, attendees, folder, template, template_used, language}`
  - `attendees`: list of strings, `[]` when none; `folder`: id or null; `template`: requested id or `"auto"`;
    `template_used`: id of the template the notes were written with, or null; `language`: `"auto"` or a code
- `GET /recordings/{id}` → summary + `{error, transcript, notes, ai_notes, user_notes}`
  - `status`: `queued | transcribing | summarizing | done | error`
  - `transcript`, `notes`, `ai_notes`, `user_notes`: string or null
  - `ai_notes`: the model's untouched notes (`ai_notes.md`); `notes` (`notes.md`) is what the person sees and
    edits. null when the notes didn't come from the model (no LLM, too little said)
  - Authorship (clients colour by it): a notes line whose text (ignoring `#`, `-`, `- [ ]` markers, `**` and
    extra whitespace, case-insensitive) is a line of `user_notes` or is not a line of `ai_notes` is the
    person's (ink `#292929`); the rest is the model's (`#72726E`). No colouring when `ai_notes` is null
- `GET /recordings/{id}/notes.md` → text/markdown
- `PATCH /recordings/{id}` JSON, every field optional:
  `{"title": str, "user_notes": str, "notes": str, "template": str, "folder": str|null}` → same body as
  `GET /recordings/{id}`
  - `title`: renames the folder and locks the title; a finished note's `# ` heading (in `notes.md` and
    `ai_notes.md`) is updated to match. `422` if empty or whitespace
  - `user_notes`: replaces `user_notes.md` (used by the next regenerate and by ask)
  - `notes`: replaces `notes.md` (the person's edit; `ai_notes.md` is untouched)
  - `template`: id or `auto` for the next regenerate (doesn't regenerate by itself). `422` if unknown
  - `folder`: id, or `null` to take it out of its folder. `422` if unknown
  - `404` if the id is unknown
- `POST /recordings/{id}/regenerate` → `202 {"id":…, "status":"summarizing"}`: rewrites the notes from the
  existing transcript, the current `user_notes` and `template`. Overwrites `notes.md` and `ai_notes.md`
  (edits are lost). Status is `summarizing` immediately
  - `409` if there is no transcript yet or a job for the id is already queued or running; `503` if no LLM
- `DELETE /recordings/{id}` → `204`: moves the folder to `<data dir>/.trash/` (nothing is erased); `404` if unknown

### Ask and chats

- `POST /recordings/{id}/ask` JSON `{"question": str, "chat_id"?: str, "history"?: [{"role":"user"|"assistant","content":str}]}`
  → `{"answer": str, "chat_id": str}` (Markdown)
  - Grounded only in that meeting: title, date, attendees, user notes, notes and transcript (the middle of a
    very long transcript is left out). Says so when the meeting doesn't cover the question
  - `409` if there is no transcript yet; `503` if no LLM or Ollama is unreachable; `422` on an empty question
    or a bad history role
- `POST /ask` same body → `{"answer": str, "sources": [id, …], "chat_id": str}`
  - Across the 30 most recent `done` recordings with notes (title, date and notes only, newest first, as many
    as fit the model's context); `sources` lists the ids that were given to the model
  - `503` if no LLM; `422` on an empty question
- `POST /live/{id}/ask` JSON `{"question": str, "chat_id"?: str, "history"?: […], "user_notes"?: str, "title"?: str}`
  → `{"answer": str, "chat_id": str}`: answers from the live transcript so far (+ `user_notes`). The model is
  told the meeting's "now" is the latest line's time, so recency questions work. `404` if no live session
  - The client's chip during recording sends exactly: "What did I miss? Summarize the last few minutes in 3 bullets."
- Chats (all three ask endpoints): without `chat_id` a new chat is created (title = first question, ≤ 60
  chars); with one, its stored turns are the history and any client `history` is ignored. `404` unknown
  `chat_id`; `409` if the chat belongs to another note. Old clients that send only `history` continue the chat
  whose turns equal that history (else a new chat seeded with it). A chat's `note_id` is the recording id
  (per-note and live asks, so a live chat carries on in the finished note) or null (`/ask`)
- `GET /chats[?note_id=X]` → `[{"id","title","note_id","note_title","updated_at","preview"}]` newest first;
  `note_title`: the recording's title or null; `preview`: start of the last answer, plain text
- `GET /chats/{id}` → `{"id","title","note_id","created_at","updated_at","turns":[{"role","content","at"}]}`
  (times ISO 8601); `404` if unknown
- `DELETE /chats/{id}` → `204`; `404` if unknown
- Stored as `<data dir>/chats/{id}.json`. Ask calls run one at a time (the background worker keeps running)
  and take as long as the LLM does

### Live transcription

- `POST /live/{id}/chunks` multipart: `seq` (int ≥ 0, from 0 per track), `offset` (float seconds since the
  recording started), `track` (`mic` | `system`), `language` (optional, `auto` or ISO-639-1), `audio` (file,
  ~10-second AAC `.m4a` segment) → `202 {"id":…, "seq":…}`
  - Idempotent by track+seq (retries and out-of-order arrival are fine). `422` on a bad id/track/seq/offset/
    language. A chunk for a recording whose final transcript already exists is accepted and dropped
- `GET /live/{id}?since=N` → `{"id", "lines": [{"i": int, "t": float, "speaker": "Me"|"Them"|null,
  "text": str}], "next": int, "pending": int}`; `404` if no live session
  - `i` is append-only (a late chunk's lines get new, higher indices even when earlier in time); pass
    `since = next` to get only new lines, and insert them by `t`. Each response lists lines in time order
  - `t` = chunk `offset` + segment start. `speaker`: `Me`/`Them` once the session has any `system` chunk,
    else null (like single-track transcripts)
  - `pending`: chunks received but not transcribed yet
- Chunks are transcribed by a dedicated thread with the same Whisper model; live chunks go ahead of the batch
  worker (which yields between tracks). Near-silent chunks and Whisper's silence fillers ("You",
  "Thank you." alone in a chunk) are dropped; a `Me` line echoing an overlapping `Them` line is dropped
- State: `<data dir>/.live/{id}/`; deleted once the final recording's batch transcript is written

### Templates, recipes, folders, search

- `GET /templates` → `[{"id","name","builtin": bool,"sections":[{"heading","guidance"}]}]`, built-ins first:
  `general` General, `one_on_one` 1:1, `standup` Stand-up, `sales` Sales call, `customer_discovery` Customer
  discovery, `user_interview` User interview, `hiring_interview` Hiring interview, `team_meeting` Team meeting,
  `lecture` Lecture, `brainstorm` Brainstorm
- `POST /templates` `{"name": str, "sections": [{"heading": str, "guidance"?: str}]}` → `201` template (id =
  name slug + `_` + 4 hex chars); `PUT /templates/{id}` same body → `200` template; `DELETE /templates/{id}` →
  `204`. Built-ins: `403`. Unknown: `404`. `422` without a name, with 0 or > 12 sections, or an empty heading.
  Custom templates live in `<data dir>/templates.json`
- Notes with a template: its headings are the `### ` sections in order (empty ones left out); `### Next steps`
  still comes only from verified commitments (a template section called Next steps / Action items is that
  section). `auto`: one short LLM call on the start of the transcript (+ title, attendees) picks the template
  (fallback `general`); a deleted template falls back to `general`
- `GET /recipes` → `[{"id","label","prompt","builtin"}]`; built-ins:
  - `write_followup` Write follow-up email → "Write a short follow-up email to the attendees recapping decisions and next steps."
  - `tldr` TL;DR → "Give me a TL;DR of this meeting in 3 bullets."
  - `action_items` Action items → "List every action item with its owner."
  - `blind_spots` Blind spots → "What risks, open questions or blind spots came up or were missed?"
  - `longer` Make notes longer → "Rewrite the notes in more detail, keeping the same structure."
- `POST /recipes` `{"label","prompt"}` → `201` recipe; `PUT /recipes/{id}` → `200` recipe;
  `DELETE /recipes/{id}` → `204`; built-ins `403`; unknown `404`; empty label or prompt `422`.
  `<data dir>/recipes.json`. Clients show recipe chips from this list and send `prompt` as the question
- `GET /folders` → `[{"id","name","count"}]`; `POST /folders` `{"name"}` → `201` folder;
  `PATCH /folders/{id}` `{"name"}` → `200` folder; `DELETE /folders/{id}` → `204` (its notes get folder null).
  `404` unknown, `422` empty name. `<data dir>/folders.json`
- `GET /search?q=…&limit=30` → `[{"id","title","started_at","status","folder","match","snippet"}]`
  - `match`: `title` | `notes` | `user_notes` | `transcript`, the best field of each recording (one result
    per recording). Case-insensitive; every word of `q` must occur in that field. Ranked title > notes >
    user_notes > transcript, then newest first
  - `snippet`: ~120 chars of plain text around the first hit, cut at word boundaries, `…` where cut (no
    Markdown, timestamps or speaker labels). Empty `q` → `[]`. `limit` 1–200

### Discovery

- The server advertises itself over Bonjour/mDNS as `_oatmeal._tcp` on its port, instance name
  `Oatmeal on <hostname>`, TXT `version=<server version>`, `tailnet=<MagicDNS name or empty>`. python-zeroconf;
  falls back to `dns-sd -R` (macOS) or `avahi-publish-service` (Linux), else none. Off with `OATMEAL_BONJOUR=0`
  (or `bonjour = false` in config.toml)
- Clients on another network use `/health`'s `tailnet` to remember the server's MagicDNS name

### macOS menu bar

- The server process owns a status item (pyobjc, extra `menubar`; no Dock icon). Off with `--no-menubar`,
  `OATMEAL_MENUBAR=0` or `menubar = false`
- Icon: template ring, 18 pt; faded while starting or without an LLM; centre dot while a note is transcribed
  or summarized
- Menu: `Serving Oatmeal` (`Starting…`), `Notes by <llm>`, `Transcribing with <backend>`,
  `Working on N notes`, `Live: <title or New note>`; Open notes, Open Oatmeal, Copy server address, Show log,
  Restart, Quit Oatmeal Server
- LaunchAgent `com.oatmeal.server`: RunAtLoad, KeepAlive only after a crash, Aqua session

## Server behaviour

- Data dir: `~/Oatmeal` (override `OATMEAL_HOME`). One folder per recording:
  `~/Oatmeal/<YYYY-MM-DD HHMM> <title>/` with `mic.m4a`, `system.m4a`, `meta.json`, `transcript.txt`, `notes.md`.
  Until a title exists the folder is `<YYYY-MM-DD HHMM> <short id>`; it is renamed once the title is known.
- One worker processes jobs in order; jobs survive restarts (re-queued from `meta.json` on boot).
- Transcription backends, auto-detected at install and at startup (override `OATMEAL_BACKEND`):
  - `mlx`: Apple Silicon → `mlx-whisper`, model `mlx-community/whisper-large-v3-turbo`
  - `cuda`: NVIDIA GPU → `faster-whisper` large-v3-turbo, float16
  - `cpu`: anything else → `faster-whisper` large-v3-turbo int8 (or `small` if < 8 GB RAM)
  - `whispercpp`: used when `OATMEAL_WHISPERCPP_MODEL` points at a ggml model and `whisper-cli` is on PATH
- Audio decoded with PyAV to 16 kHz mono float32 (no ffmpeg binary needed).
- Two tracks: transcribe each separately; label mic segments `Me` and system segments `Them`, merge by start
  time. Drop a `Me` segment that duplicates a `Them` segment overlapping in time (echo bleed).
- Transcript format, one line per segment: `[m:ss] Me: text` (`[h:mm:ss]` past an hour). Single track: no label.
- LLM via Ollama HTTP (`OATMEAL_OLLAMA_URL`, default `http://127.0.0.1:11434`), model `OATMEAL_LLM`.
  If Ollama is unreachable, the recording finishes with transcript only (status `done`, notes = transcript).

## Clients

- Record → stop → upload. Recordings are kept locally until the server returns 2xx, and retried on launch,
  on network change, and every 60 s while pending. Delete local audio 7 days after successful upload.
- Settings (server URL, default `http://fractal:8765`; token): macOS Settings window, iOS Settings.app bundle,
  Android long-press on the status dot opens a small sheet.
- Mic track: AAC, mono, 48 kHz, 96 kbps, `.m4a`.

## Look

One full-bleed screen. Nothing else: no tabs, no list, no helper text.

| | Idle ("PUSH TO LISTEN") | Recording ("LISTENING") |
|---|---|---|
| background | `#A3CFFA` | `#FF5A36` |
| ink (dots, text) | `#0F1F3D` | `#240A04` |
| unlit dots | ink @ 18% | ink @ 16% |

Colour cross-fades over 450 ms with an ease-in-out curve.

- **Clock**, top-left, inset 36 pt / 72 pt from top safe area: elapsed time `MM:SS` (`H:MM:SS` past an hour)
  in a 5×7 dot-matrix face. Each digit is a 5×7 grid of round dots (pitch 9 pt, dot Ø 6.6 pt); unlit dots
  are drawn faint, lit dots in ink. Colon is two dots in its own 1-column cell. Idle shows `00:00`.
  When a digit changes, its dots don't snap: each dot fades/scales from old to new over 180 ms, staggered by
  row (top first, 12 ms per row), like a flip-dot board.
- **Status dot**, top-right, Ø 10 pt: ink when the server is reachable, ink @ 25% when not, and a slow
  pulse while uploads are pending.
- **Dot field**: hexagonal grid (pitch 25 pt; rows offset by half a pitch; row spacing pitch·√3/2) clipped to
  a circle of radius ≈ 0.62 × screen width, centred at x = 0.75 × width, y = 0.62 × height, so it bleeds
  off the right edge. Base dot Ø = 0.62 × pitch.
  - The orb is never still. Each dot has a fixed random phase and its angle/distance from the centre.
  - Idle alive (calm, resting): size = base ×
    - breath: 1 + 0.07·sin(2πt/5.5 + 0.6·sin(2πt/5.5)) (slow, uneven inhale/exhale)
    - sheen: 1 + 0.10·sin(0.018x + 0.55t)·sin(0.021y − 0.40t) + 0.05·sin(0.012(x+y) + 0.9t) (light drifting
      over the surface; x, y in pt from the centre)
    - outward wave: 1 + 0.04·sin(2π(t/4.5 − 0.9u))
    - blink: every dot dips to 55% once per 40 s at its own phase, over ~0.5 s (a few dots at a time)
  - Listening alive (attentive): size = base ×
    - lens: 1 − 0.22 + 0.4u² (centre small, rim large); centre dot × (1.6 + 0.45·level)
    - sweep: 1 + 0.12·e^−(Δθ/0.35)²·(0.4 + 0.6u), Δθ = angle to a sweep line turning once per 3.2 s
    - heartbeat: centre dot +15% double-beat every 0.9 s
    - ripples: one at each level peak (strength from the peak), plus a soft one (0.18) every 2.4 s of silence;
      ripple fronts travel 0.9 radius/s and swell dots by up to 55%
    - voice: 1 + 0.12·level·(1 − u), and a fast shimmer ±(0.25·level) per dot at its phase
  - The two moods crossfade with the colour transition.
  - Press: the whole field eases down to 96% scale (spring), giving the feeling of pushing a speaker grille.
- **Arc label** hugging the upper-left of the circle, letters set along the arc, outside the field by
  0.5 pitch, from about 200° to 245° (measured clockwise from 3 o'clock), small caps, tracking +0.3 em,
  weight semibold, size 15: `PUSH TO LISTEN` idle, `LISTENING` while recording. Label crossfades letter by
  letter.
- Interaction on the dot field (anywhere on the circle):
  - Tap: start recording / stop recording.
  - Press and hold (> 350 ms) while idle: record only while held; release stops.
  - Haptic tick on start and stop (iOS/Android).
- Type: iOS/macOS use SF Pro **Expanded** (`.fontWidth(.expanded)`); Android uses the system sans with
  `letterSpacing` 0.3 em, medium weight.

## Notes

Notes live on the server; every client shows the same thing, cached for offline reading. Layout follows
Granola's notes UI; colours are Oatmeal's. Titles and labels only: no helper text, no empty-state copy.

Getting there: phones swipe up anywhere on the recorder (the field's tap/hold still works; a vertical swipe
> 60 pt wins) and the notes slide up as a sheet; swipe down / back returns. Mac: ⌘L toggles notes beside the
recorder (window widens to fit); they also show when the window is wider than 820 pt. Web: `http://<server>:8765/`.

Sync: `GET /recordings` + `GET /recordings/{id}`. Poll every 6 s while any item isn't `done`/`error`, else 60 s,
and on open / pull-to-refresh. Cache the list and each detail as JSON. Local recordings not yet uploaded
appear at the top of Today with status `Waiting to upload`.

| token | value |
|---|---|
| surface (page) | `#F7F7F2` |
| raised (cards, rows on mobile) | `#FFFFFF` |
| sunken / soft fill (chips, segmented track, Them bubbles) | `#EFEFE8` |
| hairline | `#47432A` @ 20%, 0.5 pt |
| ink | `#292929` |
| ink 2 (sub-bullets, overview) | `#4E4D4B` |
| ink 3 (secondary text, day headers) | `#72726E` |
| ink 4 (timestamps) | `#818179` |
| accent (Me bubbles, selected dot) | Oatmeal idle blue `#A3CFFA` @ 45% fill, label ink `#0F1F3D` |
| processing dot | Oatmeal recording orange `#FF5A36` |

Type: display = system serif (SF "New York" / Android `FontFamily.Serif` / web `ui-serif, "New York",
"IBM Plex Serif", Georgia, serif`), weight 400. Body = system sans. Mono = system monospace.

**List**: large display title `Notes` (34/40, left, 20 pt inset). Day groups: header in ink 3, 13 pt medium
(`Today`, `Yesterday`, weekday within a week, else `Mon Dec 8`). Rows (mobile: raised rounded cards 14 pt
radius, 12 pt padding, 8 pt gap; Mac/web: no card, hover fill soft): 32 pt rounded-square (8 pt radius) avatar
with the title's first letter in display serif 17 on a pastel tint (tint = hash of id over
`#DCEBFA #FFE0D6 #E6EAD0 #EFE3F7 #F8EDC9`); title 15 semibold ink (one line; `Untitled` in ink 3 if none);
under it 13 ink 3: `34 min · iPhone`, or the status with a pulsing orange dot (`Transcribing`,
`Writing notes`, `Waiting to upload`, `Failed`); time `3:43 PM` 13 ink 3 right-aligned. Pull to refresh.

**Note**: top bar: back chevron in a 32 pt circle (soft fill), share/copy on the right (shares notes.md text).
Column max 680 pt (Mac/web centred), 20 pt side inset on phones.
- Title: display 30/36, ink, 24 pt below top bar.
- Meta row (12 pt below): chips on soft fill, 13 pt ink 2, 6×10 padding, capsule: `Today, 3:43 PM`,
  `34 min`, device.
- Segmented capsule (16 pt below): track soft fill, two segments `Notes` / `Transcript`, selected segment
  raised white with a subtle shadow, 13 pt medium.
- Notes body (24 pt below): the server Markdown. Skip the `# ` title line (it's the page title). Overview
  paragraph 16/24 ink 2. `###` headings: body sans 17 semibold ink, 28 pt above, 8 above first bullets.
  Bullets: 16/24; level 0 ink with a 5 pt filled disc; level 1+ ink 2 with a 5 pt hollow circle, indent
  20 pt per level; 6 pt between items. `- [ ]` → 16 pt rounded-square outline checkbox instead of the disc.
  Selectable text.
- Processing: instead of the body, a 7×5 field of the clock's dots in ink 4 rippling, and the status word.
- Transcript: bubbles full width, left-aligned, 10 pt radius, 12×9 padding, 15/22 text; consecutive lines
  from one speaker merge. Timestamp gutter left (48 pt), mono 12 ink 4, top-aligned. Me bubbles accent
  fill with a small `ME` label above (11 pt semibold tracking 0.06 em, `#0F1F3D`); Them bubbles soft fill with
  `THEM` label in ink 3; single-track transcripts have no labels. 8 pt between bubbles.
