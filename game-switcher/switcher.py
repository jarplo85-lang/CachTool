#!/usr/bin/env python3
"""Переключение окон и отправка клавиш в игру."""

import subprocess
import time
import sys


def list_windows():
    """Список окон."""
    try:
        out = subprocess.check_output(["wmctrl", "-l"], text=True)
        return out.strip().splitlines()
    except FileNotFoundError:
        print("Установи wmctrl: sudo pacman -S wmctrl")
        return []


def find_window(name):
    """Найти окно по имени."""
    for line in list_windows():
        if name.lower() in line.lower():
            return line.split()[0]
    return None


def focus_window(wid):
    """Переключиться на окно."""
    subprocess.run(["wmctrl", "-i", "-a", wid], check=False)
    time.sleep(0.3)


def send_key(wid, key):
    """Отправить клавишу в окно."""
    subprocess.run(["xdotool", "key", "--window", wid, key], check=False)


def main():
    if len(sys.argv) < 2:
        print("Использование: python3 switcher.py <имя окна> [клавиша]")
        print("Пример: python3 switcher.py \"Undertale\" Return")
        print("\nОкна:")
        for w in list_windows():
            print("  " + w)
        return

    name = sys.argv[1]
    wid = find_window(name)
    if not wid:
        print(f"Окно '{name}' не найдено.")
        return

    print(f"Найдено окно: {wid}")
    focus_window(wid)

    if len(sys.argv) >= 3:
        key = sys.argv[2]
        send_key(wid, key)
        print(f"Отправлена клавиша: {key}")
    else:
        print("Окно активировано. Отправь клавишу: python3 switcher.py <имя> <клавиша>")


if __name__ == "__main__":
    main()
