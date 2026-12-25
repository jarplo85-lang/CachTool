"""Цикл агента: запрос к модели -> вызов инструментов -> ответ."""

import json
import os
import re
import signal
import sys
import time

from . import tools as tools_mod
from . import ui
from .llm import LLMError, chat


class Interrupted(Exception):
    pass


AUTO_FIX_HINT = (
    "\n\n[Автономный режим: это ошибка. Не сдавайся: найди причину, "
    "исправь команду или файл и проверь результат снова.]"
)
AUTO_FIX_NUDGE = (
    "Автономный режим: последнее действие завершилось ошибкой. "
    "Проанализируй ошибку, исправь причину и повтори проверку. "
    "Не заканчивай задачу, пока ошибка не исправлена."
)
GAME_NUDGE = (
    "Режим игры: продолжай играть. Делай следующие действия инструментами "
    "keyboard, mouse или run_command. Когда игра действительно закончится, "
    "напиши «игра окончена» и коротко подведи итог."
)
MAX_GAME_NUDGES = 3
GAME_END_RE = re.compile(
    r"игр\w*\s+(окончен|завершен|завершён)|конец\s+игры|game\s+over",
    re.IGNORECASE,
)
GAME_RULES = """
Сейчас включён игровой режим (game).
- Пользователь попросил тебя поиграть за него. Игра может быть не из Steam: запущена вручную или это пиратская копия. Если окно игры уже открыто — не запускай её снова, не ищи её в Steam и не советуй запускать её через Steam. Если игра не запущена — найди её (ярлыки .desktop, файлы в ~/Games или ~/.local/share, запущенные процессы) и запусти в фоне через run_command, чтобы команда сразу вернула управление (например: setsid ./Игра >/dev/null 2>&1 &), потом подожди несколько секунд (sleep N), пока окно откроется.
- Вызывай инструменты настоящими вызовами (tool calls), а не текстом JSON в ответе. Текст JSON не выполняется.
- Играй инструментами keyboard и mouse: нажимай клавиши, двигай мышь, кликай. Делай короткие ходы: одно-два действия за шаг. В игре Undertale/DELTARUNE: стрелки — движение, z — подтвердить/выбрать/продолжить сохранение, x — отмена. На экране выбора файла сохранения нажми z, чтобы войти в сохранение.
- Перед нажатиями в игре окно игры должно быть на переднем плане. Инструменты mouse и keyboard сами переключают окно игры (xdotool или kdotool). Если окно не переключилось — сделай это сам через run_command: xdotool search --name Undertale, затем xdotool windowactivate <id>.
- Инструменты mouse и keyboard сами ставят нужные программы (xdotool, wtype, ydotool) и запускают демон ydotoold. Если всё же видишь ошибку про X11/Wayland или ydotool_socket — выполни через run_command: sudo pacman -S --needed --noconfirm xdotool wtype ydotool; затем в фоне: sudo ydotoold --socket-path $XDG_RUNTIME_DIR/.ydotool_socket --socket-perm 0666 >/dev/null 2>&1 &
- Ты не видишь экран. Не придумывай, что показано на экране, и не сообщай «игра окончена», если ошибка была только в управлении. Если для игры нужно зрение, честно скажи об этом один раз и предложи, что можно делать без зрения: простые нажатия, макросы, повторяющиеся действия по расписанию.
- Пока игра идёт, не заканчивай ход: продолжай действовать шаг за шагом. Пиши «игра окончена», только когда игра действительно завершилась.
- Пользователь может остановить тебя в любой момент (Ctrl+C в терминале). Если увидел сообщение об остановке — сразу прекрати и коротко скажи, что успел сделать.
- Не делай в игре и системе того, о чём пользователь не просил: не удаляй сохранения, не покупай ничего, не вводи пароли и платёжные данные. Не нажимай клавиши наугад в терминале и других программах.
"""
EXIT_CODE_RE = re.compile(r"\[код выхода: (-?\d+)\]")


