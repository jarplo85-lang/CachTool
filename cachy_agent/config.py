"""Загрузка, сохранение и мастер настройки cachy-agent."""

import getpass
import json
import os
import sys
from pathlib import Path

APP_NAME = "cachy-agent"

PRESETS = [
    ("OpenRouter", "https://openrouter.ai/api/v1"),
    ("OpenAI", "https://api.openai.com/v1"),
    ("Ollama (локально)", "http://localhost:11434/v1"),
    ("Другой (свой URL)", ""),
]

DEFAULTS = {
    "api_key": "",
    "base_url": "https://openrouter.ai/api/v1",
    "model": "anthropic/claude-sonnet-4.5",
    "mode": "user",
    "sudo_password": "",
    "confirm": True,
    "max_steps": 30,
    "auto_fix_rounds": 3,
    "timeout": 600,
    "voice": True,
    "tts": True,
    "voice_lang": "ru",
    "whisper_model": "",
}

MODES = ("user", "auto", "game")
MODE_NOTES = {
    "user": "пользователь подтверждает",
    "auto": "ИИ решает сам",
    "game": "ИИ играет, остановить — Ctrl+C",
}


def config_dir():
    override = os.environ.get("CACHY_AGENT_CONFIG_DIR")
    if override:
        return Path(override).expanduser()
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg).expanduser() if xdg else Path.home() / ".config"
    return base / APP_NAME


def config_path():
    return config_dir() / "config.json"


def load_config():
    cfg = dict(DEFAULTS)
    path = config_path()
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                cfg.update(data)
                # Старые конфиги: confirm=False означает автономный режим.
                if "mode" not in data and data.get("confirm") is False:
                    cfg["mode"] = "auto"
        except (OSError, ValueError) as exc:
            print(
                f"Предупреждение: не удалось прочитать {path}: {exc}",
                file=sys.stderr,
            )

    env_key = os.environ.get("CACHY_AGENT_API_KEY") or os.environ.get("OPENAI_API_KEY")
    if env_key:
        cfg["api_key"] = env_key
    if os.environ.get("CACHY_AGENT_BASE_URL"):
        cfg["base_url"] = os.environ["CACHY_AGENT_BASE_URL"]
    if os.environ.get("CACHY_AGENT_MODEL"):
        cfg["model"] = os.environ["CACHY_AGENT_MODEL"]
    if os.environ.get("CACHY_AGENT_SUDO_PASSWORD"):
        cfg["sudo_password"] = os.environ["CACHY_AGENT_SUDO_PASSWORD"]
    if cfg.get("mode") not in MODES:
        cfg["mode"] = "user"
    return cfg


def save_config(cfg):
    directory = config_dir()
    directory.mkdir(parents=True, exist_ok=True)
    path = config_path()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def mask_key(key):
    if not key:
        return "(не задан)"
    if len(key) <= 10:
        return "***"
    return key[:4] + "…" + key[-4:]


def needs_api_key(cfg):
    base = (cfg.get("base_url") or "").lower()
    return not ("localhost" in base or "127.0.0.1" in base or "::1" in base)


def show_config(cfg):
    print(f"Файл конфигурации: {config_path()}")
    print(f"API URL:           {cfg.get('base_url')}")
    print(f"Модель:            {cfg.get('model')}")
    print(f"API-ключ:          {mask_key(cfg.get('api_key', ''))}")
    mode = cfg.get("mode", "user")
    print(f"Режим:             {mode} ({MODE_NOTES.get(mode, MODE_NOTES['user'])})")
    print(f"Пароль sudo:       {'сохранён' if cfg.get('sudo_password') else '(не задан)'}")
    print(f"Голосовой ввод:    {'вкл' if cfg.get('voice', True) else 'выкл'}")
    print(f"Озвучка ответов:   {'вкл' if cfg.get('tts', True) else 'выкл'} (язык: {cfg.get('voice_lang', 'ru')})")
    print(f"Модель голоса:     {cfg.get('whisper_model') or '(ищется автоматически)'}")
    print(f"Лимит шагов:       {cfg.get('max_steps', 30)}")
    print(f"Автоисправление:   {cfg.get('auto_fix_rounds', 3)} попытки (в режимах auto и game)")


