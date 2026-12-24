import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import __version__, ui
from .config import config_dir, config_path, load_config


def _ok(label, detail=""):
    print("  " + ui.success("✓") + f" {label}" + ("  " + ui.dim(detail) if detail else ""))


def _warn(label, detail=""):
    print("  " + ui.warn("⚠") + f" {label}" + ("  " + ui.dim(detail) if detail else ""))


def _fail(label, detail=""):
    print("  " + ui.error("✗") + f" {label}" + ("  " + ui.dim(detail) if detail else ""))


def _check(label, ok, detail=""):
    if ok:
        _ok(label, detail)
    else:
        _fail(label, detail)
    return ok


def _which(name):
    return shutil.which(name)


def run_doctor():
    print()
    print("  " + ui.bold(ui.accent("CachTool doctor")) + "  " + ui.dim(f"v{__version__}"))
    print()

    _ok("Python", sys.version.split()[0])

    cfg = load_config()
    _ok("Конфиг", str(config_path()))
    _ok("Рабочий каталог", str(Path.cwd()))

    base_url = cfg.get("base_url", "")
    _ok("Провайдер", base_url or "не настроен")
    model = cfg.get("model", "")
    _ok("Модель", model or "не настроена")

    # Ollama
    ollama = _which("ollama")
    _check("Ollama", bool(ollama), ollama or "не найден в PATH")
    if ollama:
        try:
            out = subprocess.run(
                ["ollama", "list"], capture_output=True, text=True, timeout=10
            )
            if out.returncode == 0:
                models = [line.split()[0] for line in out.stdout.splitlines()[1:] if line.strip()]
                if model and model in models:
                    _ok("Модель Ollama", model)
                elif models:
                    _warn("Модель Ollama", "установлены: " + ", ".join(models[:5]))
                else:
                    _warn("Модель Ollama", "нет загруженных моделей (ollama pull ...)")
            else:
                _warn("Ollama list", out.stderr.strip() or "ошибка")
        except Exception as exc:
            _warn("Ollama", str(exc))

    # sudo
    if cfg.get("sudo_password"):
        _ok("Пароль sudo", "сохранён")
    else:
        _warn("Пароль sudo", "не сохранён (можно сохранить через /s)")

    # голос
    arecord = _which("arecord")
    espeak = _which("espeak-ng") or _which("espeak")
    whisper = _which("whisper-cli") or _which("whisper-cpp") or _which("main")
    _check("Запись звука (arecord)", bool(arecord), arecord or "pacman -S alsa-utils")
    _check("Озвучка (espeak-ng)", bool(espeak), espeak or "pacman -S espeak-ng")
    _check("Распознавание (whisper-cli)", bool(whisper), whisper or "paru -S whisper.cpp")

    # модель whisper
    whisper_model = cfg.get("whisper_model")
    if whisper_model:
        _check("Файл модели whisper", Path(whisper_model).exists(), whisper_model)
    else:
        data_dir = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))) / "cachy-agent" / "whisper"
        found = list(data_dir.glob("*.bin")) if data_dir.exists() else []
        if found:
            _ok("Модель whisper", str(found[0]))
        else:
            _warn("Модель whisper", f"не найдена в {data_dir}")

    # мышь/клавиатура
    for tool in ("ydotool", "wtype", "xdotool"):
        path = _which(tool)
        if path:
            _ok(tool, path)
    if not any(_which(t) for t in ("ydotool", "wtype", "xdotool")):
        _warn("Мышь/клавиатура", "не установлены (pacman -S ydotool wtype / xdotool)")

    # интернет
    try:
        import urllib.request
        urllib.request.urlopen("https://github.com", timeout=5)
        _ok("Интернет", "доступен")
    except Exception:
        _fail("Интернет", "нет соединения")

    print()
    print("  " + ui.dim("Готово. Если что-то отмечено ✗ — поставь недостающее и запусти снова."))
    print()
    return 0
