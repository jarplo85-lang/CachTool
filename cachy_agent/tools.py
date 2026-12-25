"""Инструменты агента: shell, файлы, поиск, интернет, мышь и клавиатура."""

import fnmatch
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path

from . import ui, web

SKIP_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".cache",
    "dist",
    "build",
    ".idea",
    ".mypy_cache",
    ".pytest_cache",
    "target",
}

MAX_OUTPUT = 12000
MAX_READ_LINES = 400
MAX_LIST_ENTRIES = 300
MAX_SEARCH_RESULTS = 100

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "run_command",
            "description": (
                "Выполнить shell-команду (bash) в рабочей папке. Возвращает stdout, stderr и код выхода. "
                "Команда не должна ждать интерактивного ввода. Изменяющие команды требуют подтверждения пользователя."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "Команда для выполнения, например: ls -la или cat README.md",
                    },
                    "timeout": {
                        "type": "integer",
                        "description": "Таймаут в секундах (1–600), по умолчанию 120",
                    },
                },
                "required": ["command"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Прочитать текстовый файл в рабочей папке. Возвращает строки с номерами.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Путь к файлу относительно рабочей папки"},
                    "start_line": {"type": "integer", "description": "Первая строка, по умолчанию 1"},
                    "end_line": {"type": "integer", "description": "Последняя строка (не более 400 строк за раз)"},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": (
                "Создать или полностью перезаписать текстовый файл в рабочей папке. "
                "Перед перезаписью существующего файла его стоит прочитать. Требует подтверждения пользователя."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Путь к файлу относительно рабочей папки"},
                    "content": {"type": "string", "description": "Полное новое содержимое файла"},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": "Показать файлы в папке (рекурсивно, без служебных папок вроде .git и node_modules).",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Папка относительно рабочей, по умолчанию ."},
                    "pattern": {"type": "string", "description": "Шаблон имени файла, например *.py (по умолчанию *)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_files",
            "description": "Найти строки по регулярному выражению в файлах рабочей папки.",
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "description": "Регулярное выражение Python"},
                    "path": {"type": "string", "description": "Папка или файл относительно рабочей, по умолчанию ."},
                    "include": {"type": "string", "description": "Шаблон имени файла, например *.py"},
                },
                "required": ["pattern"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": (
                "Найти информацию в интернете (DuckDuckGo). Возвращает заголовки, ссылки и короткие описания. "
                "Чтобы прочитать страницу, передай ссылку в fetch_url."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Поисковый запрос"},
                    "max_results": {"type": "integer", "description": "Сколько результатов вернуть (1–10), по умолчанию 5"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fetch_url",
            "description": "Загрузить веб-страницу по http/https и вернуть её текст без HTML-разметки.",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "Адрес страницы, например https://example.com"},
                    "max_chars": {"type": "integer", "description": "Сколько символов текста вернуть (500–20000), по умолчанию 8000"},
                },
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "mouse",
            "description": (
                "Управление мышью в графическом сеансе. action: move (переместить в x, y), click (button: left/middle/right), "
                "scroll (amount > 0 — вверх, < 0 — вниз), position (показать координаты курсора, только X11)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["move", "click", "scroll", "position"]},
                    "x": {"type": "integer", "description": "Координата X для move"},
                    "y": {"type": "integer", "description": "Координата Y для move"},
                    "button": {"type": "string", "enum": ["left", "middle", "right"], "description": "Кнопка для click, по умолчанию left"},
                    "amount": {"type": "integer", "description": "Число щелчков колеса для scroll, по умолчанию 3; плюс — вверх, минус — вниз"},
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_mode",
            "description": (
                "Переключить режим работы агента. Режимы: user (ручной — спрашивать "
                "подтверждение перед действиями), auto (автономный — ИИ делает сам "
                "и сам исправляет ошибки), game (игровой — как auto, плюс ИИ сам "
                "открывает игру и играет, пока пользователь не остановит). "
                "Вызывай, когда пользователь просит переключить режим словами: "
                "«перейди в автономный», «включи авто», «поиграй», «спрашивай разрешение». "
                "Не переключай режим без явной просьбы пользователя."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "mode": {
                        "type": "string",
                        "enum": ["user", "auto", "game"],
                        "description": "Новый режим: user, auto или game.",
                    },
                },
                "required": ["mode"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "keyboard",
            "description": (
                "Управление клавиатурой в графическом сеансе. action: type (напечатать текст, параметр text), "
                "key (нажать клавишу или комбинацию, параметр keys, например: enter, ctrl+c, alt+tab, ctrl+shift+t)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["type", "key"]},
                    "text": {"type": "string", "description": "Текст для action=type"},
                    "keys": {"type": "string", "description": "Клавиша или комбинация для action=key, например ctrl+c"},
                },
                "required": ["action"],
            },
        },
    },
]


