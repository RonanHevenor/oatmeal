import subprocess

import pytest

from oatmeal_server import hardware as hw


@pytest.fixture
def mac(monkeypatch):
    monkeypatch.setattr(hw.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(hw.platform, "machine", lambda: "arm64")


@pytest.fixture
def linux(monkeypatch):
    monkeypatch.setattr(hw.platform, "system", lambda: "Linux")
    monkeypatch.setattr(hw.platform, "machine", lambda: "x86_64")


def which(found: dict):
    return lambda name: found.get(name)


def fake_smi(monkeypatch, out: str):
    def run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")
    monkeypatch.setattr(hw.subprocess, "run", run)


def test_mlx(mac, monkeypatch):
    monkeypatch.setattr(hw.shutil, "which", which({}))
    assert hw.detect_backend() == "mlx"
    assert hw.whisper_model_for("mlx") == "mlx-community/whisper-large-v3-turbo"


def test_cuda(linux, monkeypatch):
    monkeypatch.setattr(hw.shutil, "which", which({"nvidia-smi": "/usr/bin/nvidia-smi"}))
    fake_smi(monkeypatch, "NVIDIA GeForce RTX 3060, 12288\nNVIDIA RTX 4090, 24564\n")
    assert hw.detect_backend() == "cuda"
    assert hw.nvidia_gpu() == ("NVIDIA RTX 4090", pytest.approx(23.99, abs=0.01))


def test_cuda_smi_fails_falls_back_to_cpu(linux, monkeypatch):
    monkeypatch.setattr(hw.shutil, "which", which({"nvidia-smi": "/usr/bin/nvidia-smi"}))

    def boom(*a, **k):
        raise subprocess.CalledProcessError(9, "nvidia-smi")
    monkeypatch.setattr(hw.subprocess, "run", boom)
    assert hw.detect_backend() == "cpu"


def test_cpu_model_by_ram(linux, monkeypatch):
    monkeypatch.setattr(hw.shutil, "which", which({}))
    assert hw.detect_backend() == "cpu"
    assert hw.whisper_model_for("cpu", ram=16) == "large-v3-turbo"
    assert hw.whisper_model_for("cpu", ram=4) == "small"


def test_whispercpp(linux, monkeypatch, tmp_path):
    model = tmp_path / "ggml.bin"
    model.write_bytes(b"x")
    monkeypatch.setattr(hw.shutil, "which", which({"whisper-cli": "/usr/bin/whisper-cli"}))
    assert hw.detect_backend(whispercpp_model=str(model)) == "whispercpp"
    assert hw.whisper_model_for("whispercpp", whispercpp_model=str(model)) == str(model)
    # model missing or no binary -> normal detection
    assert hw.detect_backend(whispercpp_model=str(tmp_path / "nope.bin")) == "cpu"
    monkeypatch.setattr(hw.shutil, "which", which({}))
    assert hw.detect_backend(whispercpp_model=str(model)) == "cpu"


def test_override(mac):
    assert hw.detect_backend("cpu") == "cpu"
    with pytest.raises(ValueError):
        hw.detect_backend("tpu")


@pytest.mark.parametrize("pulled,ram,vram,expected", [
    (["gemma4:e4b-mlx", "gemma4:26b-mlx", "qwen3.8:27b-mlx"], 48, 0, ("gemma4:26b-mlx", True)),
    (["gemma4:31b", "qwen3.8:27b-q4_K_M"], 48, 0, ("qwen3.8:27b-q4_K_M", True)),
    (["gemma4:e4b"], 64, 0, ("gemma4:e4b", True)),
    (["llama3:8b", "qwen3-embedding:0.6b"], 48, 0, ("gemma4:26b", False)),
    ([], 16, 24, ("gemma4:26b", False)),
    ([], 16, 8, ("gemma4:e4b", False)),
    (None, 31, 0, ("gemma4:e4b", False)),
    (["gemma4:26bx"], 8, 0, ("gemma4:e4b", False)),
])
def test_pick_llm(pulled, ram, vram, expected):
    assert hw.pick_llm(pulled, ram, vram) == expected


def test_ollama_models_cli_fallback(monkeypatch):
    monkeypatch.setattr(hw.urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(OSError("down")))
    monkeypatch.setattr(hw.shutil, "which", which({"ollama": "/usr/bin/ollama"}))
    fake_smi(monkeypatch, "NAME ID SIZE MODIFIED\ngemma4:26b-mlx f0f 18 GB 2 months ago\n")
    assert hw.ollama_models("http://x") == ["gemma4:26b-mlx"]
    monkeypatch.setattr(hw.shutil, "which", which({}))
    assert hw.ollama_models("http://x") is None


def test_detect_shape(mac, monkeypatch):
    monkeypatch.setattr(hw, "ollama_models", lambda url: ["gemma4:e4b-mlx"])
    monkeypatch.setattr(hw, "ram_gb", lambda: 48.0)
    d = hw.detect()
    assert d["backend"] == "mlx" and d["llm"] == "gemma4:e4b-mlx" and d["llm_pulled"]
    assert d["ram_gb"] == 48.0 and d["ollama_reachable"]
