#!/usr/bin/env python3
"""Запись и воспроизведение паттернов действий в играх."""

import json
import time
import sys
import os


PATTERNS_FILE = "patterns.json"


def load_patterns():
    if os.path.exists(PATTERNS_FILE):
        with open(PATTERNS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_patterns(patterns):
    with open(PATTERNS_FILE, "w", encoding="utf-8") as f:
        json.dump(patterns, f, ensure_ascii=False, indent=2)


def record_pattern(name):
    """Записать паттерн: вводи клавиши, Enter — конец."""
    print(f"Запись паттерна '{name}'. Вводи клавиши (по одной на строку). Пустая строка — конец.")
    keys = []
    while True:
        k = input("> ").strip()
        if not k:
            break
        keys.append(k)
    patterns = load_patterns()
    patterns[name] = keys
    save_patterns(patterns)
    print(f"Паттерн '{name}' записан: {keys}")


def play_pattern(name, delay=0.5):
    """Воспроизвести паттерн."""
    patterns = load_patterns()
    if name not in patterns:
        print(f"Паттерн '{name}' не найден.")
        return
    keys = patterns[name]
    print(f"Воспроизведение '{name}': {keys}")
    for k in keys:
        print(f"  -> {k}")
        time.sleep(delay)
    print("Готово.")


def list_patterns():
    patterns = load_patterns()
    if not patterns:
        print("Нет сохранённых паттернов.")
        return
    for name, keys in patterns.items():
        print(f"  {name}: {keys}")


def main():
    if len(sys.argv) < 2:
        print("Использование:")
        print("  python3 learner.py record <имя>   — записать паттерн")
        print("  python3 learner.py play <имя>     — воспроизвести")
        print("  python3 learner.py list           — список паттернов")
        return

    cmd = sys.argv[1]
    if cmd == "record":
        if len(sys.argv) < 3:
            print("Укажи имя паттерна.")
            return
        record_pattern(sys.argv[2])
    elif cmd == "play":
        if len(sys.argv) < 3:
            print("Укажи имя паттерна.")
            return
        delay = float(sys.argv[3]) if len(sys.argv) >= 4 else 0.5
        play_pattern(sys.argv[2], delay)
    elif cmd == "list":
        list_patterns()
    else:
        print("Неизвестная команда.")


if __name__ == "__main__":
    main()
