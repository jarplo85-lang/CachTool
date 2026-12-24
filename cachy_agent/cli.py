"""Командная строка cachy-agent: одноразовый запуск и интерактивный режим."""

import argparse
import getpass
import os
import sys
from pathlib import Path

from . import __version__, ui, voice
from .agent import Agent, Interrupted
from .config import (
    load_config,
    needs_api_key,
    run_setup,
    save_config,
    show_config,
)

HELP = """Короткие команды в диалоге:
  /h            — эта справка
  /c            — забыть прошлый разговор
  /u            — спрашивать у тебя разрешение (режим user, ручной)
  /a            — ИИ всё делает сам (режим auto)
  /g            — ИИ открывает игру и играет (режим game), стоп — Ctrl+C
  /s            — сохранить пароль администратора (sudo)
  /г            — включить или выключить озвучку ответов
  /q            — выйти
  /m имя        — сменить модель на этот разговор
  /mode user|auto|game — то же, что /u, /a и /g

Игра:
  В игровом режиме ИИ сам открывает игру и нажимает клавиши/кликает мышью.
  Остановить его можно в любой момент: Ctrl+C в окне терминала.
  В игре нажми Alt+Tab, чтобы перейти в терминал, потом Ctrl+C.
  ИИ не видит экран — он действует по твоим словам и вслепую.

Голос:
  Enter (коротко) — отправить набранный текст
  Enter (зажать)  — говорить, отпустить — отправить голос

Как запускать:
  ca                                — просто запустить и общаться
  ca "поставь htop и покажи версию" — одна задача
  ca -y "обнови систему"           — без вопросов, ИИ делает сам (осторожно!)
  ca -C ~/игры/папка "что тут?"   — работать в другой папке
"""

# Короткие псевдонимы: пользователь не любит длинные команды.
SHORT_COMMANDS = {
    "/h": "/help",
    "/?": "/help",
    "/помощь": "/help",
    "/c": "/clear",
    "/очистить": "/clear",
    "/q": "/exit",
    "/quit": "/exit",
    "/выход": "/exit",
    "/s": "/sudo",
    "/пароль": "/sudo",
    "/г": "/voice",
    "/голос": "/voice",
    "/звук": "/voice",
    "/u": "/mode user",
    "/спросить": "/mode user",
    "/a": "/mode auto",
    "/сам": "/mode auto",
    "/g": "/mode game",
    "/игра": "/mode game",
    "/игру": "/mode game",
}
SHORT_PREFIXES = {
    "/m ": "/model ",
    "/м ": "/model ",
    "/s ": "/sudo ",
}


def _expand_command(line):
    """Развернуть короткую команду в полную."""
    if line in ("?", "h", "помощь"):
        return "/help"
    if line in SHORT_COMMANDS:
        return SHORT_COMMANDS[line]
    for prefix, full in SHORT_PREFIXES.items():
        if line.startswith(prefix):
            return full + line[len(prefix):]
    return line


class _StyledFormatter(argparse.RawDescriptionHelpFormatter):
    """Подсветка usage и флагов в --help, если вывод в терминал."""

    def _format_usage(self, usage, actions, groups, prefix):
        text = super()._format_usage(usage, actions, groups, prefix)
        if ui.COLOR:
            text = text.replace("usage:", ui.bold(ui.accent("usage:")), 1)
        return text

    def _format_action_invocation(self, action):
        text = super()._format_action_invocation(action)
        return ui.accent(text) if ui.COLOR else text


