#!/usr/bin/env python3
"""Автоматический кликер для простых игр."""

import time
import sys
import random


def click(x, y, button="left", delay=0.1):
    """Кликнуть в точку."""
    import subprocess
    subprocess.run(["xdotool", "mousemove", str(x), str(y)], check=False)
    time.sleep(0.05)
    subprocess.run(["xdotool", "click", "1" if button == "left" else "3"], check=False)
    time.sleep(delay)


def main():
    if len(sys.argv) < 3:
        print("Использование: python3 clicker.py <x> <y> [интервал] [количество]")
        print("Пример: python3 clicker.py 500 500 0.5 100")
        return

    x = int(sys.argv[1])
    y = int(sys.argv[2])
    interval = float(sys.argv[3]) if len(sys.argv) >= 4 else 0.5
    count = int(sys.argv[4]) if len(sys.argv) >= 5 else 0

    print(f"Кликать в ({x}, {y}) каждые {interval}с. Ctrl+C — стоп.")
    i = 0
    try:
        while count == 0 or i < count:
            click(x, y, delay=interval)
            i += 1
            if i % 10 == 0:
                print(f"Кликов: {i}")
    except KeyboardInterrupt:
        print(f"\nОстановлено. Всего кликов: {i}")


if __name__ == "__main__":
    main()
