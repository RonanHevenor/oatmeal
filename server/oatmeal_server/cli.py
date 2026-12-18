"""oatmeal-server [serve|detect|notes|transcribe|prefetch]. Heavy imports stay inside each command."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import config, hardware


def cmd_serve(args) -> None:
    import logging

    import uvicorn

    from .app import create_app

    settings = config.load()
    if sys.stdout is None or sys.stderr is None:  # pythonw (Windows scheduled task): log to a file
        settings.home.mkdir(parents=True, exist_ok=True)
        log = open(settings.home / "server.log", "a", buffering=1, encoding="utf-8")
        sys.stdout = sys.stderr = log
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings.port = args.port or settings.port
    host = args.host or settings.host
    from . import menubar

    if menubar.wanted(settings, args.no_menubar) and menubar.available() and menubar.gui_session():
        menubar.serve(create_app(settings), host, settings.port, settings)
        return
    uvicorn.run(create_app(settings), host=host, port=settings.port, log_level="info")


def cmd_detect(args) -> None:
    s = config.load()
    info = hardware.detect(s.backend, s.whispercpp_model, s.ollama_url)
    if s.llm:
        info["llm"], info["llm_pulled"] = s.llm, s.llm in info["pulled_models"]
    print(json.dumps(info, indent=2))


def cmd_notes(args) -> None:
    from .summarize import last_timestamp, summarize

    s = config.load()
    transcript = Path(args.transcript).read_text(encoding="utf-8")
    model = args.model or s.llm
    if not model:
        model, pulled = hardware.pick_llm(hardware.ollama_models(s.ollama_url), hardware.ram_gb())
        if not pulled:
            sys.exit(f"no suitable Ollama model pulled (try: ollama pull {model})")
    title, notes, extraction = summarize(transcript, args.duration or last_timestamp(transcript), model,
                                         url=s.ollama_url)
    if args.json:
        Path(args.json).write_text(json.dumps(extraction, indent=2, ensure_ascii=False), encoding="utf-8")
    if args.out:
        Path(args.out).write_text(notes, encoding="utf-8")
        print(f"{title}\n-> {args.out}", file=sys.stderr)
    else:
        sys.stdout.write(notes)


def cmd_transcribe(args) -> None:
    from .audio import decode
    from .transcribe import make_backend, transcribe_tracks

    s = config.load()
    name = hardware.detect_backend(s.backend, s.whispercpp_model)
    model = s.whisper_model or hardware.whisper_model_for(name, whispercpp_model=s.whispercpp_model)
    backend = make_backend(name, model)
    mic = decode(args.mic, args.max_seconds)
    system = decode(args.system, args.max_seconds) if args.system else None
    sys.stdout.write(transcribe_tracks(backend, mic, system))


def cmd_prefetch(args) -> None:
    from .transcribe import prefetch

    s = config.load()
    name = hardware.detect_backend(s.backend, s.whispercpp_model)
    model = s.whisper_model or hardware.whisper_model_for(name, whispercpp_model=s.whispercpp_model)
    print(prefetch(name, model))


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="oatmeal-server")
    sub = p.add_subparsers(dest="cmd")

    sp = sub.add_parser("serve", help="run the HTTP server (default)")
    sp.add_argument("--host")
    sp.add_argument("--port", type=int)
    sp.add_argument("--no-menubar", action="store_true", help="macOS: no menu bar item")
    sp.set_defaults(fn=cmd_serve)

    sub.add_parser("detect", help="print detected backend + recommended LLM as JSON").set_defaults(fn=cmd_detect)

    sp = sub.add_parser("notes", help="write notes for an existing transcript")
    sp.add_argument("transcript")
    sp.add_argument("--model")
    sp.add_argument("--out")
    sp.add_argument("--json", help="also write the extraction JSON here")
    sp.add_argument("--duration", type=float, help="meeting length in seconds (default: last timestamp)")
    sp.set_defaults(fn=cmd_notes)

    sp = sub.add_parser("transcribe", help="transcribe audio to stdout")
    sp.add_argument("mic")
    sp.add_argument("--system")
    sp.add_argument("--max-seconds", type=float)
    sp.set_defaults(fn=cmd_transcribe)

    sub.add_parser("prefetch", help="download the Whisper model if not cached").set_defaults(fn=cmd_prefetch)

    args = p.parse_args(argv)
    if not args.cmd:
        args = p.parse_args(["serve", *(argv or [])])
    args.fn(args)