def _build_parser():
    parser = argparse.ArgumentParser(
        prog="ca",
        description="CachTool — ИИ-ассистент в терминале CachyOS: выполняет задачи командами и правкой файлов.",
        epilog=HELP,
        formatter_class=_StyledFormatter,
    )
    parser.add_argument("prompt", nargs="*", help="текст задачи; без него запускается диалог")
    parser.add_argument(
        "-y", "--yes", action="store_true",
        help="не спрашивать подтверждение (то же, что --mode auto)",
    )
    parser.add_argument(
        "--mode", choices=("user", "auto", "game"),
        help=(
            "режим на сессию: user — подтверждаешь ты, auto — ИИ решает сам, "
            "game — ИИ открывает игру и играет (стоп — Ctrl+C)"
        ),
    )
    parser.add_argument(
        "-C", "--root", default=os.getcwd(),
        help="рабочая папка агента (по умолчанию текущая)",
    )
    parser.add_argument("-m", "--model", help="модель на эту сессию")
    parser.add_argument("--base-url", help="базовый URL API на эту сессию")
    parser.add_argument(
        "--show-config", action="store_true", help="показать конфигурацию и выйти"
    )
    parser.add_argument("-V", "--version", action="version", version=f"CachTool {__version__}")
    return parser


def _apply_session_overrides(cfg, args):
    if getattr(args, "model", None):
        cfg["model"] = args.model
    if getattr(args, "base_url", None):
        cfg["base_url"] = args.base_url.rstrip("/")
    if getattr(args, "mode", None):
        cfg["mode"] = args.mode
    if getattr(args, "yes", False):
        cfg["mode"] = "auto"
    return cfg


def _ask_sudo_password(cfg):
    """Спросить пароль sudo при старте, если он ещё не сохранён."""
    if cfg.get("sudo_password"):
        return
    if not sys.stdin.isatty():
        return
    try:
        entered = getpass.getpass(ui.accent("  Пароль sudo/root") + ui.dim(" (Enter — не сохранять): ") + "").strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return
    if entered:
        cfg["sudo_password"] = entered
        save_config(cfg)
        print("  " + ui.success("✓") + " Пароль sudo сохранён в config.json " + ui.dim("(права 600)"))


def _print_banner(cfg, root):
    ui.banner(
        __version__,
        cfg["model"],
        root,
        cfg.get("mode", "user"),
        bool(cfg.get("sudo_password")),
    )


