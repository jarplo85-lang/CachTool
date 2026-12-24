"""Поиск в интернете (DuckDuckGo, запасной Bing) и загрузка страниц без внешних зависимостей."""

import base64
import html
import re
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
MAX_BYTES = 2_000_000


class WebError(Exception):
    pass


def _fetch(url, accept="text/html,application/xhtml+xml"):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": accept,
            "Accept-Language": "ru,en;q=0.8",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = resp.read(MAX_BYTES)
            charset = resp.headers.get_content_charset() or "utf-8"
            return data.decode(charset, "replace"), resp.geturl()
    except urllib.error.HTTPError as exc:
        raise WebError(f"HTTP {exc.code} при загрузке {url}")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise WebError(f"Сетевая ошибка: {getattr(exc, 'reason', exc)}")


def _clean_url(href):
    if not href:
        return ""
    href = html.unescape(href)
    if href.startswith("//"):
        href = "https:" + href
    elif href.startswith("/"):
        href = "https://duckduckgo.com" + href
    parsed = urllib.parse.urlparse(href)
    if "duckduckgo.com" in parsed.netloc and parsed.path.startswith("/l/"):
        qs = urllib.parse.parse_qs(parsed.query)
        target = (qs.get("uddg") or [""])[0]
        if target:
            return urllib.parse.unquote(target)
    return href


class _SearchParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.results = []
        self._mode = None
        self._buf = []
        self._href = ""

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        if "result__a" in classes:
            self._mode = "title"
            self._buf = []
            self._href = attrs.get("href") or ""
        elif "result__snippet" in classes:
            self._mode = "snippet"
            self._buf = []

    def handle_endtag(self, tag):
        if tag != "a" or self._mode is None:
            return
        text = re.sub(r"\s+", " ", "".join(self._buf)).strip()
        if self._mode == "title":
            self.results.append({"title": text, "url": _clean_url(self._href), "snippet": ""})
        elif self._mode == "snippet" and self.results and not self.results[-1]["snippet"]:
            self.results[-1]["snippet"] = text
        self._mode = None
        self._buf = []

    def handle_data(self, data):
        if self._mode:
            self._buf.append(data)


def _decode_bing(href):
    """Bing прячет настоящий адрес в параметре u=a1<base64>."""
    try:
        parsed = urllib.parse.urlparse(href)
        if "bing.com" not in parsed.netloc or not parsed.path.startswith("/ck/"):
            return href
        qs = urllib.parse.parse_qs(parsed.query)
        u = (qs.get("u") or [""])[0]
        if u.startswith("a1"):
            raw = u[2:]
            raw += "=" * (-len(raw) % 4)
            target = base64.urlsafe_b64decode(raw).decode("utf-8", "replace")
            if target.startswith(("http://", "https://")):
                return target
    except Exception:
        pass
    return href


class _BingParser(HTMLParser):
    """Разбор выдачи Bing: блоки li.b_algo с ссылкой в h2 и описанием в p."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.results = []
        self._in_result = False
        self._depth = 0
        self._capture = None
        self._buf = []
        self._cur = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        if tag == "li" and "b_algo" in classes:
            self._in_result = True
            self._depth = 1
            self._cur = {"title": "", "url": "", "snippet": ""}
            return
        if self._in_result and tag == "li":
            self._depth += 1
        if not self._in_result or self._cur is None:
            return
        if tag == "a" and not self._cur["url"] and attrs.get("href", "").startswith(("http://", "https://")):
            self._capture = "title"
            self._buf = []
            self._cur["url"] = _decode_bing(html.unescape(attrs["href"]))
        elif tag == "p" and not self._cur["snippet"]:
            self._capture = "snippet"
            self._buf = []

    def handle_endtag(self, tag):
        if self._capture and tag in ("a", "p"):
            text = re.sub(r"\s+", " ", "".join(self._buf)).strip()
            if self._capture == "title" and not self._cur["title"]:
                # Bing часто добавляет в заголовок адрес сайта — убираем его.
                text = re.split(r"https?://", text, 1)[0].strip() or text
                self._cur["title"] = text
            elif self._capture == "snippet" and text:
                self._cur["snippet"] = text
            self._capture = None
            self._buf = []
        if self._in_result and tag == "li":
            self._depth -= 1
            if self._depth <= 0:
                if self._cur and self._cur["url"]:
                    if not self._cur["title"]:
                        self._cur["title"] = self._cur["url"]
                    self.results.append(self._cur)
                self._in_result = False
                self._cur = None

    def handle_data(self, data):
        if self._capture:
            self._buf.append(data)


def _search_ddg(query):
    url = "https://html.duckduckgo.com/html/?q=" + urllib.parse.quote_plus(query)
    page, _ = _fetch(url)
    parser = _SearchParser()
    parser.feed(page)
    return [r for r in parser.results if r.get("url")]


def _search_bing(query):
    url = "https://www.bing.com/search?q=" + urllib.parse.quote_plus(query) + "&setlang=ru"
    page, _ = _fetch(url)
    parser = _BingParser()
    parser.feed(page)
    return [r for r in parser.results if r.get("url")]


def web_search(query, max_results=5):
    query = (query or "").strip()
    if not query:
        raise WebError("пустой запрос")
    try:
        max_results = max(1, min(10, int(max_results)))
    except (TypeError, ValueError):
        max_results = 5
    results = []
    errors = []
    for engine in (_search_ddg, _search_bing):
        try:
            results = engine(query)
        except WebError as exc:
            errors.append(str(exc))
            continue
        if results:
            break
    if not results:
        if errors and len(errors) == 2:
            raise WebError("; ".join(errors))
        if errors:
            raise WebError(errors[0] + " (запасной поисковик тоже не дал результата)")
        return "(ничего не найдено)"
    lines = []
    for i, item in enumerate(results[:max_results], 1):
        lines.append(f"{i}. {item['title']}\n   {item['url']}")
        if item["snippet"]:
            lines.append(f"   {item['snippet']}")
    return "\n".join(lines)


class _TextParser(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "template", "nav", "footer"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip += 1
        elif tag in ("p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "pre", "section", "article"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def fetch_url(url, max_chars=8000):
    url = (url or "").strip()
    if not url:
        raise WebError("URL не указан")
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    try:
        max_chars = max(500, min(20000, int(max_chars)))
    except (TypeError, ValueError):
        max_chars = 8000
    body, final_url = _fetch(url)
    parser = _TextParser()
    parser.feed(body)
    text = "".join(parser.parts)
    lines = [re.sub(r"[ \t\r\f\v]+", " ", line).strip() for line in text.splitlines()]
    text = "\n".join(line for line in lines if line)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text:
        return f"Страница {final_url} без текста."
    if len(text) > max_chars:
        text = text[:max_chars] + f"\n… обрезано (всего {len(text)} символов)"
    return f"URL: {final_url}\n\n{text}"
