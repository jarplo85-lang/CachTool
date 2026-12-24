"""Голос: запись с микрофона (зажать Enter), распознавание речи и озвучка ответов.

Работает на чистом Python: снаружи нужны только программы
alsa-utils (arecord) или pipewire (pw-record), whisper.cpp (whisper-cli)
и модель ggml-*.bin; для озвучки — espeak-ng, espeak или spd-say.
"""

import codecs
import os
import re
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import termios
import time
import tty
from pathlib import Path

from . import ui

HOLD_DELAY = 0.70   # ждём повтор Enter, чтобы отличить нажатие от удержания
REPEAT_GAP = 0.22   # пауза без повтора — значит, клавишу отпустили
MAX_RECORD = 60     # максимальная длина записи в секундах
REC_RATE = 16000


class VoiceError(Exception):
    pass


def _find_whisper():
    for name in ("whisper-cli", "whisper-cpp", "whisper.cpp"):
        path = shutil.which(name)
        if path:
            return path
    return None


def _find_model(cfg):
    candidates = []
    env = os.environ.get("CACHY_AGENT_WHISPER_MODEL")
    if env:
        candidates.append(Path(env).expanduser())
    cfg_model = (cfg.get("whisper_model") or "").strip()
    if cfg_model:
        candidates.append(Path(cfg_model).expanduser())
    home = Path.home()
    for folder in (
        home / ".local/share/cachy-agent/whisper",
        home / ".cache/whisper.cpp",
        home / ".local/share/whisper.cpp",
        Path("/usr/share/whisper.cpp/models"),
    ):
        if folder.is_dir():
            candidates.extend(sorted(folder.glob("ggml-*.bin")))
    for path in candidates:
        if path.is_file():
            return path
    return None


def _recorder_command(wav):
    if shutil.which("arecord"):
        return [
            "arecord", "-q", "-f", "S16_LE", "-r", str(REC_RATE),
            "-c", "1", "-t", str(MAX_RECORD), str(wav),
        ]
    if shutil.which("pw-record"):
        return [
            "pw-record", "--rate", str(REC_RATE), "--channels", "1",
            "--format", "s16", str(wav),
        ]
    if shutil.which("parecord"):
        return [
            "parecord", f"--rate={REC_RATE}", "--channels=1",
            "--format=s16le", str(wav),
        ]
    return None


def input_ready(cfg):
    """Готов ли голосовой ввод. Возвращает ((whisper, модель), причина)."""
    if cfg.get("voice") is False:
        return None, "выключен в настройках (ca setup)"
    if _recorder_command(Path("/tmp/x.wav")) is None:
        return None, "нет записи звука — поставь sudo pacman -S --needed alsa-utils"
    whisper = _find_whisper()
    if not whisper:
        return None, "нет whisper.cpp — поставь: paru -S whisper.cpp"
    model = _find_model(cfg)
    if not model:
        return None, "нет модели whisper — перезапусти bash install.sh или укажи whisper_model в настройках"
    return (whisper, model), ""


def _clean_whisper_stdout(text):
    lines = []
    for line in (text or "").splitlines():
        line = re.sub(r"^\s*\[[\d:.\s\->]+\]\s*", "", line).strip()
        if line and not line.startswith(("whisper_", "system_info", "main:", "ggml_")):
            lines.append(line)
    return " ".join(lines)


def transcribe(wav, whisper, model, cfg):
    """Превратить запись в текст через whisper.cpp."""
    lang = (cfg.get("voice_lang") or "ru").strip() or "ru"
    with tempfile.TemporaryDirectory(prefix="cachy-agent-voice-") as tmp:
        prefix = str(Path(tmp) / "out")
        cmd = [
            whisper, "-m", str(model), "-f", str(wav), "-l", lang,
            "-nt", "-otxt", "-of", prefix,
        ]
        try:
            proc = subprocess.run(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, errors="replace", timeout=180,
            )
        except subprocess.TimeoutExpired:
            raise VoiceError("распознавание заняло больше 3 минут")
        except OSError as exc:
            raise VoiceError(f"не удалось запустить whisper: {exc}")
        text = ""
        txt_path = Path(prefix + ".txt")
        if txt_path.exists():
            try:
                text = txt_path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                text = ""
        if not text.strip():
            text = _clean_whisper_stdout(proc.stdout)
        if not text.strip():
            err = [ln for ln in (proc.stderr or "").splitlines() if ln.strip()]
            detail = err[-1] if err else f"код выхода {proc.returncode}"
            raise VoiceError(f"whisper не распознал речь ({detail})")
        return " ".join(text.split())


