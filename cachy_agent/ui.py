"""ANSI-оформление вывода: палитра, рамки, баннер, бейджи и спиннер.

Цвета отключаются, если вывод не в терминал, задан NO_COLOR или нет
поддержки. Truecolor используется, когда терминал его заявляет, иначе
берётся 256-цветная палитра.
"""

import os
import re
import shutil
import sys
import threading
import time

_NO_COLOR = os.environ.get("NO_COLOR") is not None
_FORCE = bool(os.environ.get("FORCE_COLOR"))
COLOR = (sys.stdout.isatty() or _FORCE) and not _NO_COLOR
# Плавные анимации: только в настоящем терминале и без NO_COLOR.
# Отключаются переменной CACHY_AGENT_NO_ANIM=1.
ANIM = (
    COLOR
    and sys.stdout.isatty()
    and os.environ.get("CACHY_AGENT_NO_ANIM") is None
)
_TERM = os.environ.get("TERM", "").lower()
_TRUE = COLOR and (
    os.environ.get("COLORTERM", "").lower() in ("truecolor", "24bit")
    or "truecolor" in _TERM
    or "kitty" in _TERM
    or "wezterm" in _TERM
)

_ANSI_RE = re.compile(r"\033\[[0-9;]*m")

# имя → (r,g,b для truecolor, номер для 256 цветов)
_PALETTE = {
    "accent": ("125;211;252", 117),
    "violet": ("196;181;253", 141),
    "pink": ("244;114;182", 211),
    "muted": ("148;163;184", 245),
    "success": ("134;239;172", 120),
    "warn": ("253;224;71", 221),
    "error": ("248;113;113", 203),
}


def _fg(name, text):
    if not COLOR:
        return text
    rgb, idx = _PALETTE[name]
    if _TRUE:
        return f"\033[38;2;{rgb}m{text}\033[0m"
    return f"\033[38;5;{idx}m{text}\033[0m"


def _style(code, text):
    if not COLOR:
        return text
    return f"\033[{code}m{text}\033[0m"


def bold(text):
    return _style("1", text)


def dim(text):
    return _style("2", text)


def italic(text):
    return _style("3", text)


def accent(text):
    return _fg("accent", text)


def violet(text):
    return _fg("violet", text)


def pink(text):
    return _fg("pink", text)


def muted(text):
    return _fg("muted", text)


def success(text):
    return _fg("success", text)


def warn(text):
    return _fg("warn", text)


def error(text):
    return _fg("error", text)


# Старые имена для совместимости.
def cyan(text):
    return accent(text)


def green(text):
    return success(text)


def yellow(text):
    return warn(text)


def red(text):
    return error(text)


def strip_ansi(text):
    return _ANSI_RE.sub("", text or "")


def visible_len(text):
    return len(strip_ansi(text))


def term_width(default=68):
    try:
        columns = shutil.get_terminal_size((default, 24)).columns
    except Exception:
        columns = default
    return max(46, min(columns, 72))


def _fit(text, width):
    """Обрезать строку до width видимых символов, добавив многоточие."""
    if width <= 0:
        return ""
    if len(text) <= width:
        return text
    if width == 1:
        return text[:1]
    return text[: width - 1] + "…"


def _pad_styled(styled, width):
    return styled + " " * max(0, width - visible_len(styled))


def short_path(path):
    """Сократить домашнюю папку до ~."""
    text = str(path)
    home = os.path.expanduser("~")
    if home and home != "~" and (text == home or text.startswith(home + os.sep)):
        text = "~" + text[len(home):]
    return text


def badge(text, kind="accent"):
    """Цветная плашка: текст с фоном, читается в любом терминале."""
    if not COLOR:
        return f"[{text}]"
    rgb, idx = _PALETTE.get(kind, _PALETTE["accent"])
    if _TRUE:
        return f"\033[48;2;{rgb}m\033[30m {text} \033[0m"
    return f"\033[48;5;{idx}m\033[30m {text} \033[0m"


def _reveal(lines, delay=0.03):
    """Плавно показать строки одну за другой (без анимации — сразу)."""
    if not ANIM:
        print("\n".join(lines))
        return
    for line in lines:
        sys.stdout.write(line + "\n")
        sys.stdout.flush()
        time.sleep(delay)


def banner(version, model, root, mode, sudo_saved):
    """Приветственная рамка с основными настройками сессии.

    mode — "user", "auto" или "game" (можно передать True — тогда auto).
    """
    if mode is True:
        mode = "auto"
    width = term_width()
    inner = width - 6
    title_plain = f"◆ cachy-agent v{version}"
    title = f"{accent('◆')} {bold('cachy-agent')} {muted('v' + str(version))}"
    fill = max(0, width - 7 - len(title_plain))
    lines = []
    lines.append("  " + accent("╭─ ") + title + accent(" " + "─" * fill + "╮"))
    sub = muted("ИИ-ассистент в терминале CachyOS")
    lines.append("  " + accent("│") + " " + _pad_styled(sub, inner) + " " + accent("│"))

    if mode == "game":
        mode_styled = violet("● игра")
        mode_plain = "● игра"
    elif mode == "auto":
        mode_styled = warn("● авто")
        mode_plain = "● авто"
    else:
        mode_styled = success("● ручной")
        mode_plain = "● ручной"
    if sudo_saved:
        sudo_styled = success("✓ пароль сохранён")
        sudo_plain = "✓ пароль сохранён"
    else:
        sudo_styled = muted("○ не задан")
        sudo_plain = "○ не задан"

    rows = [
        ("модель", model, lambda s: accent(s)),
        ("папка", short_path(root), lambda s: accent(s)),
        ("режим", mode_plain, lambda _s: mode_styled),
        ("sudo", sudo_plain, lambda _s: sudo_styled),
    ]
    label_width = 7
    value_width = max(8, inner - label_width - 2)
    lines.append("  " + accent("├" + "─" * (width - 4) + "┤"))
    for label, value, paint in rows:
        shown = _fit(str(value), value_width)
        line = muted(label.ljust(label_width)) + "  " + paint(shown)
        lines.append("  " + accent("│") + " " + _pad_styled(line, inner) + " " + accent("│"))
    lines.append("  " + accent("╰" + "─" * (width - 4) + "╯"))
    hint = "/h справка · /u ручной · /a авто · /g игра · /г звук · /q выход"
    lines.append("  " + dim(_fit(hint, width - 2)))
    print()
    _reveal(lines)


