#!/usr/bin/env python3
"""Чтение текста с экрана и реакция на него."""

import subprocess
import time
import sys
import re


def screenshot(path="/tmp/screen.png"):
    """Сделать скриншот."""
    subprocess.run(["scrot", path], check=False)
    time.sleep(0.2)
    return path


def ocr_text(path):
    """Распознать текст."""
    try:
        out = subprocess.check_output(["tesseract", path, "stdout"], text=True, stderr=subprocess.DEVNULL)
        return out.strip()
    except FileNotFoundError:
        print("Установи tesseract: sudo pacman -S tesseract")
        return ""


def find_text(pattern, text):
    """Найти текст по шаблону."""
    return re.search(pattern, text, re.IGNORECASE) is not None


def main():
    print("Screen OCR. Ctrl+C — стоп.")
    pattern = sys.argv[1] if len(sys.argv) >= 2 else ""
    try:
        while True:
            path = screenshot()
            text = ocr_text(path)
            if pattern:
                if find_text(pattern, text):
                    print(f"Найдено: {pattern}")
                    # Здесь можно добавить действие
                else:
                    print("Не найдено.")
            else:
                print("---")
                print(text[:500])
            time.sleep(2)
    except KeyboardInterrupt:
        print("\nОстановлено.")


if __name__ == "__main__":
    main()
