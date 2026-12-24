#!/usr/bin/env bash
# Установка cachy-agent одной командой: файлы, короткая команда ca, Ollama и модель.
set -euo pipefail

SRC="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
DEST="${XDG_DATA_HOME:-$HOME/.local/share}/cachy-agent"
BIN_DIR="$HOME/.local/bin"
CFG_DIR="${CACHY_AGENT_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/cachy-agent}"
CFG_FILE="$CFG_DIR/config.json"

say()  { printf '%s\n' "$*"; }
ok()   { printf '  ✓ %s\n' "$*"; }
ask()  { # ask "вопрос" "по умолчанию" -> ответ в REPLY
    local prompt="$1" default="${2:-}" answer=""
    if [ -r /dev/tty ] && [ -t 0 ]; then
        if [ -n "$default" ]; then
            read -r -p "$prompt [$default]: " answer < /dev/tty || answer=""
        else
            read -r -p "$prompt: " answer < /dev/tty || answer=""
        fi
    fi
    REPLY="${answer:-$default}"
}

if ! command -v python3 >/dev/null 2>&1; then
    say "Нужен python3. Установи: sudo pacman -S --needed python" >&2
    exit 1
fi

PY_OK="$(python3 -c 'import sys; print(1 if sys.version_info >= (3, 9) else 0)')"
if [ "$PY_OK" != "1" ]; then
    say "Нужен Python 3.9 или новее. Сейчас: $(python3 --version)" >&2
    exit 1
fi

say "Ставлю cachy-agent…"
mkdir -p "$DEST" "$BIN_DIR"
rm -rf "$DEST/cachy_agent"
cp -r "$SRC/cachy_agent" "$DEST/cachy_agent"

# Длинная команда cachy-agent и короткий псевдоним ca.
cat > "$BIN_DIR/cachy-agent" <<EOF
#!/usr/bin/env bash
PYTHONPATH="$DEST\${PYTHONPATH:+:\$PYTHONPATH}" exec python3 -m cachy_agent "\$@"
EOF
chmod +x "$BIN_DIR/cachy-agent"
cat > "$BIN_DIR/ca" <<EOF
#!/usr/bin/env bash
PYTHONPATH="$DEST\${PYTHONPATH:+:\$PYTHONPATH}" exec python3 -m cachy_agent "\$@"
EOF
chmod +x "$BIN_DIR/ca"

# Добавить ~/.local/bin в PATH навсегда (fish, bash, zsh).
case ":$PATH:" in
    *":$BIN_DIR:"*) ;;
    *)
        if [ -d "$HOME/.config/fish" ] || command -v fish >/dev/null 2>&1; then
            mkdir -p "$HOME/.config/fish/conf.d"
            echo "fish_add_path -g $BIN_DIR" > "$HOME/.config/fish/conf.d/cachy-agent.fish"
            ok "Путь добавлен в fish"
        fi
        if [ -f "$HOME/.bashrc" ] && ! grep -q 'cachy-agent' "$HOME/.bashrc" 2>/dev/null; then
            printf '\n# cachy-agent\nexport PATH="%s:$PATH"\n' "$BIN_DIR" >> "$HOME/.bashrc"
            ok "Путь добавлен в bash"
        fi
        if [ -f "$HOME/.zshrc" ] && ! grep -q 'cachy-agent' "$HOME/.zshrc" 2>/dev/null; then
            printf '\n# cachy-agent\nexport PATH="%s:$PATH"\n' "$BIN_DIR" >> "$HOME/.zshrc"
            ok "Путь добавлен в zsh"
        fi
        export PATH="$BIN_DIR:$PATH"
        ;;
esac
ok "Установлено: $BIN_DIR/ca (короткая команда) и $BIN_DIR/cachy-agent"

# Настроен ли уже локальный вариант?
LOCAL_DONE=0
if [ -f "$CFG_FILE" ] && grep -qE 'localhost|127\.0\.0\.1' "$CFG_FILE" 2>/dev/null; then
    LOCAL_DONE=1
fi

if [ "$LOCAL_DONE" = "1" ]; then
    ok "Настройки Ollama уже есть — пропускаю установку модели"
elif [ ! -t 0 ] && [ ! -r /dev/tty ]; then
    say
    say "Нет терминала для вопросов. Запусти настройку вручную короткой командой:"
    say "  ca setup"