def tool_head(name, summary, extra=()):
    """Строка вызова инструмента и необязательные подробности."""
    first = _fit(summary, max(20, term_width() - 6 - len(name)))
    print(f"  {violet('◆')} {bold(violet(name))} {muted(first)}")
    for line in list(extra)[:30]:
        print("    " + dim(_fit(line, term_width() - 4)))


def tool_result(text):
    """Короткая строка результата инструмента для вывода в поток."""
    text = (text or "").strip()
    if not text:
        return "  " + success("↳") + " " + muted("готово")
    first = text.splitlines()[0]
    first = _fit(first, max(20, term_width() - 6))
    if text.startswith("Ошибка"):
        return "  " + error("↳") + " " + error(first)
    return "  " + success("↳") + " " + muted(first)


def confirm_box(description, hint):
    """Рамка с описанием действия, которое просит подтверждение."""
    width = term_width()
    lines = (description or "").splitlines() or [""]
    print()
    print("  " + warn("╭─ ") + bold(warn("нужно подтверждение")))
    for line in lines[:30]:
        print("  " + warn("│") + " " + _fit(line, width - 4))
    print("  " + warn("╰─ ") + dim(hint))
    print()


def repl_help():
    """Красивая справка для интерактивного режима."""
    rows = [
        ("/h, /help", "эта справка"),
        ("/c", "забыть прошлый разговор (как начать с чистого листа)"),
        ("/u", "ручной режим: спрашивать у тебя разрешение перед действием"),
        ("/a", "режим авто: ИИ делает всё сам, без вопросов"),
        ("/g", "режим игры: ИИ открывает игру и играет, стоп — Ctrl+C"),
        ("/s", "сохранить пароль администратора (потом ИИ сам его вводит)"),
        ("/г", "включить или выключить озвучку ответов голосом"),
        ("/q", "выйти"),
        ("/m имя", "взять другую модель на этот разговор"),
        ("/mode user|auto|game", "то же, что /u, /a и /g, длинная запись"),
    ]
    examples = [
        ("ca", "просто запустить и общаться"),
        ('ca "поставь htop"', "одна задача"),
        ('ca -y "обнови систему"', "без вопросов, ИИ делает сам"),
        ('ca --mode game "поиграй"', "режим игры: ИИ откроет игру и начнёт играть"),
    ]
    print()
    print("  " + bold(accent("Короткие команды")))
    for cmd, text in rows:
        print("    " + accent(cmd.ljust(18)) + muted(text))
    print()
    print("  " + bold(accent("Как запускать")))
    for cmd, text in examples:
        print("    " + accent(cmd.ljust(26)) + muted(text))
    print()
    print("  " + bold(accent("Голос")))
    print("    " + accent("Enter зажать".ljust(18)) + muted("говори; отпустил Enter — ИИ запущен"))
    print("    " + accent("Enter коротко".ljust(18)) + muted("отправить набранный текст"))
    print()
    print("  " + bold(accent("Три режима")))
    print("    " + success("ручной") + "   ИИ спрашивает: y — да, n — нет, a — разрешить всё")
    print("    " + warn("авто") + "     ИИ всё делает сам и сам исправляет ошибки")
    print("    " + violet("игра") + "     ИИ сам открывает игру и играет; остановить — Ctrl+C")
    print("    " + muted("В игре нажми Alt+Tab, перейди в терминал и нажми Ctrl+C."))
    print("    " + muted("ИИ не видит экран: он нажимает клавиши и кликает по твоим словам."))
    print()
    print("  " + muted("Если не знаешь, что делать — просто напиши задачу словами."))
    print()


class Spinner:
    """Лёгкий спиннер на время ожидания ответа модели."""

    FRAMES = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
    COLORS = ("accent", "violet", "pink", "violet")

    def __init__(self, label="думаю"):
        self.label = label.rstrip("…. ")
        self._event = threading.Event()
        self._thread = None
        self._active = False
        self._cleared = False

    def __enter__(self):
        if COLOR and sys.stdout.isatty():
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()
        return self

    def _run(self):
        i = 0
        while not self._event.wait(0.07):
            frame = self.FRAMES[i % len(self.FRAMES)]
            color = self.COLORS[(i // 3) % len(self.COLORS)]
            dots = "." * ((i // 5) % 4)
            try:
                sys.stdout.write(
                    f"\r\033[K  {_fg(color, frame)} {dim(self.label + dots)}"
                )
                sys.stdout.flush()
            except Exception:
                return
            self._active = True
            i += 1

    def stop(self):
        """Остановить спиннер и стереть его строку (можно звать много раз)."""
        if self._cleared:
            return
        self._cleared = True
        self._event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=0.3)
        if self._thread is not None and sys.stdout.isatty():
            try:
                sys.stdout.write("\r\033[K")
                sys.stdout.flush()
            except Exception:
                pass

    def __exit__(self, *exc):
        self.stop()
        return False