class ToolError(Exception):
    pass


def _rel(agent, path):
    try:
        return str(path.relative_to(agent.root))
    except ValueError:
        return str(path)


def _resolve(agent, path_str):
    if not isinstance(path_str, str) or not path_str.strip():
        raise ToolError("путь не указан")
    path = Path(os.path.expanduser(path_str))
    if not path.is_absolute():
        path = agent.root / path
    path = path.resolve()
    root = agent.root.resolve()
    if path != root and root not in path.parents:
        raise ToolError(f"путь вне рабочей папки {root}: {path}")
    return path


def _show(name, text):
    lines = (text or "").splitlines() or [""]
    extra = list(lines[1:30])
    if len(lines) > 30:
        extra.append("…")
    ui.tool_head(name, lines[0], extra)


def _truncate(text, limit=MAX_OUTPUT):
    if len(text) <= limit:
        return text
    head = limit * 3 // 4
    tail = limit - head
    skipped = len(text) - head - tail
    return text[:head] + f"\n… пропущено {skipped} символов …\n" + text[-tail:]


def is_read_only(command):
    """Консервативная проверка: команда только читает и не использует shell-операторы."""
    if "\n" in command or not command.strip():
        return False
    for ch in (";", "|", "&", ">", "<", "`", "$", "(", ")"):
        if ch in command:
            return False
    try:
        parts = shlex.split(command)
    except ValueError:
        return False
    if not parts:
        return False

    prog = os.path.basename(parts[0])
    args = parts[1:]

    simple = {
        "ls", "pwd", "cat", "head", "tail", "wc", "grep", "rg", "file", "stat",
        "uname", "whoami", "id", "df", "free", "uptime", "which", "tree", "lscpu",
        "lsblk", "ps", "printenv", "diff", "cut", "tr",
        "echo", "printf", "sha256sum", "md5sum", "realpath", "readlink",
        "dirname", "basename", "nproc", "arch",
    }
    if prog in simple:
        return True

    if prog == "find":
        bad = {
            "-delete", "-exec", "-execdir", "-ok", "-okdir",
            "-fprint", "-fprint0", "-fprintf", "-fls",
        }
        return not any(arg in bad for arg in args)

    if prog == "date":
        return not any(
            arg in ("-s", "--set") or arg.startswith("--set=") for arg in args
        )

    if prog == "sort":
        for arg in args:
            if arg == "-o" or arg.startswith("--output"):
                return False
            if arg.startswith("-") and not arg.startswith("--") and "o" in arg[1:]:
                return False
        return True

    if prog == "git":
        sub = next((a for a in args if not a.startswith("-")), None)
        return sub in {
            "status", "diff", "log", "show", "rev-parse", "ls-files",
            "blame", "describe", "shortlog",
        }

    if prog == "pacman":
        return (
            bool(args)
            and args[0].startswith("-Q")
            and not any(a in ("-S", "-R", "-U") for a in args)
        )

    if prog == "systemctl":
        return bool(args) and args[0] in {
            "status", "is-active", "is-enabled", "is-failed",
            "list-units", "list-unit-files", "show", "cat",
        }

    return False


