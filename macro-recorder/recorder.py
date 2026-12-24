#!/usr/bin/env python3
"""Запись и воспроизведение макросов (движения мыши и клавиши)."""

import json
import time
import sys
import os
import subprocess


MACROS_FILE = "macros.json"


def load_macros():
    if os.path.exists(MACROS_FILE):
        with open(MACROS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_macros(macros):
    with open(MACROS_FILE, "w", encoding="utf-8") as f:
        json.dump(macros, f, ensure_ascii=False, indent=2)


def record_macro(name, duration=10):
    """Записать макрос за N секунд."""
    print(f"Запись макроса '{name}' за {duration} сек. Двигай мышью и жми клавиши...")
    events = []
    start = time.time()
    last_pos = None
    while time.time() - start < duration:
        # Get mouse position
        try:
            out = subprocess.check_output(["xdotool", "getmouselocation"], text=True)
            parts = out.split()
            x = int(parts[0].split(":")[1])
            y = int(parts[1].split(":")[1])
            if (x, y) != last_pos:
                events.append({"type": "move", "x": x, "y": y, "t": time.time() - start})
                last_pos = (x, y)
        except Exception:
            pass
        time.sleep(0.05)
    macros = load_macros()
    macros[name] = events
    save_macros(macros)
    print(f"Макрос '{name}' записан: {len(events)} событий.")


def play_macro(name, speed=1.0):
    """Воспроизвести макрос."""
    macros = load_macros()
    if name not in macros:
        print(f"Макрос '{name}' не найден.")
        return
    events = macros[name]
    print(f"Воспроизведение '{name}' ({len(events)} событий)...")
    start = time.time()
    for ev in events:
        target = start + ev["t"] / speed
        while time.time() < target:
            time.sleep(0.01)
        if ev["type"] == "move":
            subprocess.run(["xdotool", "mousemove", str(ev["x"]), str(ev["y"])], check=False)
    print("Готово.")


def list_macros():
    macros = load_macros()
    if not macros:
        print("Нет макросов.")
        return
    for name, events in macros.items():
        print(f"  {name}: {len(events)} событий")


def main():
    if len(sys.argv) < 2:
        print("Использование:")
        print("  python3 recorder.py record <имя> [сек]")
        print("  python3 recorder.py play <имя> [скорость]")
        print("  python3 recorder.py list")
        return

    cmd = sys.argv[1]
    if cmd == "record":
        if len(sys.argv) < 3:
            print("Укажи имя макроса.")
            return
        dur = int(sys.argv[3]) if len(sys.argv) >= 4 else 10
        record_macro(sys.argv[2], dur)
    elif cmd == "play":
        if len(sys.argv) < 3:
            print("Укажи имя макроса.")
            return
        speed = float(sys.argv[3]) if len(sys.argv) >= 4 else 1.0
        play_macro(sys.argv[2], speed)
    elif cmd == "list":
        list_macros()
    else:
        print("Неизвестная команда.")


if __name__ == "__main__":
    main()
