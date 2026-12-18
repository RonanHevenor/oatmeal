"""Hardware detection: transcription backend, RAM/VRAM, and which Ollama model to use.

Stdlib only, so installers can run `python -m oatmeal_server detect` before the venv exists.
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import urllib.request

# Preference order for an already-pulled model (prefix match on the Ollama tag).
LLM_PREFERENCE = ("gemma4:26b", "qwen3.8:27b", "gemma4:31b", "gemma4:e4b")
LLM_LARGE = "gemma4:26b"
LLM_SMALL = "gemma4:e4b"

WHISPER_MODELS = {
    "mlx": "mlx-community/whisper-large-v3-turbo",
    "cuda": "large-v3-turbo",
    "cpu": "large-v3-turbo",
}
BACKENDS = ("mlx", "cuda", "cpu", "whispercpp")


def is_apple_silicon() -> bool:
    return platform.system() == "Darwin" and platform.machine() == "arm64"


def ram_gb() -> float:
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024**3
    except (AttributeError, ValueError, OSError):
        pass
    if platform.system() == "Windows":
        import ctypes

        class MemStatus(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + [
                (n, ctypes.c_ulonglong)
                for n in ("total", "avail", "totalPage", "availPage", "totalVirt", "availVirt", "availExt")
            ]

        st = MemStatus()
        st.dwLength = ctypes.sizeof(st)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
            return st.total / 1024**3
    return 0.0


def nvidia_gpu() -> tuple[str, float] | None:
    """(name, VRAM GB) of the largest NVIDIA GPU, or None."""
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        out = subprocess.run(
            [exe, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10, check=True,
        ).stdout
    except (subprocess.SubprocessError, OSError):
        return None
    best = None
    for line in out.strip().splitlines():
        name, _, mem = line.rpartition(",")
        try:
            gb = float(mem.strip()) / 1024
        except ValueError:
            continue
        if best is None or gb > best[1]:
            best = (name.strip(), gb)
    return best


def whisper_cli() -> str | None:
    return shutil.which("whisper-cli")


def detect_backend(override: str | None = None, whispercpp_model: str | None = None) -> str:
    if override:
        if override not in BACKENDS:
            raise ValueError(f"unknown backend {override!r}; expected one of {BACKENDS}")
        return override
    if whispercpp_model and os.path.isfile(whispercpp_model) and whisper_cli():
        return "whispercpp"
    if is_apple_silicon():
        return "mlx"
    if nvidia_gpu():
        return "cuda"
    return "cpu"


def whisper_model_for(backend: str, ram: float | None = None, whispercpp_model: str | None = None) -> str:
    if backend == "whispercpp":
        return whispercpp_model or ""
    if backend == "cpu" and (ram if ram is not None else ram_gb()) < 8:
        return "small"
    return WHISPER_MODELS[backend]


def ollama_models(url: str = "http://127.0.0.1:11434", timeout: float = 3.0) -> list[str] | None:
    """Pulled model tags, or None if Ollama can't be reached (HTTP first, then the CLI)."""
    try:
        with urllib.request.urlopen(f"{url.rstrip('/')}/api/tags", timeout=timeout) as r:
            return [m["name"] for m in json.load(r).get("models", [])]
    except (OSError, ValueError, KeyError):
        pass
    exe = shutil.which("ollama")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "list"], capture_output=True, text=True, timeout=10, check=True).stdout
    except (subprocess.SubprocessError, OSError):
        return None
    return [line.split()[0] for line in out.strip().splitlines()[1:] if line.strip()]


def pick_llm(pulled: list[str] | None, ram: float, vram: float = 0.0) -> tuple[str, bool]:
    """(model, already_pulled). Prefer a pulled model in LLM_PREFERENCE order, else recommend by memory."""
    for prefix in LLM_PREFERENCE:
        for name in pulled or []:
            if name == prefix or name.startswith(prefix + "-") or name.startswith(prefix + ":"):
                return name, True
    big = ram >= 32 or vram >= 20
    return (LLM_LARGE if big else LLM_SMALL), False


def detect(backend_override: str | None = None, whispercpp_model: str | None = None,
           ollama_url: str = "http://127.0.0.1:11434") -> dict:
    ram = ram_gb()
    gpu = None if is_apple_silicon() else nvidia_gpu()
    vram = gpu[1] if gpu else 0.0
    backend = detect_backend(backend_override, whispercpp_model)
    pulled = ollama_models(ollama_url)
    llm, llm_pulled = pick_llm(pulled, ram, vram)
    return {
        "os": platform.system().lower(),
        "arch": platform.machine(),
        "backend": backend,
        "whisper_model": whisper_model_for(backend, ram, whispercpp_model),
        "ram_gb": round(ram, 1),
        "gpu": gpu[0] if gpu else None,
        "vram_gb": round(vram, 1),
        "ollama_reachable": pulled is not None,
        "pulled_models": pulled or [],
        "llm": llm,
        "llm_pulled": llm_pulled,
    }