def _format_cmd_output(stdout, stderr, code, timeout=None):
    parts = []
    if stdout.strip():
        parts.append(stdout.rstrip())
    if stderr.strip():
        parts.append("[stderr]\n" + stderr.rstrip())
    if not parts:
        parts.append("(нет вывода)")
    if timeout is not None:
        parts.append(f"[таймаут {timeout} с: процесс остановлен]")
    parts.append(f"[код выхода: {code}]")
    return "\n".join(parts)


def _sudo_setup(cfg, env):
    """Создать временную обёртку sudo, которая сама подаёт сохранённый пароль."""
    password = cfg.get("sudo_password") or ""
    if not password:
        return None
    real_sudo = shutil.which("sudo")
    if not real_sudo:
        return None
    tmpdir = tempfile.mkdtemp(prefix="cachy-agent-sudo-")
    passfile = Path(tmpdir) / "pass"
    fd = os.open(str(passfile), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(password + "\n")
    wrapper = Path(tmpdir) / "sudo"
    wrapper.write_text(
        "#!/bin/sh\n"
        f'exec "{real_sudo}" -S -p "" "$@" < "{passfile}"\n',
        encoding="utf-8",
    )
    os.chmod(wrapper, 0o700)
    env["PATH"] = tmpdir + os.pathsep + env.get("PATH", "")
    return tmpdir


def run_command(agent, args):
    cmd = args.get("command")
    if not isinstance(cmd, str) or not cmd.strip():
        raise ToolError("пустая команда")
    cmd = cmd.strip()

    timeout = args.get("timeout", 120)
    try:
        timeout = max(1, min(600, int(timeout)))
    except (TypeError, ValueError):
        timeout = 120

    _show("run_command", cmd)
    read_only = is_read_only(cmd)
    if not read_only:
        approved = agent.approve(
            f"Выполнить команду в {agent.root}:\n$ {cmd}"
        )
        if not approved:
            return "Отменено пользователем: команда не выполнена."

    env = os.environ.copy()
    env.update(
        {
            "PAGER": "cat",
            "GIT_PAGER": "cat",
            "SYSTEMD_PAGER": "cat",
            "MANPAGER": "cat",
        }
    )
    shell = "/bin/bash" if os.path.exists("/bin/bash") else "/bin/sh"
    sudo_dir = _sudo_setup(agent.cfg, env)
    try:
        proc = subprocess.Popen(
            [shell, "-c", cmd],
            cwd=str(agent.root),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            errors="replace",
            start_new_session=True,
            env=env,
        )
        if not read_only and agent.is_game():
            # Запомнить, чтобы остановить игру по Ctrl+C.
            agent._game_pids.append(proc.pid)
        try:
            stdout, stderr = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except OSError:
                proc.kill()
            stdout, stderr = proc.communicate()
            out = _format_cmd_output(stdout, stderr, proc.returncode, timeout=timeout)
            return _truncate(out)
    finally:
        if sudo_dir:
            shutil.rmtree(sudo_dir, ignore_errors=True)
    return _truncate(_format_cmd_output(stdout, stderr, proc.returncode))


def read_file(agent, args):
    path = _resolve(agent, args.get("path"))
    _show("read_file", _rel(agent, path))
    if not path.exists():
        raise ToolError(f"файл не найден: {path}")
    if path.is_dir():
        raise ToolError(f"это папка, а не файл: {path}")

    data = path.read_bytes()
    if b"\x00" in data[:4096]:
        raise ToolError("похоже, это бинарный файл")
    text = data.decode("utf-8", "replace")
    lines = text.splitlines()
    total = len(lines)
    if total == 0:
        return "(файл пустой)"

    try:
        start = max(1, int(args.get("start_line", 1)))
    except (TypeError, ValueError):
        start = 1
    if start > total:
        raise ToolError(f"start_line={start} больше числа строк в файле ({total})")

    default_end = start + MAX_READ_LINES - 1
    try:
        raw_end = args.get("end_line")
        end = int(raw_end) if raw_end is not None else default_end
    except (TypeError, ValueError):
        end = default_end
    end = max(start, end)
    end = min(end, total, start + MAX_READ_LINES - 1)

    out = []
    for lineno in range(start, end + 1):
        line = lines[lineno - 1]
        if len(line) > 2000:
            line = line[:2000] + " …"
        out.append(f"{lineno}: {line}")
    result = "\n".join(out)
    if end < total:
        result += f"\n… показаны строки {start}–{end} из {total}"
    return result


def write_file(agent, args):
    path = _resolve(agent, args.get("path"))
    content = args.get("content")
    if not isinstance(content, str):
        raise ToolError("нужен параметр content (строка)")
    if path.is_dir():
        raise ToolError("это папка, нельзя записать в неё файл")

    rel = _rel(agent, path)
    size = len(content.encode("utf-8"))
    content_lines = content.splitlines()
    _show("write_file", f"{rel} ({len(content_lines)} строк, {size} байт)")

    exists = path.exists()
    preview_lines = content_lines[:15]
    preview = "\n".join(content_lines[:15])
    if len(content_lines) > 15:
        preview += "\n…"
    action = "Перезаписать" if exists else "Создать"
    description = (
        f"{action} файл {rel} ({len(content_lines)} строк, {size} байт).\n"
        "--- начало содержимого ---\n"
        f"{preview}\n"
        "---"
    )
    if not agent.approve(description):
        return "Отменено пользователем: файл не записан."

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return f"Файл записан: {rel} ({size} байт)"


def _walk_files(agent, base, pattern="*", include=None):
    """Генератор (Path, rel_str) по файлам. base — файл или папка."""
    if base.is_file():
        rel = _rel(agent, base)
        if pattern == "*" or fnmatch.fnmatch(base.name, pattern):
            yield base, rel
        return

    for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
        dirnames[:] = sorted(
            d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")
        )
        for name in sorted(filenames):
            if pattern != "*" and not fnmatch.fnmatch(name, pattern):
                continue
            if include and not fnmatch.fnmatch(name, include):
                continue
            path = Path(dirpath) / name
            if not path.is_file():
                continue
            yield path, _rel(agent, path)


def list_files(agent, args):
    base = _resolve(agent, args.get("path") or ".")
    pattern = args.get("pattern") or "*"
    if not isinstance(pattern, str):
        pattern = "*"
    _show(
        "list_files",
        _rel(agent, base) + ("" if pattern == "*" else f" (шаблон: {pattern})"),
    )
    if not base.exists():
        raise ToolError(f"путь не найден: {base}")
    if not base.is_dir():
        raise ToolError("это файл, а не папка; используй read_file")

    entries = []
    truncated = False
    for path, rel in _walk_files(agent, base, pattern=pattern):
        if pattern != "*" and not (
            fnmatch.fnmatch(path.name, pattern) or fnmatch.fnmatch(rel, pattern)
        ):
            continue
        try:
            size = path.stat().st_size
        except OSError:
            size = 0
        entries.append(f"{rel} ({size} байт)")
        if len(entries) >= MAX_LIST_ENTRIES:
            truncated = True
            break

    if not entries:
        return "(ничего не найдено)"
    if truncated:
        entries.append(f"… показаны первые {MAX_LIST_ENTRIES} файлов")
    return "\n".join(entries)


def search_files(agent, args):
    pattern = args.get("pattern")
    if not isinstance(pattern, str) or not pattern:
        raise ToolError("нужен параметр pattern")
    base = _resolve(agent, args.get("path") or ".")
    include = args.get("include")
    if include is not None and not isinstance(include, str):
        include = None

    _show(
        "search_files",
        f"{pattern!r} в {_rel(agent, base)}" + (f" ({include})" if include else ""),
    )
    if not base.exists():
        raise ToolError(f"путь не найден: {base}")
    try:
        regex = re.compile(pattern)
    except re.error as exc:
        raise ToolError(f"некорректное регулярное выражение: {exc}")

    results = []
    truncated = False
    for path, rel in _walk_files(agent, base, include=include):
        try:
            if path.stat().st_size > 2_000_000:
                continue
            data = path.read_bytes()
        except OSError:
            continue
        if b"\x00" in data[:4096]:
            continue
        text = data.decode("utf-8", "replace")
        for lineno, line in enumerate(text.splitlines(), 1):
            if regex.search(line):
                shown = line.strip()
                if len(shown) > 300:
                    shown = shown[:300] + " …"
                results.append(f"{rel}:{lineno}: {shown}")
                if len(results) >= MAX_SEARCH_RESULTS:
                    truncated = True
                    break
        if truncated:
            break

    if not results:
        return "(совпадений нет)"
    if truncated:
        results.append(f"… показаны первые {MAX_SEARCH_RESULTS} совпадений")
    return "\n".join(results)


def _run_proc(argv, timeout=25):
    proc = subprocess.run(
        argv,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        errors="replace",
        timeout=timeout,
    )
    return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()


def _no_ui_hint():
    return (
        "не найдены инструменты управления графикой. Установи xdotool, wtype и ydotool "
        "(sudo pacman -S --needed --noconfirm xdotool wtype ydotool) и запусти демон: "
        "sudo ydotoold --socket-path $XDG_RUNTIME_DIR/.ydotool_socket --socket-perm 0666 &"
    )


_SUDO_FAILED = set()


def _sudo_password(agent):
    return (agent.cfg.get("sudo_password") or "").strip()


def _sudo_run(agent, argv, timeout=300):
    """Выполнить команду через sudo с сохранённым паролем."""
    real_sudo = shutil.which("sudo")
    if not real_sudo:
        return 1, "", "sudo не найден"
    try:
        proc = subprocess.run(
            [real_sudo, "-S", "-p", ""] + list(argv),
            input=_sudo_password(agent) + "\n",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return 1, "", "таймаут"
    except OSError as exc:
        return 1, "", str(exc)
    return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()


def _ensure_program(agent, name):
    """Поставить программу через pacman в авто/игровом режиме, если её нет."""
    if shutil.which(name):
        return True
    if name in _SUDO_FAILED:
        return False
    if not (agent.is_auto() and _sudo_password(agent) and shutil.which("pacman")):
        return False
    print("  " + ui.dim(f"Ставлю {name} (pacman)…"))
    code, out, err = _sudo_run(agent, ["pacman", "-S", "--needed", "--noconfirm", name])
    if shutil.which(name):
        return True
    _SUDO_FAILED.add(name)
    msg = (err or out).splitlines()
    print("  " + ui.red(f"↳ Не удалось поставить {name}: {msg[-1] if msg else code}"))
    return False


def _ensure_input_tools(agent):
    """Поставить недостающие xdotool, wtype, ydotool."""
    for name in ("xdotool", "wtype", "ydotool"):
        _ensure_program(agent, name)


def _ydotool_socket_path():
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    return Path(runtime) / ".ydotool_socket"


def _ensure_ydotoold(agent):
    """Запустить демон ydotoold, если его сокет не найден."""
    sock = _ydotool_socket_path()
    if sock.exists():
        return True
    real_sudo = shutil.which("sudo")
    if not real_sudo or not shutil.which("ydotoold"):
        return False
    if not (agent.is_auto() and _sudo_password(agent)):
        return False
    print("  " + ui.dim("Запускаю ydotoold…"))
    try:
        proc = subprocess.Popen(
            [
                real_sudo, "-S", "-p", "", "ydotoold",
                "--socket-path", str(sock), "--socket-perm", "0666",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            text=True,
            start_new_session=True,
        )
    except OSError:
        return False
    try:
        proc.stdin.write(_sudo_password(agent) + "\n")
        proc.stdin.close()
    except OSError:
        pass
    for _ in range(30):
        if sock.exists():
            return True
        time.sleep(0.1)
    return sock.exists()


GAME_WINDOW_PATTERNS = (
    "Undertale", "UNDERTALE", "DELTARUNE", "Deltarune", "Steam", "steam",
    "Proton", "wine", "Wine",
)


def _focus_game_window():
    """Переключить окно игры на передний план (xdotool или kdotool)."""
    xdo = os.environ.get("DISPLAY") and shutil.which("xdotool")
    kdotool = shutil.which("kdotool")
    if not xdo and not kdotool:
        return False
    for pattern in GAME_WINDOW_PATTERNS:
        if xdo:
            code, out, _ = _run_proc(
                ["xdotool", "search", "--onlyvisible", "--name", pattern]
            )
            if code != 0 or not out:
                continue
            wid = out.splitlines()[0].strip()
            code, _, _ = _run_proc(
                ["xdotool", "windowactivate", "--sync", wid], timeout=5
            )
            if code == 0:
                _run_proc(["xdotool", "windowfocus", wid], timeout=5)
                time.sleep(0.15)
                return True
        if kdotool:
            code, out, _ = _run_proc(["kdotool", "search", "--name", pattern])
            if code != 0 or not out:
                continue
            wid = out.splitlines()[0].strip()
            code, _, _ = _run_proc(["kdotool", "windowactivate", wid], timeout=5)
            if code == 0:
                time.sleep(0.15)
                return True
    return False


MOUSE_BUTTONS_XDO = {"left": "1", "middle": "2", "right": "3"}
MOUSE_BUTTONS_YDO = {"left": "0xC0", "right": "0xC1", "middle": "0xC2"}
YDOTOOL_MODS = {"ctrl": "29", "shift": "42", "alt": "56", "logo": "125"}
YDOTOOL_KEYS = {
    "Return": "28", "Escape": "1", "Tab": "15", "space": "57", "BackSpace": "14",
    "Delete": "111", "Up": "103", "Down": "108", "Left": "105", "Right": "106",
    "Home": "102", "End": "107", "Prior": "104", "Next": "109", "Insert": "110",
    "f1": "59", "f2": "60", "f3": "61", "f4": "62", "f5": "63", "f6": "64",
    "f7": "65", "f8": "66", "f9": "67", "f10": "68", "f11": "87", "f12": "88",
    "a": "30", "b": "48", "c": "46", "d": "32", "e": "18", "f": "33",
    "g": "34", "h": "35", "i": "23", "j": "36", "k": "37", "l": "38",
    "m": "50", "n": "49", "o": "24", "p": "25", "q": "16", "r": "19",
    "s": "31", "t": "20", "u": "22", "v": "47", "w": "17", "x": "45",
    "y": "21", "z": "44",
    "1": "2", "2": "3", "3": "4", "4": "5", "5": "6", "6": "7",
    "7": "8", "8": "9", "9": "10", "0": "11",
}

WTYPE_MODS = {
    "ctrl": "ctrl", "control": "ctrl", "shift": "shift", "alt": "alt",
    "super": "logo", "win": "logo", "meta": "logo", "logo": "logo",
}
WTYPE_KEYS = {
    "enter": "Return", "return": "Return", "esc": "Escape", "escape": "Escape",
    "tab": "Tab", "space": "space", "backspace": "BackSpace", "delete": "Delete",
    "del": "Delete", "up": "Up", "down": "Down", "left": "Left", "right": "Right",
    "home": "Home", "end": "End", "pageup": "Prior", "pagedown": "Next", "insert": "Insert",
}


def mouse(agent, args):
    action = str(args.get("action") or "").strip().lower()
    button = str(args.get("button") or "left").strip().lower()
    try:
        amount = int(args.get("amount", 3))
    except (TypeError, ValueError):
        amount = 3
    if not (
        shutil.which("xdotool") and shutil.which("wtype") and shutil.which("ydotool")
    ):
        _ensure_input_tools(agent)
    use_xdo = bool(os.environ.get("DISPLAY")) and shutil.which("xdotool") is not None
    ydo = shutil.which("ydotool") is not None
    if not use_xdo and ydo:
        ydo = _ensure_ydotoold(agent)

    if action == "move":
        try:
            x, y = int(args.get("x")), int(args.get("y"))
        except (TypeError, ValueError):
            raise ToolError("для move нужны целые x и y")
        if use_xdo:
            argv, desc = ["xdotool", "mousemove", str(x), str(y)], f"мышь: переместить в ({x}, {y})"
        elif ydo:
            argv, desc = ["ydotool", "mousemove", "-a", str(x), str(y)], f"мышь: переместить в ({x}, {y})"
        else:
            raise ToolError(_no_ui_hint())
    elif action == "click":
        if button not in MOUSE_BUTTONS_XDO:
            raise ToolError("button должен быть left, middle или right")
        if use_xdo:
            argv, desc = ["xdotool", "click", MOUSE_BUTTONS_XDO[button]], f"мышь: клик {button}"
        elif ydo:
            argv, desc = ["ydotool", "click", MOUSE_BUTTONS_YDO[button]], f"мышь: клик {button}"
        else:
            raise ToolError(_no_ui_hint())
    elif action == "scroll":
        if amount == 0:
            raise ToolError("amount не может быть 0")
        count = abs(amount)
        direction = "вверх" if amount > 0 else "вниз"
        desc = f"мышь: прокрутка {direction} на {count}"
        if use_xdo:
            argv = ["xdotool", "click", "--repeat", str(count), "4" if amount > 0 else "5"]
        elif ydo:
            argv = ["ydotool", "mousemove", "-w", "0", str(-amount * 120)]
        else:
            raise ToolError(_no_ui_hint())
    elif action == "position":
        if not use_xdo:
            raise ToolError("позиция курсора доступна только в X11 (нужен xdotool и DISPLAY).")
        _show("mouse", "позиция курсора")
        code, out, err = _run_proc(["xdotool", "getmouselocation"])
        if code != 0:
            raise ToolError(err or "не удалось получить позицию курсора")
        return out
    else:
        raise ToolError("action должен быть move, click, scroll или position")

    _show("mouse", desc)
    if not agent.approve(desc + "?"):
        return "Отменено пользователем: действие с мышью не выполнено."
    if agent.is_game():
        _focus_game_window()
    code, out, err = _run_proc(argv)
    if code != 0:
        raise ToolError(err or out or "команда управления мышью не сработала")
    return f"Готово: {desc}."


def keyboard(agent, args):
    action = str(args.get("action") or "").strip().lower()
    if not (
        shutil.which("xdotool") and shutil.which("wtype") and shutil.which("ydotool")
    ):
        _ensure_input_tools(agent)
    use_xdo = bool(os.environ.get("DISPLAY")) and shutil.which("xdotool") is not None
    wtype_ok = shutil.which("wtype") is not None
    ydo = shutil.which("ydotool") is not None

    if action == "type":
        text = args.get("text")
        if not isinstance(text, str) or not text:
            raise ToolError("для type нужен параметр text")
        if use_xdo:
            argv = ["xdotool", "type", "--delay", "20", "--", text]
        elif wtype_ok:
            argv = ["wtype", "--", text]
        elif ydo:
            argv = ["ydotool", "type", text]
        else:
            raise ToolError(_no_ui_hint())
        desc = f"клавиатура: напечатать {len(text)} символов"
    elif action == "key":
        keys = args.get("keys") or args.get("key")
        if not isinstance(keys, str) or not keys.strip():
            raise ToolError("для key нужен параметр keys, например ctrl+c или enter")
        parts = [p.strip().lower() for p in keys.split("+") if p.strip()]
        if not parts:
            raise ToolError("пустая комбинация клавиш")
        key = WTYPE_KEYS.get(parts[-1], parts[-1])
        mods = []
        for part in parts[:-1]:
            if part not in WTYPE_MODS:
                raise ToolError(f"неизвестный модификатор: {part} (ctrl, shift, alt, super)")
            mods.append(WTYPE_MODS[part])
        if use_xdo:
            argv = ["xdotool", "key", "+".join(mods + [key])]
        elif wtype_ok:
            argv = ["wtype"]
            for m in mods:
                argv += ["-M", m]
            argv += ["-k", key]
            for m in mods:
                argv += ["-m", m]
        elif ydo and YDOTOOL_KEYS.get(key) and _ensure_ydotoold(agent):
            seq = []
            for m in mods:
                code = YDOTOOL_MODS.get(m)
                if not code:
                    raise ToolError(
                        f"модификатор {m} не поддерживается; поставь wtype: "
                        "sudo pacman -S --needed --noconfirm wtype"
                    )
                seq.append(f"{code}:1")
            seq.append(f"{YDOTOOL_KEYS[key]}:1")
            seq.append(f"{YDOTOOL_KEYS[key]}:0")
            for m in reversed(mods):
                seq.append(f"{YDOTOOL_MODS[m]}:0")
            argv = ["ydotool", "key"] + seq
        else:
            raise ToolError(_no_ui_hint())
        desc = f"клавиатура: нажать {keys.strip()}"
    else:
        raise ToolError("action должен быть type или key")

    _show("keyboard", desc)
    if not agent.approve(desc + "?"):
        return "Отменено пользователем: ввод с клавиатуры не выполнен."
    if agent.is_game():
        _focus_game_window()
    code, out, err = _run_proc(argv)
    if code != 0:
        raise ToolError(err or out or "команда ввода с клавиатуры не сработала")
    return f"Готово: {desc}."


def web_search(agent, args):
    query = args.get("query")
    if not isinstance(query, str) or not query.strip():
        raise ToolError("нужен параметр query")
    _show("web_search", query.strip())
    try:
        return web.web_search(query, args.get("max_results", 5))
    except web.WebError as exc:
        raise ToolError(str(exc))


def fetch_url(agent, args):
    url = args.get("url")
    if not isinstance(url, str) or not url.strip():
        raise ToolError("нужен параметр url")
    _show("fetch_url", url.strip())
    try:
        return web.fetch_url(url, args.get("max_chars", 8000))
    except web.WebError as exc:
        raise ToolError(str(exc))


def set_mode(agent, args):
    raw = args.get("mode") or args.get("value") or ""
    mode = str(raw).strip().lower()
    aliases = {
        "user": "user", "ручной": "user", "ручном": "user",
        "пользователь": "user", "пользовательский": "user",
        "manual": "user", "1": "user",
        "auto": "auto", "авто": "auto", "автономный": "auto",
        "автономном": "auto", "сам": "auto", "2": "auto",
        "game": "game", "игра": "game", "игровой": "game",
        "игру": "game", "играть": "game", "3": "game",
    }
    mode = aliases.get(mode, mode)
    if mode not in ("user", "auto", "game"):
        raise ToolError("mode должен быть user, auto или game")
    agent.cfg["mode"] = mode
    agent.auto_approve = mode in ("auto", "game")
    agent.refresh_mode()
    labels = {"user": "ручной", "auto": "автономный", "game": "игровой"}
    print("  " + ui.success("✓") + " Режим переключён: " + ui.accent(labels[mode]))
    if mode == "game":
        print("  " + ui.dim("Остановить игру: Ctrl+C в терминале."))
    elif mode == "auto":
        print("  " + ui.dim("ИИ сам разрешает действия. Осторожно!"))
    return f"Режим переключён на: {labels[mode]} ({mode})."


HANDLERS = {
    "run_command": run_command,
    "read_file": read_file,
    "write_file": write_file,
    "list_files": list_files,
    "search_files": search_files,
    "web_search": web_search,
    "fetch_url": fetch_url,
    "mouse": mouse,
    "keyboard": keyboard,
    "set_mode": set_mode,
}


def execute_tool(agent, name, raw_args):
    try:
        try:
            if isinstance(raw_args, str):
                args = json.loads(raw_args) if raw_args.strip() else {}
            else:
                args = raw_args or {}
        except ValueError as exc:
            return f"Ошибка: не удалось разобрать аргументы инструмента {name}: {exc}"
        if not isinstance(args, dict):
            return "Ошибка: аргументы инструмента должны быть объектом JSON."
        handler = HANDLERS.get(name)
        if handler is None:
            return f"Ошибка: неизвестный инструмент {name}."
        return handler(agent, args)
    except ToolError as exc:
        return "Ошибка: " + str(exc)
    except Exception as exc:  # noqa: BLE001
        return f"Ошибка выполнения {name}: {type(exc).__name__}: {exc}"
