#!/usr/bin/env python3
"""Текстовая RPG в терминале: ходи, бери, говори, сражайся."""

import random
import sys

ROOMS = {
    "start": {
        "desc": "Ты в тёмной комнате. На стене надпись: «Добро пожаловать». Дверь на север.",
        "exits": {"north": "hall"},
        "items": ["ключ"],
        "npc": None,
    },
    "hall": {
        "desc": "Большой зал с колоннами. На полу лежит меч. Двери: юг, восток, запад.",
        "exits": {"south": "start", "east": "armory", "west": "garden"},
        "items": ["меч"],
        "npc": "страж",
    },
    "armory": {
        "desc": "Оружейная. На стене висит щит. Дверь на запад.",
        "exits": {"west": "hall"},
        "items": ["щит"],
        "npc": None,
    },
    "garden": {
        "desc": "Сад с цветами. В углу сидит кот. Дверь на восток.",
        "exits": {"east": "hall"},
        "items": ["зелье"],
        "npc": "кот",
    },
}

NPC_DIALOG = {
    "страж": "Страж: «Приветствую, путник. Иди на восток за щитом, на запад за зельем.»",
    "кот": "Кот: «Мяу. Хочешь зелье? Бери, мне не нужно.»",
}

ENEMIES = {
    "гоблин": {"hp": 10, "atk": 3},
    "скелет": {"hp": 15, "atk": 4},
}


def fight(enemy_name):
    enemy = ENEMIES[enemy_name].copy()
    player_hp = 20
    player_atk = 5
    print(f"\nБой с {enemy_name}!")
    while player_hp > 0 and enemy["hp"] > 0:
        print(f"Твоё HP: {player_hp}  {enemy_name} HP: {enemy['hp']}")
        cmd = input("Действие (attack/defend/run): ").strip().lower()
        if cmd == "attack":
            dmg = random.randint(1, player_atk)
            enemy["hp"] -= dmg
            print(f"Ты нанёс {dmg} урона.")
        elif cmd == "defend":
            print("Ты защищаешься. Урон снижен.")
            dmg = max(0, enemy["atk"] - 2)
            player_hp -= dmg
            print(f"{enemy_name} нанёс {dmg} урона.")
            continue
        elif cmd == "run":
            if random.random() < 0.5:
                print("Ты сбежал!")
                return True
            print("Не удалось сбежать!")
        else:
            print("Неизвестная команда.")
            continue
        if enemy["hp"] > 0:
            dmg = random.randint(1, enemy["atk"])
            player_hp -= dmg
            print(f"{enemy_name} нанёс {dmg} урона.")
    if player_hp <= 0:
        print("Ты погиб. Игра окончена.")
        sys.exit(0)
    print(f"Ты победил {enemy_name}!")
    return True


def main():
    current = "start"
    inventory = []
    print("Текстовая RPG. Команды: go <направление>, take <предмет>, talk, look, inventory, fight <враг>, quit")
    while True:
        room = ROOMS[current]
        print("\n" + room["desc"])
        if room["items"]:
            print("На полу: " + ", ".join(room["items"]))
        if room["npc"]:
            print(f"Здесь {room['npc']}.")
        cmd = input("> ").strip().lower()
        parts = cmd.split()
        if not parts:
            continue
        action = parts[0]
        if action == "go":
            if len(parts) < 2:
                print("Куда идти? (north/south/east/west)")
                continue
            direction = parts[1]
            if direction in room["exits"]:
                current = room["exits"][direction]
            else:
                print("Туда нельзя.")
        elif action == "take":
            if len(parts) < 2:
                print("Что взять?")
                continue
            item = parts[1]
            if item in room["items"]:
                inventory.append(item)
                room["items"].remove(item)
                print(f"Ты взял {item}.")
            else:
                print("Здесь такого нет.")
        elif action == "talk":
            if room["npc"]:
                print(NPC_DIALOG.get(room["npc"], "NPC молчит."))
            else:
                print("Здесь никого нет.")
        elif action == "look":
            print(room["desc"])
        elif action == "inventory":
            if inventory:
                print("Инвентарь: " + ", ".join(inventory))
            else:
                print("Инвентарь пуст.")
        elif action == "fight":
            if len(parts) < 2:
                print("С кем сражаться? (гоблин/скелет)")
                continue
            enemy = parts[1]
            if enemy in ENEMIES:
                fight(enemy)
            else:
                print("Такого врага нет.")
        elif action == "quit":
            print("До свидания!")
            break
        else:
            print("Неизвестная команда. Попробуй: go, take, talk, look, inventory, fight, quit")


if __name__ == "__main__":
    main()