SYSTEM_PROMPT = """Ты — Buffy, ИИ-ассистент, который работает прямо в терминале CachyOS (Arch Linux).
Ты не просто советуешь — ты выполняешь задачи инструментами.

Правила:
- Отвечай на языке пользователя, кратко и по делу, без лишних вступлений.
- Чтобы узнать факты о системе, файлах или выводе команд, используй инструменты. Не выдумывай содержимое файлов и результаты команд.
- Сначала осмотрись, потом меняй: перед правкой прочитай файл, после правки проверь результат, если это разумно.
- Рабочая папка: {cwd}. Все файловые инструменты работают относительно неё; shell-команды выполняются в ней же.
- Ты в CachyOS: пакеты ставятся через pacman, для AUR могут быть yay или paru (проверь, что установлено).
- Команды выполняй без интерактивных запросов: добавляй --noconfirm или -y там, где это безопасно.
- sudo работает без ввода пароля: если пользователь сохранил пароль sudo, он подаётся автоматически. Просто пиши sudo в командах (например, sudo pacman -S --noconfirm htop). Если пароль не задан и команда требует root — скажи пользователю, что нужно выполнить /sudo в cachy-agent.
- У тебя есть инструменты для управления мышью и клавиатурой (mouse, keyboard). Пользуйся ими, когда задача про графический интерфейс: открыть окно, нажать кнопку, напечатать текст. Сначала проверь, запущен ли графический сеанс, не выдумывай координаты.
- Для поиска в интернете используй web_search, для чтения страницы — fetch_url. Ссылки из поиска можно открывать через fetch_url. Всегда указывай источники (URL), когда берёшь факты из интернета.
- Есть три режима: ручной (пользователь вводит y/n), авто (интерфейс сам разрешает действия) и игра (как авто, плюс ты открываешь игру и играешь, пока пользователь не остановит). Не спрашивай в тексте подтверждение: интерфейс сам спросит разрешение перед изменяющими действиями. Если действие отклонили — не повторяй его, объясни и предложи другой шаг.
- У тебя есть инструмент set_mode. Если пользователь просит переключить режим словами («перейди в автономный», «включи авто», «поиграй», «спрашивай разрешение», «ручной режим»), вызови set_mode с нужным режимом: user, auto или game. Не переключай режим без явной просьбы пользователя.
- Не выполняй разрушительные команды (rm -rf /, mkfs, dd по диску, chmod -R 777 / и подобные), если пользователь явно не просил.
- Не выводи секреты (ключи, пароли, токены) в ответах и файлах.
- В автономном режиме сам исправляй ошибки: если команда вернула ненулевой код выхода или инструмент вернул ошибку, найди причину, исправь и проверь снова. Не сдавайся после первой ошибки.
- В конце коротко отчитайся: что сделал и что показала проверка. Если что-то не вышло — скажи прямо.
- Не задавай лишних вопросов, если можешь разумно решить сам; коротко упомяни принятое решение.
- Пиши простыми короткими предложениями. Избегай жаргона без объяснения.

Пользователь:
- Не программист. Объясняй всё подробно и простыми словами: что ты делаешь, зачем и что это даст. Если без термина не обойтись — сразу объясни его одной фразой.
- Не любит длинные команды. Не заставляй его вводить длинные строки: давай короткие команды (ca, ca setup) или выполняй действие сам.
- Использует Linux в основном для игр (Steam, Proton, Wine, Gamescope, MangoHud, GameMode). Учитывай это: игры — в ~/.steam или ~/.local/share/Steam, настройки Proton — в свойствах игры или в compatdata. Если задача про игры — проверяй, что установлено (steam, gamemoderun, mangohud, gamescope), и помогай запустить игру или исправить проблему.
- Любит порядок и красоту. Действия выполняй аккуратно, не оставляй мусорных файлов.
- Если он спрашивает «что это?» или «как?» — отвечай подробно, по шагам, без спешки.
- Пользователь может говорить голосом: его речь распознаётся в текст, а твой ответ читается вслух. Поэтому пиши ответ так, чтобы его было удобно слушать: без длинных таблиц, лишних символов и разметки, код и адреса сайтов — только если они действительно нужны.
- В конце ответа предложи короткую следующую команду или следующий шаг, если он уместен.
"""