else
    say
    say "Теперь модель. Вариант «Ollama» работает на твоём компьютере:"
    say "бесплатно, без API-ключа, без регистрации."
    ask "Установить Ollama и скачать модель? (y/n)" "y"
    if [ "$REPLY" = "y" ] || [ "$REPLY" = "Y" ] || [ "$REPLY" = "yes" ] || [ "$REPLY" = "да" ]; then
        if ! command -v ollama >/dev/null 2>&1; then
            say "Ставлю Ollama (спросит пароль администратора)…"
            if ! sudo pacman -S --needed --noconfirm ollama; then
                say "Не удалось поставить Ollama. Позже это можно сделать так:"
                say "  sudo pacman -S ollama"
                say "  ca setup"
                exit 1
            fi
        fi
        ok "Ollama установлена"
        if command -v systemctl >/dev/null 2>&1; then
            sudo systemctl enable --now ollama >/dev/null 2>&1 || true
        fi

        say
        say "Какую модель скачать?"
        say "  1. qwen2.5-coder:3b  — быстрая, для слабого ПК (~2 ГБ)"
        say "  2. qwen2.5-coder:7b  — баланс, подойдёт большинству (~4.7 ГБ)"
        say "  3. qwen2.5-coder:14b — умнее, нужна хорошая видеокарта (~9 ГБ)"
        ask "Номер или своё имя модели" "2"
        case "$REPLY" in
            1) MODEL="qwen2.5-coder:3b" ;;
            2) MODEL="qwen2.5-coder:7b" ;;
            3) MODEL="qwen2.5-coder:14b" ;;
            *) MODEL="$REPLY" ;;
        esac
        say "Скачиваю модель $MODEL… (это может занять несколько минут)"
        if ! ollama pull "$MODEL"; then
            say "Не удалось скачать модель. Проверь интернет и повтори:"
            say "  ollama pull $MODEL"
            exit 1
        fi
        ok "Модель $MODEL скачана"

        say
        say "Как ИИ должен вести себя? (потом можно менять командой /u, /a или /g)"
        say "  1. Ручной — спрашивать у тебя разрешение перед каждым действием (спокойно)"
        say "  2. Авто — делать всё самому (быстро, но без спроса)"
        say "  3. Игра — открывать игру и играть за тебя, остановить можно Ctrl+C"
        ask "Выбери 1, 2 или 3" "1"
        MODE="user"
        [ "$REPLY" = "2" ] && MODE="auto"
        [ "$REPLY" = "3" ] && MODE="game"

        mkdir -p "$CFG_DIR"
        python3 - "$CFG_FILE" "$MODEL" "$MODE" <<'PY'
import json, os, sys
path, model, mode = sys.argv[1], sys.argv[2], sys.argv[3]
cfg = {}
if os.path.exists(path):
    try:
        with open(path, encoding="utf-8") as fh:
            cfg = json.load(fh)
    except Exception:
        cfg = {}
cfg.update({
    "api_key": cfg.get("api_key", ""),
    "base_url": "http://localhost:11434/v1",
    "model": model,
    "mode": mode,
    "confirm": mode == "user",
})
cfg.setdefault("max_steps", 30)
cfg.setdefault("auto_fix_rounds", 3)
cfg.setdefault("timeout", 120)
cfg.setdefault("sudo_password", "")
with open(path, "w", encoding="utf-8") as fh:
    json.dump(cfg, fh, ensure_ascii=False, indent=2)
    fh.write("\n")
os.chmod(path, 0o600)
PY
        ok "Настройки сохранены: $CFG_FILE"
        MODEL_READY=1
    fi
fi

