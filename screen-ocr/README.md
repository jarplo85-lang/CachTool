# Screen OCR

Чтение текста с экрана и реакция на него.

## Запуск

```bash
python3 ocr.py "Game Over"
```

## Что делает

- Делает скриншот
- Распознаёт текст (OCR)
- Ищет шаблон
- Печатает результат

## Зависимости

- scrot (sudo pacman -S scrot)
- tesseract (sudo pacman -S tesseract)
