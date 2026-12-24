"""Бэкап сохранений игр: копирует папки сохранений в ~/game-backups с датой."""

import os
import shutil
from datetime import datetime
from pathlib import Path

from . import ui


def _find_save_dirs():
    """Найти папки с сохранениями игр."""
    home = Path.home()
    candidates = [
        home / ".steam" / "steam" / "userdata",
        home / ".local" / "share" / "Steam" / "userdata",
        home / ".config" / "proton",
    ]
    found = []
    for path in candidates:
        if path.exists() and path.is_dir():
            found.append(path)
    return found


def backup_games():
    """Создать бэкап сохранений игр."""
    print()
    print("  " + ui.bold(ui.accent("Бэкап сохранений игр")))
    print()

    save_dirs = _find_save_dirs()
    if not save_dirs:
        print("  " + ui.warn("⚠ Папки сохранений не найдены."))
        print("  " + ui.dim("Проверь, установлен ли Steam: ~/.steam или ~/.local/share/Steam"))
        return 1

    backup_root = Path.home() / "game-backups"
    backup_root.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = backup_root / f"backup-{timestamp}"
    dest.mkdir(parents=True, exist_ok=True)

    total_size = 0
    copied = 0
    for src in save_dirs:
        target = dest / src.name
        try:
            shutil.copytree(src, target, dirs_exist_ok=True)
            size = sum(f.stat().st_size for f in target.rglob("*") if f.is_file())
            total_size += size
            copied += 1
            print("  " + ui.success("✓") + f" {src} → {target}")
        except Exception as exc:
            print("  " + ui.error("✗") + f" {src}: {exc}")

    if copied == 0:
        print("  " + ui.warn("⚠ Ничего не скопировано."))
        return 1

    size_mb = total_size / (1024 * 1024)
    print()
    print("  " + ui.success("✓") + f" Бэкап готов: {dest}")
    print("  " + ui.dim(f"Скопировано папок: {copied}, размер: {size_mb:.1f} МБ"))
    print("  " + ui.dim("Восстановить: скопируй папки обратно в ~/.steam/steam/userdata"))
    print()
    return 0