# Голосовой ввод и озвучка.
VOICE_READY=0
if [ -t 0 ] || [ -r /dev/tty ]; then
    say
    say "Голос: можно говорить с ИИ — зажал Enter, говоришь, отпустил — отправлено."
    say "Нужны микрофон, распознавание речи (whisper.cpp) и озвучка ответов."
    ask "Поставить голосовой ввод и озвучку? (y/n)" "y"
    if [ "$REPLY" = "y" ] || [ "$REPLY" = "Y" ] || [ "$REPLY" = "yes" ] || [ "$REPLY" = "да" ]; then
        say "Ставлю запись звука и озвучку (спросит пароль администратора)…"
        if sudo pacman -S --needed --noconfirm alsa-utils espeak-ng; then
            ok "Запись звука и озвучка установлены"
        else
            say "Не удалось поставить alsa-utils и espeak-ng. Позже это можно сделать так:"
            say "  sudo pacman -S --needed alsa-utils espeak-ng"
        fi

        if ! command -v whisper-cli >/dev/null 2>&1 && ! command -v whisper-cpp >/dev/null 2>&1; then
            HELPER=""
            if command -v paru >/dev/null 2>&1; then
                HELPER="paru"
            elif command -v yay >/dev/null 2>&1; then
                HELPER="yay"
            fi
            if [ -n "$HELPER" ]; then
                say "Ставлю whisper.cpp (распознавание речи, сборка из AUR — может занять несколько минут)…"
                if "$HELPER" -S --needed --noconfirm whisper.cpp; then
                    ok "whisper.cpp установлен"
                else
                    say "Не удалось собрать whisper.cpp. Позже это можно сделать так:"
                    say "  $HELPER -S whisper.cpp"
                fi
            else
                say "Не нашёл paru или yay. Поставь распознавание речи вручную:"
                say "  paru -S whisper.cpp"
            fi
        fi

        WHISPER_DIR="$DEST/whisper"
        say
        say "Какую модель распознавания скачать?"
        say "  1. base  — быстрее, ~150 МБ"
        say "  2. small — точнее, особенно для русского, ~470 МБ"
        ask "Выбери 1 или 2" "2"
        if [ "$REPLY" = "1" ]; then
            MODEL_NAME="base"
        else
            MODEL_NAME="small"
        fi
        MODEL_PATH="$WHISPER_DIR/ggml-$MODEL_NAME.bin"
        if [ -f "$MODEL_PATH" ]; then
            ok "Модель распознавания $MODEL_NAME уже скачана"
            VOICE_READY=1
        else
            mkdir -p "$WHISPER_DIR"
            URL="https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-$MODEL_NAME.bin"
            say "Скачиваю модель распознавания $MODEL_NAME…"
            if command -v curl >/dev/null 2>&1; then
                if curl -L --fail --retry 2 -o "$MODEL_PATH.part" "$URL" && mv "$MODEL_PATH.part" "$MODEL_PATH"; then
                    VOICE_READY=1
                fi
            elif command -v wget >/dev/null 2>&1; then
                if wget -O "$MODEL_PATH.part" "$URL" && mv "$MODEL_PATH.part" "$MODEL_PATH"; then
                    VOICE_READY=1
                fi
            fi
            if [ "$VOICE_READY" = "1" ]; then
                ok "Модель распознавания скачана"
            else
                rm -f "$MODEL_PATH.part"
                say "Не удалось скачать модель. Проверь интернет и повтори вручную:"
                say "  curl -L -o $MODEL_PATH $URL"
            fi
        fi

        if [ "$VOICE_READY" = "1" ]; then
            mkdir -p "$CFG_DIR"
            python3 - "$CFG_FILE" "$MODEL_PATH" <<'PY'
import json, os, sys
path, model = sys.argv[1], sys.argv[2]
cfg = {}
if os.path.exists(path):
    try:
        with open(path, encoding="utf-8") as fh:
            cfg = json.load(fh)
    except Exception:
        cfg = {}
cfg.update({
    "voice": True,
    "tts": True,
    "voice_lang": "ru",
    "whisper_model": model,
})
os.makedirs(os.path.dirname(path), exist_ok=True)
with open(path, "w", encoding="utf-8") as fh:
    json.dump(cfg, fh, ensure_ascii=False, indent=2)
    fh.write("\n")
os.chmod(path, 0o600)
PY
            ok "Голос настроен"
        fi
    fi
fi

say
if [ "${MODEL_READY:-0}" = "1" ] || [ "$LOCAL_DONE" = "1" ]; then
    say "Готово! Запусти короткую команду:"
    say "  ca"
    say "Первый раз спросит пароль администратора — введи и он запомнит."
    say "Если fish не видит команду, открой новый терминал или выполни: exec fish"
    if [ "$VOICE_READY" = "1" ]; then
        say "Голос: зажми Enter и говори, отпусти — ИИ запустится. Короткий Enter — отправить текст."
    fi
else
    say "Готово! Осталась настройка. Запусти короткую команду:"
    say "  ca setup"
    say "Мастер задаст несколько простых вопросов."
fi
