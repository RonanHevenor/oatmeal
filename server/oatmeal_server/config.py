"""Settings: environment variables (SPEC) override <data dir>/config.toml, which the installer writes."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

# config.toml key -> env var
_KEYS = {
    "token": "OATMEAL_TOKEN",
    "backend": "OATMEAL_BACKEND",
    "whisper_model": "OATMEAL_WHISPER_MODEL",
    "whispercpp_model": "OATMEAL_WHISPERCPP_MODEL",
    "ollama_url": "OATMEAL_OLLAMA_URL",
    "llm": "OATMEAL_LLM",
    "host": "OATMEAL_HOST",
    "port": "OATMEAL_PORT",
    "bonjour": "OATMEAL_BONJOUR",
    "menubar": "OATMEAL_MENUBAR",
}


@dataclass
class Settings:
    home: Path
    token: str | None = None
    backend: str | None = None  # None = auto-detect
    whisper_model: str | None = None  # None = backend default
    whispercpp_model: str | None = None
    ollama_url: str = "http://127.0.0.1:11434"
    llm: str | None = None  # None = pick from pulled models
    host: str = "0.0.0.0"
    port: int = 8765
    bonjour: bool = True  # advertise _oatmeal._tcp on the local network
    menubar: bool = True  # macOS menu bar item while serving
    extra: dict = field(default_factory=dict)

    @property
    def config_path(self) -> Path:
        return self.home / "config.toml"


def default_home() -> Path:
    env = os.environ.get("OATMEAL_HOME")
    return Path(env).expanduser() if env else Path.home() / "Oatmeal"


def _flag(value) -> bool:
    return str(value).strip().lower() not in ("0", "false", "no", "off")


def load(home: Path | None = None, env: dict | None = None) -> Settings:
    env = os.environ if env is None else env
    if home is None:
        home = Path(env["OATMEAL_HOME"]).expanduser() if env.get("OATMEAL_HOME") else Path.home() / "Oatmeal"
    values: dict = {}
    cfg = home / "config.toml"
    if cfg.is_file():
        with cfg.open("rb") as f:
            values.update(tomllib.load(f))
    for key, var in _KEYS.items():
        if env.get(var):
            values[key] = env[var]
    s = Settings(home=home)
    for key in _KEYS:
        if values.get(key) not in (None, ""):
            setattr(s, key, values[key])
    s.port = int(s.port)
    s.bonjour = _flag(s.bonjour)
    s.menubar = _flag(s.menubar)
    s.ollama_url = str(s.ollama_url).rstrip("/")
    s.extra = {k: v for k, v in values.items() if k not in _KEYS}
    return s