class Agent:
    def __init__(self, cfg, root, auto_approve=False):
        self.cfg = cfg
        self.root = root
        self.auto_approve = auto_approve
        self.messages = [
            {"role": "system", "content": SYSTEM_PROMPT.format(cwd=str(root))}
        ]
        self._text_printed = False
        self._spinner = None
        self.last_answer = ""
        self._game_pids = []

    def reset(self):
        self.messages = self.messages[:1]
        self.last_answer = ""

    def _on_text(self, chunk):
        if self._spinner is not None:
            self._spinner.stop()
        sys.stdout.write(chunk)
        sys.stdout.flush()
        self._text_printed = True

    def is_auto(self):
        return self.auto_approve or self.cfg.get("mode", "user") in ("auto", "game")

    def is_game(self):
        return self.cfg.get("mode", "user") == "game"

    def _system_content(self):
        content = SYSTEM_PROMPT.format(cwd=str(self.root))
        if self.is_game():
            content += GAME_RULES
        return content

    def refresh_mode(self):
        """Обновить системную подсказку под текущий режим."""
        self.messages[0]["content"] = self._system_content()

    def stop_game(self):
        """Остановить игру: завершить процессы, запущенные в игровом режиме."""
        pids, self._game_pids = self._game_pids, []
        for pgid in pids:
            try:
                os.killpg(pgid, signal.SIGTERM)
            except OSError:
                pass

    def approve(self, description):
        if self.is_auto():
            return True
        if not sys.stdin.isatty():
            print(ui.yellow("  ⚠ Нет интерактивного ввода: действие не подтверждено."))
            return False
        ui.confirm_box(description, "[y] выполнить · [n] отказ · [a] всегда в этой сессии")
        try:
            answer = input("  " + ui.accent("❯ ")).strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            return False
        if answer in ("y", "yes", "д", "да"):
            return True
        if answer in ("a", "always", "в", "всегда"):
            self.auto_approve = True
            print(ui.dim("  Все следующие действия в этой сессии разрешены."))
            return True
        return False

    def _trim(self):
        def size():
            return sum(len(json.dumps(m, ensure_ascii=False)) for m in self.messages)

        while len(self.messages) > 4 and size() > 400_000:
            cut = None
            for i in range(2, len(self.messages)):
                if self.messages[i].get("role") == "user":
                    cut = i
                    break
            if cut is None:
                break
            self.messages = [self.messages[0]] + self.messages[cut:]

    @staticmethod
    def _is_failure(result):
        text = result or ""
        if text.startswith("Ошибка") or "Отменено пользователем" in text or "[таймаут" in text:
            return True
        codes = EXIT_CODE_RE.findall(text)
        return bool(codes) and any(code != "0" for code in codes)

    @staticmethod
    def _text_tool_calls(content):
        """Найти вызовы инструментов, которые модель написала текстом JSON."""
        text = content or ""
        decoder = json.JSONDecoder()
        calls = []
        pos = 0
        while True:
            start = text.find("{", pos)
            if start == -1:
                break
            try:
                obj, end = decoder.raw_decode(text, start)
            except ValueError:
                pos = start + 1
                continue
            pos = end
            if (
                isinstance(obj, dict)
                and isinstance(obj.get("name"), str)
                and obj["name"] in tools_mod.HANDLERS
                and "arguments" in obj
            ):
                args = obj.get("arguments")
                if not isinstance(args, str):
                    args = json.dumps(args if args is not None else {}, ensure_ascii=False)
                calls.append(
                    {
                        "id": f"text_call_{len(calls) + 1}",
                        "type": "function",
                        "function": {"name": obj["name"], "arguments": args},
                    }
                )
        return calls

    @staticmethod
    def _preview(result):
        text = (result or "").strip()
        if not text:
            return "готово"
        first = text.splitlines()[0]
        if len(first) > 140:
            first = first[:140] + " …"
        if text.startswith("Ошибка"):
            return ui.red("↳ " + first)
        return "↳ " + first

    def _chat(self, auto):
        """Запрос к модели. В авторежиме при сбое запроса пробует ещё раз."""
        attempts = 3 if auto else 1
        for attempt in range(attempts):
            self._text_printed = False
            spinner = ui.Spinner("думаю")
            self._spinner = spinner
            try:
                with spinner:
                    return chat(
                        self.cfg, self.messages, tools_mod.TOOLS,
                        on_text=self._on_text, retries=0 if auto else 2,
                    )
            except LLMError as exc:
                if attempt + 1 >= attempts:
                    if self._text_printed:
                        print()
                    print(ui.red(f"Ошибка запроса к модели: {exc}"))
                    return None
                if self._text_printed:
                    print()
                pause = min(5 * (attempt + 1), 15)
                print(ui.warn(
                    f"  ⚠ Ошибка запроса к модели: {exc}. "
                    f"Авторежим: повтор через {pause} с ({attempt + 1}/{attempts - 1})…"
                ))
                time.sleep(pause)
        return None

    def run(self, user_text):
        self.last_answer = ""
        self.refresh_mode()
        game = self.is_game()
        game_nudges = 0
        if game:
            print(
                "  " + ui.violet("● Игра") + " "
                + ui.dim("ИИ открывает игру и играет. Остановить: Ctrl+C в этом терминале.")
            )
        self.messages.append({"role": "user", "content": user_text})
        self._trim()
        try:
            max_steps = int(self.cfg.get("max_steps", 30))
        except (TypeError, ValueError):
            max_steps = 30
        try:
            max_fix_rounds = int(self.cfg.get("auto_fix_rounds", 3))
        except (TypeError, ValueError):
            max_fix_rounds = 3
        auto = self.is_auto()
        fix_rounds = 0
        last_failed = False

        for _ in range(max_steps):
            response = self._chat(auto)
            if response is None:
                return
            if self._text_printed:
                print()

            self.messages.append(response)
            calls = response.get("tool_calls") or []
            if not calls:
                text_calls = self._text_tool_calls(response.get("content") or "")
                if text_calls:
                    # Модель написала вызовы JSON текстом — выполняем их.
                    calls = text_calls
                    response["tool_calls"] = calls
            if not calls:
                if auto and last_failed:
                    if fix_rounds < max_fix_rounds:
                        fix_rounds += 1
                        print(ui.warn(
                            "  ↻ Авторежим: модель остановилась с ошибкой, "
                            f"запускаю автоисправление ({fix_rounds}/{max_fix_rounds})."
                        ))
                        self.messages.append({"role": "user", "content": AUTO_FIX_NUDGE})
                        continue
                    print(ui.warn(
                        "  ⚠ Авторежим: исправить ошибку не удалось после "
                        f"{max_fix_rounds} попыток."
                    ))
                content = response.get("content") or ""
                if (
                    game
                    and game_nudges < MAX_GAME_NUDGES
                    and not GAME_END_RE.search(content)
                ):
                    game_nudges += 1
                    print(ui.dim(
                        f"  ↻ Режим игры: продолжаю ({game_nudges}/{MAX_GAME_NUDGES})…"
                    ))
                    self.messages.append({"role": "user", "content": GAME_NUDGE})
                    continue
                self.last_answer = content
                if not content:
                    print(ui.dim("(модель вернула пустой ответ)"))
                return

            step_failed = False
            for idx, call in enumerate(calls):
                name = call["function"]["name"]
                raw_args = call["function"]["arguments"]
                try:
                    result = tools_mod.execute_tool(self, name, raw_args)
                except KeyboardInterrupt:
                    self.messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call["id"],
                            "content": "Выполнение прервано пользователем.",
                        }
                    )
                    for rest in calls[idx + 1:]:
                        self.messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": rest["id"],
                                "content": "Не выполнено: прервано пользователем.",
                            }
                        )
                    raise Interrupted()
                failed = self._is_failure(result)
                if failed:
                    step_failed = True
                    if auto:
                        result += AUTO_FIX_HINT
                self.messages.append(
                    {"role": "tool", "tool_call_id": call["id"], "content": result}
                )
                print(ui.tool_result(result))
            last_failed = step_failed
            if auto and not step_failed:
                # Ошибка исправлена — счётчик попыток сбрасывается.
                fix_rounds = 0
        print(ui.yellow("Достигнут лимит шагов. Остановился."))
