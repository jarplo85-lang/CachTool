"""Клиент OpenAI-совместимого Chat Completions API с потоковым выводом и tool calls."""

import json
import time
import urllib.error
import urllib.request

from . import __version__


class LLMError(RuntimeError):
    pass


def _error_message(body):
    try:
        data = json.loads(body)
    except Exception:
        return ""
    if not isinstance(data, dict):
        return ""
    err = data.get("error")
    if isinstance(err, dict):
        return str(err.get("message") or err)
    if err:
        return str(err)
    return str(data.get("message") or "")


def _assistant(content, calls):
    msg = {"role": "assistant", "content": content or ""}
    if calls:
        msg["tool_calls"] = calls
    return msg


def _parse_response(resp, on_text):
    content_type = (resp.headers.get("Content-Type") or "").lower()

    if "text/event-stream" not in content_type:
        raw = resp.read().decode("utf-8", "replace")
        try:
            data = json.loads(raw)
        except ValueError:
            raise LLMError(f"Некорректный ответ сервера: {raw[:500]}")
        if isinstance(data, dict) and data.get("error"):
            raise LLMError(_error_message(raw) or raw[:500])
        choices = data.get("choices") or []
        if not choices:
            raise LLMError("Сервер вернул ответ без choices.")
        msg = choices[0].get("message") or {}
        content = msg.get("content") or ""
        if isinstance(content, list):
            content = "".join(
                part.get("text", "") for part in content if isinstance(part, dict)
            )
        if content and on_text:
            on_text(content)
        calls = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function") or {}
            calls.append(
                {
                    "id": tc.get("id") or f"call_{len(calls) + 1}",
                    "type": "function",
                    "function": {
                        "name": fn.get("name", ""),
                        "arguments": fn.get("arguments") or "{}",
                    },
                }
            )
        return _assistant(content, calls)

    content_parts = []
    calls = {}
    for raw_line in resp:
        line = raw_line.decode("utf-8", "replace").strip()
        if not line or line.startswith(":") or not line.startswith("data:"):
            continue
        data_str = line[5:].strip()
        if data_str == "[DONE]":
            break
        try:
            chunk = json.loads(data_str)
        except ValueError:
            continue
        if not isinstance(chunk, dict):
            continue
        if chunk.get("error"):
            err = chunk["error"]
            raise LLMError(err.get("message") if isinstance(err, dict) else str(err))
        for ch in chunk.get("choices") or []:
            delta = ch.get("delta") or {}
            piece = delta.get("content")
            if piece:
                if isinstance(piece, list):
                    piece = "".join(
                        p.get("text", "") for p in piece if isinstance(p, dict)
                    )
                content_parts.append(piece)
                if on_text:
                    on_text(piece)
            for tc in delta.get("tool_calls") or []:
                idx = tc.get("index", 0)
                slot = calls.setdefault(
                    idx, {"id": "", "function": {"name": "", "arguments": ""}}
                )
                if tc.get("id") and not slot["id"]:
                    slot["id"] = tc["id"]
                fn = tc.get("function") or {}
                if fn.get("name"):
                    slot["function"]["name"] += fn["name"]
                if fn.get("arguments"):
                    slot["function"]["arguments"] += fn["arguments"]

    out_calls = []
    for idx in sorted(calls):
        slot = calls[idx]
        out_calls.append(
            {
                "id": slot["id"] or f"call_{idx + 1}",
                "type": "function",
                "function": {
                    "name": slot["function"]["name"],
                    "arguments": slot["function"]["arguments"] or "{}",
                },
            }
        )
    return _assistant("".join(content_parts), out_calls)


def chat(cfg, messages, tools, on_text=None, retries=2):
    """Отправить запрос и вернуть сообщение ассистента (dict).

    retries — сколько дополнительных попыток сделать при 429/5xx и сетевых сбоях.
    """
    url = cfg["base_url"].rstrip("/") + "/chat/completions"
    payload = {
        "model": cfg["model"],
        "messages": messages,
        "tools": tools,
        "tool_choice": "auto",
        "stream": True,
    }
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Accept": "text/event-stream, application/json",
        "User-Agent": f"cachy-agent/{__version__}",
    }
    if cfg.get("api_key"):
        headers["Authorization"] = "Bearer " + cfg["api_key"]
    if "openrouter.ai" in url:
        headers["X-Title"] = "cachy-agent"

    try:
        timeout = int(cfg.get("timeout", 120))
    except (TypeError, ValueError):
        timeout = 120
    if cfg.get("mode") == "game":
        # В игре видеокарта занята, локальная модель отвечает медленно.
        timeout = max(timeout, 600)
    last_error = ""
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return _parse_response(resp, on_text)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")
            detail = _error_message(body) or body[:500]
            last_error = f"HTTP {exc.code}: {detail}"
            if exc.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(2 if attempt == 0 else 5)
                continue
            raise LLMError(last_error)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            last_error = f"Сетевая ошибка: {reason}"
            if attempt < retries:
                time.sleep(2 if attempt == 0 else 5)
                continue
            raise LLMError(last_error)
    raise LLMError(last_error or "Неизвестная ошибка запроса")
