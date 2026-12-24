"""Диагностика окружения: что установлено, что работает, что чинить."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import __version__, ui
from .config import load_config, config_path, needs_api_key
from .voice import input_ready, tts_ready, _find_whisper, _find_model


def _line(label, ok, detail=""):
    mark = ui.success("✓") if ok else ui.warn("✗")
    text = f"  {mark} {label}"
    if detail:
        text += "  " + ui.dim(detail)
    print(text)


def _cmd(name):
    return shutil.which(name)


def run_doctor():
    cfg = load_config()
    print()
    print("  " + ui.bold(ui.accent("CachTool")) + ui.muted(f"  v{__version__} — диагностика"))
    print()

    # Python
    py_ok = sys.version_info >= (3, 9)
    _line("Python 3.9+", py_ok, f"{sys.version.split()[0]}")

    # Config
    path = config_path()
    cfg_ok = path.exists()
    _line("Файл настроек", cfg_ok, str(path))
    if cfg_ok:
        try:
            import json
            json.loads(path.read_text(encoding="utf-8"))
            _line("  config.json читается", True)
        except Exception as exc:
            _line("  config.json читается", False, str(exc))

    # Provider
    base = cfg.get("base_url", "")
    local = not needs_api_key(cfg)
    _line("Провайдер", True, base)
    if local:
        ollama = _cmd("ollama")
        _line("  ollama установлен", bool(ollama), ollama or "sudo pacman -S ollama")
        # service status
        try:
            res = subprocess.run(
                ["systemctl", "is-active", "ollama"],
                capture_output=True, text=True, timeout=5,
            )
            active = res.stdout.strip() == "active"
            _line("  служба ollama", active, res.stdout.strip() or "не запущена")
        except Exception:
            _line("  служба ollama", False, "systemctl недоступен")
        # model
        if ollama:
            try:
                res = subprocess.run(
                    [ollama, "list"], capture_output=True, text=True, timeout=10,
                )
                model = cfg.get("model", "")
                present = model.split(":")[0] in res.stdout
                _line("  модель в ollama", present, model)
            except Exception as exc:
                _line("  модель в ollama", False, str(exc))
    else:
        key = cfg.get("api_key", "")
        _line("  API-ключ", bool(key), "задан" if key else "не задан — ca setup")
        # reachability
        try:
            import urllib.request
            urllib.request.urlopen(base.rstrip("/") + "/models", timeout=5)
            _line("  сервер отвечает", True)
        except Exception as exc:
            _line("  сервер отвечает", False, str(exc)[:60])

    # Sudo
    _line("Пароль sudo сохранён", bool(cfg.get("sudo_password")), "да" if cfg.get("sudo_password") else "нет (ca setup)")

    # Voice
    ready, reason = input_ready(cfg)
    _line("Голосовой ввод", bool(ready), "" if ready else reason)
    _line("Озвучка ответов (TTS)", tts_ready(), "espeak-ng/espeak/spd-say")
    whisper = _find_whisper()
    _line("  whisper.cpp", bool(whisper), whisper or "paru -S whisper.cpp")
    model = _find_model(cfg)
    _line("  модель whisper", bool(model), str(model) if model else "нет файла ggml-*.bin")
    recorder = None
    for name in ("arecord", "pw-record", "parecord"):
        if _cmd(name):
            recorder = name
            break
    _line("  запись звука", bool(recorder), recorder or "sudo pacman -S alsa-utils")

    # Mouse/keyboard tools
    session = os.environ.get("XDG_SESSION_TYPE", "").lower()
    if session == "x11":
        _line("Инструменты X11", bool(_cmd("xdotool")), "xdotool")
    else:
        _line("wtype (Wayland)", bool(_cmd("wtype")), "sudo pacman -S wtype")
        _line("ydotool (Wayland)", bool(_cmd("ydotool")), "sudo pacman -S ydotool")

    # Update check
    print()
    try:
        from .update import fetch_latest_version
        latest = fetch_latest_version(timeout=4)
        if latest:
            if latest == __version__:
                _line("Версия актуальна", True, latest)
            else:
                _line("Доступна новая версия", False, f"{latest} (у тебя {__version__}) — ca update")
        else:
            _line("Проверка обновлений", False, "нет интернета")
    except Exception as exc:
        _line("Проверка обновлений", False, str(exc)[:60])

    print()
    print("  " + ui.muted("Подсказка: ca setup — настроить заново, ca update — обновить."))
    print()
    return 0