def repl(agent):
    _print_banner(agent.cfg, agent.root)
    reader = voice.LineReader(agent.cfg)
    if reader.voice_ready:
        print(
            "  " + ui.dim("Голос: зажми Enter — говори, отпусти — отправлю. Короткий Enter — отправить текст.")
        )
    else:
        print("  " + ui.dim("Голосовой ввод выключен: " + reader.reason))
    print()
    tts_warned = False
    while True:
        try:
            line = reader.read(ui.bold(ui.accent("❯ "))).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        line = _expand_command(line)
        if line in ("/exit", "/quit", "exit", "quit"):
            break
        if line == "/help":
            ui.repl_help()
            continue
        if line == "/clear":
            agent.reset()
            print("  " + ui.success("✓") + " Контекст очищен.")
            continue
        if line.startswith("/voice"):
            parts = line.split(maxsplit=1)
            arg = parts[1].strip().lower() if len(parts) > 1 else ""
            if arg in ("on", "вкл", "включить", "1"):
                agent.cfg["tts"] = True
            elif arg in ("off", "выкл", "выключить", "0"):
                agent.cfg["tts"] = False
            else:
                agent.cfg["tts"] = not agent.cfg.get("tts", True)
            if not agent.cfg["tts"]:
                voice.stop_speaking()
            save_config(agent.cfg)
            state = ui.success("включена") if agent.cfg["tts"] else ui.muted("выключена")
            print("  " + ui.muted("Озвучка ответов: ") + state)
            if agent.cfg["tts"] and not voice.tts_ready():
                print(
                    "  " + ui.warn("⚠ Нет программы-озвучки. Поставь: ")
                    + ui.accent("sudo pacman -S --needed espeak-ng")
                )
            continue
        if line.startswith("/model"):
            parts = line.split(maxsplit=1)
            if len(parts) == 1:
                print("  " + ui.muted("Модель: ") + ui.accent(agent.cfg["model"]))
            else:
                agent.cfg["model"] = parts[1].strip()
                print("  " + ui.success("✓") + " Модель на сессию: " + ui.accent(agent.cfg["model"]))
            continue
        if line.startswith("/mode"):
            parts = line.split(maxsplit=1)
            if len(parts) == 1:
                current = agent.cfg.get("mode", "user")
                painted = ui.success(current) if current == "user" else ui.warn(current)
                print("  " + ui.muted("Режим: ") + painted)
                continue
            value = parts[1].strip().lower()
            if value in ("1", "user", "ручной", "пользователь", "пользовательский"):
                value = "user"
            elif value in ("2", "auto", "авто", "автономный"):
                value = "auto"
            elif value in ("3", "game", "игра", "игру", "игровой"):
                value = "game"
            else:
                print(
                    "  " + ui.warn("Непонятно. ")
                    + "Напиши /u — спрашивать тебя, /a — делать самому, /g — играть."
                )
                continue
            agent.cfg["mode"] = value
            agent.auto_approve = False
            agent.refresh_mode()
            if value == "auto":
                print("  " + ui.warn("⚠ Режим авто: ИИ сам разрешает команды, запись файлов и ввод. Осторожно!"))
            elif value == "game":
                print("  " + ui.warn("⚠ Режим игры: ИИ сам открывает игру и играет. Остановить: Ctrl+C в терминале."))
                print("  " + ui.dim("Скажи, во что играть: например, «открой игру X и поиграй»."))
            else:
                print("  " + ui.success("✓") + " Ручной режим: подтверждения y/n.")
            continue
        if line.startswith("/sudo"):
            parts = line.split(maxsplit=1)
            arg = parts[1].strip() if len(parts) > 1 else ""
            if arg in ("clear", "off", "-", "сброс", "удалить"):
                agent.cfg["sudo_password"] = ""
                save_config(agent.cfg)
                print("  " + ui.success("✓") + " Пароль sudo удалён из config.json.")
                continue
            if not arg:
                state = ui.success("сохранён") if agent.cfg.get("sudo_password") else ui.muted("не задан")
                print("  " + ui.muted("Пароль sudo: ") + state)
                try:
                    arg = getpass.getpass(ui.accent("  Новый пароль sudo") + ui.dim(" (Enter — оставить как есть): ") + "").strip()
                except (EOFError, KeyboardInterrupt):
                    print()
                    continue
            if arg:
                agent.cfg["sudo_password"] = arg
                agent.cfg["confirm"] = agent.cfg.get("mode", "user") == "user"
                save_config(agent.cfg)
                print("  " + ui.success("✓") + " Пароль sudo сохранён в config.json " + ui.dim("(права 600)"))
            continue
        voice.stop_speaking()
        agent.last_answer = ""
        try:
            agent.run(line)
        except (Interrupted, KeyboardInterrupt):
            if agent.is_game():
                agent.stop_game()
                print(ui.warn("  ⚠ Игра остановлена."))
            else:
                print(ui.warn("  ⚠ Прервано."))
        print()
        if agent.cfg.get("tts") and agent.last_answer:
            if not voice.speak(agent.last_answer, agent.cfg) and not tts_warned:
                tts_warned = True
                print(
                    "  " + ui.warn("⚠ Озвучка недоступна. Поставь: ")
                    + ui.accent("sudo pacman -S --needed espeak-ng")
                )
    voice.stop_speaking()
    print("  " + ui.dim("До связи."))
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)

    if argv and argv[0] == "setup":
        return run_setup()

    if argv and argv[0] == "doctor":
        from .doctor import run_doctor
        return run_doctor()

    if argv and argv[0] == "update":
        from .update import check_update, run_update
        if len(argv) > 1 and argv[1] in ("--check", "check", "-c"):
            return check_update()
        return run_update()

    if argv and argv[0] == "backup":
        import shutil
        from datetime import datetime
        from .config import config_path
        src = config_path()
        if not src.exists():
            print(ui.warn("⚠ Файл настроек не найден: " + str(src)))
            return 1
        dst = src.with_name(src.name + ".bak." + datetime.now().strftime("%Y%m%d-%H%M%S"))
        shutil.copy2(src, dst)
        print(ui.success("✓") + " Резервная копия: " + ui.accent(str(dst)))
        return 0

    if argv and argv[0] == "backup-games":
        from .backup import backup_games
        return backup_games()

    if argv and argv[0] == "config":
        from .config import config_path
        path = config_path()
        print(ui.muted("Файл настроек: ") + ui.accent(str(path)))
        editor = os.environ.get("EDITOR") or os.environ.get("VISUAL")
        if editor and path.exists():
            os.system(f'{editor} "{path}"')
        return 0

    if argv and argv[0] == "uninstall":
        import shutil
        from .config import config_dir, config_path
        data_dir = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))) / "cachy-agent"
        bin_dir = Path.home() / ".local/bin"
        fish_conf = Path.home() / ".config/fish/conf.d/cachy-agent.fish"
        removed = []
        for item in (data_dir, config_dir(), fish_conf):
            if item.exists():
                if item.is_dir():
                    shutil.rmtree(item, ignore_errors=True)
                else:
                    item.unlink(missing_ok=True)
                removed.append(str(item))
        for name in ("ca", "cachy-agent"):
            wrapper = bin_dir / name
            if wrapper.exists():
                wrapper.unlink(missing_ok=True)
                removed.append(str(wrapper))
        print(ui.success("✓") + " Удалено:")
        for item in removed:
            print("    " + ui.dim(item))
        if not removed:
            print("    " + ui.dim("ничего не найдено"))
        return 0

    parser = _build_parser()
    args = parser.parse_args(argv)
    cfg = _apply_session_overrides(load_config(), args)

    if args.show_config:
        show_config(cfg)
        return 0

    root = Path(args.root).expanduser()
    try:
        root = root.resolve()
    except OSError as exc:
        print(ui.red(f"Не удалось открыть рабочую папку: {exc}"), file=sys.stderr)
        return 2
    if not root.is_dir():
        print(ui.red(f"Рабочая папка не найдена: {root}"), file=sys.stderr)
        return 2

    if needs_api_key(cfg) and not cfg.get("api_key"):
        print(
            ui.warn("⚠ API-ключ не настроен."),
            file=sys.stderr,
        )
        print(
            "Запусти настройку: ca setup\n"
            "Мастер задаст простые вопросы и всё сохранит сам.",
            file=sys.stderr,
        )
        return 2

    prompt = " ".join(args.prompt).strip()
    if not prompt and not sys.stdin.isatty():
        prompt = sys.stdin.read().strip()

    agent = Agent(cfg, root, auto_approve=args.yes)

    if sys.stdin.isatty():
        _ask_sudo_password(cfg)
        agent.cfg = cfg

    if prompt:
        try:
            agent.run(prompt)
        except (Interrupted, KeyboardInterrupt):
            if agent.is_game():
                agent.stop_game()
                print(ui.warn("  ⚠ Игра остановлена."))
            else:
                print(ui.warn("  ⚠ Прервано."))
            return 130
        if cfg.get("tts") and agent.last_answer:
            if voice.speak(agent.last_answer, cfg):
                # Дать озвучке договорить перед выходом из программы.
                if voice._tts_proc is not None:
                    try:
                        voice._tts_proc.wait(timeout=60)
                    except Exception:
                        pass
        return 0

    if not sys.stdin.isatty():
        print(HELP, file=sys.stderr)
        return 2

    if os.environ.get("CACHY_AGENT_NO_UPDATE_CHECK") is None:
        try:
            from .update import fetch_latest_version
            latest = fetch_latest_version(timeout=2)
            if latest and latest != __version__:
                print(
                    "  " + ui.warn("⚠")
                    + f" Доступна новая версия CachTool: {latest} (у тебя {__version__}). "
                    + ui.dim("Обновить: ca update")
                )
        except Exception:
            pass

    return repl(agent)
