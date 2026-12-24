# Macro Recorder

Запись и воспроизведение макросов (движения мыши и клавиши).

## Запуск

```bash
python3 recorder.py record attack 10
python3 recorder.py play attack
python3 recorder.py list
```

## Что делает

- Записывает движения мыши за N секунд
- Сохраняет в macros.json
- Воспроизводит с заданной скоростью

## Зависимости

- xdotool (sudo pacman -S xdotool)
