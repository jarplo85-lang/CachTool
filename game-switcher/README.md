# Game Switcher

Переключение окон и отправка клавиш в игру.

## Запуск

```bash
python3 switcher.py "Undertale" Return
```

## Что делает

- Находит окно по имени
- Переключается на него
- Отправляет клавишу

## Зависимости

- wmctrl (sudo pacman -S wmctrl)
- xdotool (sudo pacman -S xdotool)
