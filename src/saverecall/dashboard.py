"""The dashboard: a page served to this computer only.

It can send replies, so it has to know that a person opened it. Every run has its own key, which arrives in the address
the browser is opened with and is then kept as a cookie. Other websites, other computers and Claude do not get it.
"""

from __future__ import annotations

import hashlib
import json
import mimetypes
import re
import secrets
import subprocess
import sys
import threading
from functools import lru_cache
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import instagram, video
from .store import Store, home

WEB = files("saverecall") / "web"
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/icon.svg": ("icon.svg", "image/svg+xml"),
    "/archivo.woff2": ("archivo.woff2", "font/woff2"),
}
RULES = (
    "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self'; media-src 'self'; "
    "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)
_one_strip = threading.Lock()


def _library() -> dict:
    from .server import folder, videos_to_watch

    with Store() as store:
        reels = store.watched_reels()
        for reel in reels:
            path = Path(reel.pop("file") or "")
            reel["name"], reel["playable"] = path.stem, path.is_file()
        return {
            "reels": reels,
            "topics": store.topics(),
            "waiting": len(videos_to_watch(store)),
            "folder": str(folder()).replace(str(Path.home()), "~", 1),
            "drafts": store.drafts(),
            "unconfirmed": store.unconfirmed(),
            "connected": instagram.connected(),
        }


def _file(reel_id: str) -> Path:
    with Store() as store:
        path = Path(store.reel(reel_id)["file"] or "")
    if path.suffix.lower() not in video.VIDEO_TYPES or not path.is_file():
        raise ValueError("The video has been moved or deleted.")
    return path


def _strip(reel_id: str) -> bytes:
    path = _file(reel_id)
    stamp = f"{path}:{path.stat().st_mtime_ns}"
    saved = home() / "strips" / (hashlib.sha256(stamp.encode()).hexdigest()[:20] + ".jpg")
    with _one_strip:  # one at a time, so a long page does not take over the computer
        if not saved.is_file():
            saved.parent.mkdir(mode=0o700, exist_ok=True)
            saved.write_bytes(video.strip(path))
    return saved.read_bytes()


class _Page(BaseHTTPRequestHandler):
    server: _Server

    def log_message(self, *_: object) -> None:
        pass

    def _send(self, status: int, body: bytes, kind: str, **headers: str) -> None:
        self.send_response(status)
        for name, value in {
            "Content-Type": kind,
            "Content-Length": str(len(body)),
            "Content-Security-Policy": RULES,
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Cache-Control": "no-store",
            **{k.replace("_", "-"): v for k, v in headers.items()},
        }.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data: object, status: int = 200) -> None:
        self._send(status, json.dumps(data).encode(), "application/json")

    def _allowed(self) -> bool:
        cookie = SimpleCookie(self.headers.get("Cookie", "")).get(self.server.cookie)
        return (
            self.headers.get("Host") == self.server.host
            and cookie is not None
            and secrets.compare_digest(cookie.value.encode(), self.server.key.encode())
        )

    def do_GET(self) -> None:
        url = urlparse(self.path)
        given = parse_qs(url.query).get("key", [""])[0]
        if url.path == "/" and given and self.headers.get("Host") == self.server.host:
            if secrets.compare_digest(given.encode(), self.server.key.encode()):
                cookie = f"{self.server.cookie}={self.server.key}; HttpOnly; SameSite=Strict; Path=/"
                self._send(303, b"", "text/plain", Location="/", Set_Cookie=cookie)
                return
        if not self._allowed():
            text = b"This dashboard is closed. Ask Claude to open it again, or run: saverecall dashboard"
            self._send(403, text, "text/plain")
            return
        try:
            self._get(url.path, parse_qs(url.query))
        except (BrokenPipeError, ConnectionResetError):
            pass  # the browser stopped listening, as it does when skipping through a video
        except (ValueError, OSError) as error:
            self._json({"error": str(error)}, 404)

    def _get(self, path: str, query: dict[str, list[str]]) -> None:
        if path in ASSETS:
            name, kind = ASSETS[path]
            self._send(200, (WEB / name).read_bytes(), kind)
        elif path == "/api/library":
            self._json(_library())
        elif path == "/api/search":
            with Store() as store:
                self._json([found["id"] for found in store.search(query.get("q", [""])[0][:200], 500)])
        elif path == "/api/posts":
            from .server import posts_with_numbers

            self._json(posts_with_numbers(12))
        elif match := re.fullmatch(r"/strip/([\w-]+)", path):
            self._send(200, _strip(match[1]), "image/jpeg", Cache_Control="private, max-age=3600")
        elif match := re.fullmatch(r"/video/([\w-]+)", path):
            self._video(_file(match[1]))
        else:
            self._json({"error": "Not found"}, 404)

    def _video(self, path: Path) -> None:
        """Browsers ask for a video in pieces, and need that to jump to a second."""
        size = path.stat().st_size
        wanted = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        first = int(wanted[1]) if wanted else 0
        last = min(int(wanted[2]) if wanted and wanted[2] else size - 1, size - 1)
        if first > last:
            self._send(416, b"", "text/plain", Content_Range=f"bytes */{size}")
            return
        self.send_response(206 if wanted else 200)
        kind = "video/mp4" if path.suffix.lower() in {".mov", ".m4v"} else mimetypes.guess_type(path.name)[0]
        self.send_header("Content-Type", kind or "video/mp4")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(last - first + 1))
        if wanted:
            self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
        self.end_headers()
        with path.open("rb") as file:
            file.seek(first)
            left = last - first + 1
            while left and (chunk := file.read(min(left, 1 << 18))):
                self.wfile.write(chunk)
                left -= len(chunk)

    def do_POST(self) -> None:
        match = re.fullmatch(r"/api/replies/(\d+)/(send|discard)", self.path)
        size = self.headers.get("Content-Length", "")
        if not self._allowed() or self.headers.get("Origin") != f"http://{self.server.host}":
            self._json({"error": "Not allowed"}, 403)
        elif not match or not size.isdigit() or int(size) > 20_000:
            self._json({"error": "Bad request"}, 400)
        else:
            try:
                data = json.loads(self.rfile.read(int(size)) or b"{}")
                with Store() as store:
                    if match[2] == "send":
                        instagram.send_draft(store, int(match[1]), str(data["text"]).strip())
                    else:
                        store.discard(int(match[1]))
                self._json({"done": True})
            except (ValueError, KeyError, TypeError, OSError) as error:
                self._json({"error": str(error)}, 400)


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _Page)
        self.key = secrets.token_urlsafe(24)
        self.host = f"127.0.0.1:{self.server_port}"
        self.cookie = f"saverecall_{self.server_port}"  # cookies are shared between ports


@lru_cache(maxsize=1)
def _running() -> _Server:
    server = _Server()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def start() -> str:
    """Start once per process. The address holds the key: show it to the person, never to Claude."""
    server = _running()
    return f"http://{server.host}/?key={server.key}"


def show(address: str) -> None:
    """Open the browser from a separate process, because anything it prints would corrupt the MCP connection."""
    quiet = subprocess.DEVNULL
    subprocess.Popen([sys.executable, "-m", "webbrowser", address], stdin=quiet, stdout=quiet, stderr=quiet)
