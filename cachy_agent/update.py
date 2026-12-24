"""Проверка новых версий и обновление cachy-agent без git."""

import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

from . import __version__, ui

REPO = "jarplo85-lang/cachy-agent"
ARCHIVE_URL = f"https://github.com/{REPO}/archive/refs/heads/main.tar.gz"
VERSION_URL = f"https://raw.githubusercontent.com/{REPO}/main/cachy_agent/__init__.py"


def fetch_latest_version(timeout=5):
    try:
        with urllib.request.urlopen(VERSION_URL, timeout=timeout) as response:
            text = response.read().decode("utf-8", "replace")
    except Exception:
        return None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("__version__"):
            return line.split("=", 1)[1].strip().strip("\"'")
    return None


def check_update():
    latest = fetch_latest_version()
    if latest is None:
        print("  " + ui.warn("⚠ Не удалось проверить обновления (нет интернета?)."))
        return 1
    if latest == __version__:
        print("  " + ui.success("✓") + f" Установлена последняя версия: {latest}.")
        return 0
    print("  " + ui.warn("⚠") + f" Доступна новая версия: {latest} (у тебя {__version__}).")
    print("  Обновить: " + ui.accent("ca update"))
    return 0


def run_update():
    print("  Скачиваю последнюю версию…")
    tmp = Path(tempfile.mkdtemp(prefix="cachtool-update-"))
    archive = tmp / "update.tar.gz"
    try:
        urllib.request.urlretrieve(ARCHIVE_URL, archive)
    except Exception as exc:
        print("  " + ui.error("✗") + f" Не удалось скачать: {exc}")
        return 1

    extract_dir = tmp / "extracted"
    extract_dir.mkdir()
    try:
        subprocess.run(
            ["tar", "-xzf", str(archive), "-C", str(extract_dir)],
            check=True, capture_output=True,
        )
    except Exception as exc:
        print("  " + ui.error("✗") + f" Не удалось распаковать: {exc}")
        return 1

    src = None
    for path in extract_dir.iterdir():
        if path.is_dir() and (path / "cachy_agent").is_dir():
            src = path
            break
    if src is None:
        print("  " + ui.error("✗") + " В архиве нет папки cachy_agent.")
        return 1

    dest = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))) / "cachy-agent"
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / "cachy_agent"
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(src / "cachy_agent", target)

    bin_dir = Path.home() / ".local/bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    for name in ("ca", "cachy-agent"):
        wrapper = bin_dir / name
        wrapper.write_text(
            '#!/usr/bin/env bash\n'
            f'PYTHONPATH="{dest}${{PYTHONPATH:+:$PYTHONPATH}}" exec python3 -m cachy_agent "$@"\n',
            encoding="utf-8",
        )
        wrapper.chmod(0o755)

    latest = fetch_latest_version(timeout=5) or "?"
    print("  " + ui.success("✓") + f" Обновлено. Версия: {latest}.")
    print("  " + ui.dim("Если команда ca не видна, открой новый терминал."))
    return 0
