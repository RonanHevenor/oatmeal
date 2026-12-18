# oatmeal server

Receives recordings, transcribes them with Whisper, writes notes with a local Ollama model.
API and storage: [`../SPEC.md`](../SPEC.md).

## Install

From a checkout of this repo:

| OS | |
|---|---|
| macOS | `server/macos/install.sh` |
| Linux | `server/linux/install.sh` |
| Windows | `powershell -ExecutionPolicy Bypass -File server\windows\install.ps1` |

Each installer detects the hardware (mlx / cuda / cpu), installs uv and Ollama if missing, creates the venv
(`~/.oatmeal/venv`, Windows `%LOCALAPPDATA%\Oatmeal\venv`), pulls an LLM only if none suitable is pulled,
caches the Whisper model, writes `~/Oatmeal/config.toml`, starts a login service and prints the Tailscale URL.
Re-run to update. `--dry-run` (`-DryRun`) prints the plan; `uninstall` (`-Uninstall`) removes the service
and venv and keeps `~/Oatmeal`.

## macOS menu bar

`oatmeal-server serve` shows a ring in the menu bar (extra `[menubar]`, installed by `install.sh`): faded
while starting or without an LLM, a centre dot while a note is being transcribed or written.

Menu: Serving Oatmeal · Notes by · Transcribing with · Working on N notes · Live · Open notes · Open Oatmeal ·
Copy server address · Show log · Restart · Quit Oatmeal Server.

Quit stays quit until next login (the LaunchAgent restarts only after a crash); start again with
`launchctl kickstart gui/$(id -u)/com.oatmeal.server`. Off with `--no-menubar`, `OATMEAL_MENUBAR=0` or
`menubar = false`.

## Config

`~/Oatmeal/config.toml` (keys) or environment (wins):

| key | env | default |
|---|---|---|
| | `OATMEAL_HOME` | `~/Oatmeal` |
| `token` | `OATMEAL_TOKEN` | none (no auth) |
| `backend` | `OATMEAL_BACKEND` | detected: `mlx` `cuda` `cpu` `whispercpp` |
| `whisper_model` | `OATMEAL_WHISPER_MODEL` | per backend |
| `whispercpp_model` | `OATMEAL_WHISPERCPP_MODEL` | none |
| `llm` | `OATMEAL_LLM` | first pulled of gemma4:26b, qwen3.8:27b, gemma4:31b, gemma4:e4b |
| `ollama_url` | `OATMEAL_OLLAMA_URL` | `http://127.0.0.1:11434` |
| `host` / `port` | `OATMEAL_HOST` / `OATMEAL_PORT` | `0.0.0.0` / `8765` |
| `menubar` | `OATMEAL_MENUBAR` | `true` (macOS) |

## Web

Notes viewer at `http://<server>:8765/`. With a token set, open `/?token=<token>` once; it is kept in a cookie.

## CLI

```
oatmeal-server                      # serve
oatmeal-server serve --no-menubar   # macOS: no menu bar item
oatmeal-server detect               # backend + LLM as JSON
oatmeal-server notes t.txt [--model M] [--out notes.md] [--json extraction.json]
oatmeal-server transcribe a.m4a [--system s.m4a] [--max-seconds N]
oatmeal-server prefetch             # cache the Whisper model
```

## Develop

```
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -e ".[mlx,dev]"
.venv/bin/pytest                    # unit
.venv/bin/pytest -m integration     # real mlx-whisper + Ollama
```

## Notes pipeline

Thorough notes on each ~12-minute slice of the transcript, then one call that merges them into themed,
Granola-style notes to a word budget. Commitments are kept only if their quote is in the transcript.
`eval/granola_compare.py` scores variants against real Granola notes; results are in its docstring.