def _ask(prompt_text, default=""):
    suffix = f" [{default}]" if default else ""
    answer = input(f"{prompt_text}{suffix}: ").strip()
    return answer or default


def run_setup():
    if not sys.stdin.isatty():
        print("Мастер setup нужно запускать в интерактивном терминале.")
        return 1

    cfg = load_config()
    print("Настройка cachy-agent")
    print("Если выберешь Ollama (пункт 3), модель будет работать на твоём компьютере")
    print("и API-ключ не понадобится. Ключ для внешних сервисов хранится только")
    print("в локальном файле, доступном только твоему пользователю.")
    print()
    for i, (title, url) in enumerate(PRESETS, 1):
        note = f" — {url}" if url else ""
        print(f"  {i}. {title}{note}")

    current = cfg.get("base_url", "")
    default_idx = next(
        (str(i) for i, (_, url) in enumerate(PRESETS, 1) if url and url == current),
        str(len(PRESETS)),
    )
    print()

    while True:
        choice = _ask("Провайдер", default_idx)
        if choice.isdigit() and 1 <= int(choice) <= len(PRESETS):
            break
        print("Введи номер от 1 до", len(PRESETS))

    title, url = PRESETS[int(choice) - 1]
    if url:
        base_url = url
    else:
        while True:
            base_url = _ask("Базовый URL API (например, http://localhost:8080/v1)")
            if base_url:
                break
            print("URL не может быть пустым.")
        if not base_url.startswith(("http://", "https://")):
            base_url = "https://" + base_url

    print(f"\nПровайдер: {title} ({base_url})")
    existing_key = cfg.get("api_key", "")
    is_local = "localhost" in base_url or "127.0.0.1" in base_url
    if is_local:
        api_key = existing_key
        print("API-ключ не нужен: модель работает на этом компьютере.")
    else:
        key_hint = " (Enter — оставить текущий)" if existing_key else ""
        try:
            entered = getpass.getpass(f"API-ключ{key_hint}: ")
        except (EOFError, KeyboardInterrupt):
            print("\nОтменено.")
            return 130
        api_key = entered.strip() or existing_key
        if not api_key:
            print("Внимание: ключ пустой. Запросы к внешнему API, скорее всего, не пройдут.")

    default_model = cfg.get("model", DEFAULTS["model"])
    if choice == "3" and default_model == DEFAULTS["model"]:
        default_model = "qwen2.5-coder:7b"
    model = _ask("Модель (Enter — оставить)", default_model)

    print("\nРежим работы:")
    print("  1. Ручной — ты подтверждаешь y/n перед действиями")
    print("  2. Авто — ИИ сам отвечает y/n и всё делает без спроса")
    print("  3. Игра — ИИ сам открывает игру и играет, остановить можно Ctrl+C")
    default_mode = {"auto": "2", "game": "3"}.get(cfg.get("mode"), "1")
    while True:
        mode_choice = _ask("Режим", default_mode)
        if mode_choice in ("1", "2", "3"):
            break
        print("Введи 1, 2 или 3")
    mode = {"1": "user", "2": "auto", "3": "game"}[mode_choice]

    existing_sudo = cfg.get("sudo_password", "")
    sudo_hint = " (Enter — оставить текущий)" if existing_sudo else " (Enter — пропустить)"
    try:
        entered_sudo = getpass.getpass(f"Пароль sudo/root{sudo_hint}: ")
    except (EOFError, KeyboardInterrupt):
        print("\nОтменено.")
        return 130
    sudo_password = entered_sudo or existing_sudo

    cfg.update(
        {
            "api_key": api_key,
            "base_url": base_url.rstrip("/"),
            "model": model,
            "mode": mode,
            "sudo_password": sudo_password,
            "confirm": mode == "user",
        }
    )
    save_config(cfg)
    print(f"\nСохранено: {config_path()}")
    print("Готово! Теперь запусти короткую команду: ca")
    return 0