# --- Озвучка ответов -------------------------------------------------------

_tts_proc = None


def _tts_name():
    for name in ("espeak-ng", "espeak", "spd-say"):
        if shutil.which(name):
            return name
    return None


def tts_ready():
    return _tts_name() is not None


def clean_for_speech(text):
    """Убрать разметку и код, чтобы озвучка не читала символы вслух."""
    text = ui.strip_ansi(text or "")
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+", " ссылка ", text)
    text = re.sub(r"(?m)^\s{0,3}#{1,6}\s*", "", text)
    text = re.sub(r"(?m)^\s*[-*+]\s+", "", text)
    text = re.sub(r"[*_#>|]+", " ", text)
    return " ".join(text.split())


def stop_speaking():
    global _tts_proc
    if _tts_proc is not None and _tts_proc.poll() is None:
        try:
            _tts_proc.terminate()
        except OSError:
            pass
    _tts_proc = None


def speak(text, cfg=None):
    """Озвучить текст в фоне. Возвращает True, если запустилась программа."""
    global _tts_proc
    say = clean_for_speech(text)
    if not say:
        return False
    name = _tts_name()
    if not name:
        return False
    lang = ((cfg or {}).get("voice_lang") or "ru").strip() or "ru"
    if name == "spd-say":
        cmd = ["spd-say", "-l", lang, say]
    else:
        cmd = [name, "-v", lang, "-s", "165", say]
    stop_speaking()
    try:
        _tts_proc = subprocess.Popen(
            cmd, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    except OSError:
        return False
    return True


# --- Запись с микрофона ----------------------------------------------------

class _Recorder:
    def __init__(self):
        self.tmp = tempfile.mkdtemp(prefix="cachy-agent-rec-")
        self.wav = Path(self.tmp) / "voice.wav"
        self.proc = None

    def start(self):
        cmd = _recorder_command(self.wav)
        if cmd is None:
            raise VoiceError("нет программы записи звука (alsa-utils или pipewire)")
        self.proc = subprocess.Popen(
            cmd, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )

    def stop(self):
        """Остановить запись и вернуть путь к wav (или None, если тишина)."""
        if self.proc is not None:
            if self.proc.poll() is None:
                try:
                    self.proc.send_signal(signal.SIGINT)
                    self.proc.wait(timeout=1.5)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    try:
                        self.proc.wait(timeout=1.5)
                    except subprocess.TimeoutExpired:
                        pass
                except OSError:
                    pass
            self.proc = None
        try:
            if self.wav.exists() and self.wav.stat().st_size > 1000:
                return self.wav
        except OSError:
            pass
        return None

    def cleanup(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def cancel(self):
        self.stop()
        self.cleanup()


# --- Ввод строки: короткий Enter — отправить, зажатый — голос --------------

class LineReader:
    """Чтение строки в сыром режиме терминала с распознаванием удержания Enter."""

    def __init__(self, cfg):
        self.cfg = cfg
        self._stash = b""
        self._fd = None
        self._ready, self.reason = input_ready(cfg)

    @property
    def voice_ready(self):
        return self._ready is not None

    def refresh(self):
        self._ready, self.reason = input_ready(self.cfg)

    def _write(self, text):
        sys.stdout.write(text)
        sys.stdout.flush()

    def _push_back(self, data):
        self._stash = data + self._stash

    def _read_byte(self, timeout=None):
        if self._stash:
            byte, self._stash = self._stash[:1], self._stash[1:]
            return byte
        if timeout is None:
            while True:
                try:
                    data = os.read(self._fd, 1024)
                except InterruptedError:
                    continue
                if not data:
                    return b""
                self._stash += data[1:]
                return data[:1]
        try:
            ready, _, _ = select.select([self._fd], [], [], max(0.0, timeout))
        except (OSError, ValueError):
            return None
        if not ready:
            return None
        try:
            data = os.read(self._fd, 1024)
        except InterruptedError:
            return None
        if not data:
            return b""
        self._stash += data[1:]
        return data[:1]

    def _skip_escape(self):
        """Пропустить escape-последовательность (стрелки, F-клавиши)."""
        byte = self._read_byte(timeout=0.05)
        if byte in (b"[", b"O"):
            for _ in range(8):
                byte = self._read_byte(timeout=0.05)
                if not byte or (b"A" <= byte <= b"Z") or (b"a" <= byte <= b"z") or byte == b"~":
                    break

    def _enter(self, buf):
        try:
            rec = _Recorder()
            rec.start()
        except (OSError, VoiceError):
            rec = None

        if rec is None:
            line = "".join(buf)
            buf.clear()
            self._write("\r\n")
            return line

        held = False
        deadline = time.monotonic() + HOLD_DELAY
        while True:
            wait = deadline - time.monotonic()
            if wait <= 0:
                break
            byte = self._read_byte(timeout=wait)
            if byte is None or byte == b"":
                break
            if byte in (b"\r", b"\n"):
                if not held:
                    held = True
                    self._write(
                        "\r\n  " + ui.accent("● ")
                        + ui.dim("записываю… отпусти Enter — отправлю")
                    )
                deadline = time.monotonic() + REPEAT_GAP
                continue
            self._push_back(byte)
            break

        if not held:
            # Короткое нажатие: обычная отправка текста.
            rec.cancel()
            line = "".join(buf)
            buf.clear()
            self._write("\r\n")
            return line

        wav = rec.stop()
        buf.clear()
        self._write("\r\033[K" + "  " + ui.accent("🎤 ") + ui.dim("распознаю…"))
        if wav is None:
            rec.cleanup()
            self._write(
                "\r\033[K  "
                + ui.warn("⚠ Микрофон ничего не записал. Проверь микрофон и громкость записи.")
                + "\r\n"
            )
            return ""
        whisper, model = self._ready
        try:
            text = transcribe(wav, whisper, model, self.cfg)
        except VoiceError as exc:
            self._write(
                "\r\033[K  " + ui.warn("⚠ Не получилось распознать: " + str(exc)) + "\r\n"
            )
            return ""
        finally:
            rec.cleanup()
        if not text:
            self._write("\r\033[K  " + ui.dim("(тишина — ничего не услышал)") + "\r\n")
            return ""
        self._write("\r\033[K  " + ui.accent("🎤 ") + ui.bold(text) + "\r\n")
        return text

    def read(self, prompt):
        """Прочитать строку. Короткий Enter — вернуть набранный текст,
        зажатый Enter — записать голос, распознать и вернуть текст."""
        if not self.voice_ready:
            return input(prompt)
        fd = sys.stdin.fileno()
        try:
            old = termios.tcgetattr(fd)
        except termios.error:
            return input(prompt)
        self._fd = fd
        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        buf = []
        self._write(prompt)
        try:
            tty.setraw(fd)
            while True:
                byte = self._read_byte()
                if byte == b"":
                    raise EOFError
                if byte in (b"\r", b"\n"):
                    result = self._enter(buf)
                    if result is not None:
                        return result
                    continue
                if byte == b"\x1b":
                    self._skip_escape()
                    continue
                text = decoder.decode(byte)
                if not text:
                    continue
                for ch in text:
                    if ch in ("\x7f", "\b"):
                        if buf:
                            buf.pop()
                            self._write("\b \b")
                    elif ch == "\x03":
                        raise KeyboardInterrupt
                    elif ch == "\x04":
                        if not buf:
                            raise EOFError
                    elif ch == "\x15":
                        while buf:
                            buf.pop()
                            self._write("\b \b")
                    elif ord(ch) >= 32:
                        buf.append(ch)
                        self._write(ch)
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
