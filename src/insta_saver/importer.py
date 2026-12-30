"""Read saved reels from Instagram's own data export, or from pasted links."""

from __future__ import annotations

import html
import json
import re
import zipfile
import zlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

LINK = re.compile(r"https?://(?:www\.)?instagram\.com/(?!share/)(?:[\w.]+/)?(reel|reels|p|tv)/([\w-]{5,})")
MAX_BYTES = 50_000_000


def _reel(link: re.Match, author: str = "", saved_at: int | None = None) -> dict:
    kind = "p" if link[1] == "p" else "reel"
    return {
        "id": link[2],
        "url": f"https://www.instagram.com/{kind}/{link[2]}/",
        "author": author,
        "saved_at": saved_at,
    }


def from_text(text: str) -> list[dict]:
    return list({m[2]: _reel(m) for m in LINK.finditer(html.unescape(text))}.values())


def _from_json(node: Any, author: str = "") -> Iterator[dict]:
    if isinstance(node, dict):
        title = node.get("title")
        author = title if isinstance(title, str) and title else author
        link = LINK.match(node["href"]) if isinstance(node.get("href"), str) else None
        if link:
            stamp = node.get("timestamp")
            yield _reel(link, author, stamp if isinstance(stamp, int) and 0 < stamp < 1 << 33 else None)
        for value in node.values():
            yield from _from_json(value, author)
    elif isinstance(node, list):
        for value in node:
            yield from _from_json(value, author)


def _parse(name: str, text: str) -> list[dict]:
    if name.lower().endswith(".json"):
        return list({r["id"]: r for r in _from_json(json.loads(text))}.values())
    return from_text(text)


def from_file(path: Path) -> list[dict]:
    """Accept the export's zip, or its saved_posts / saved_collections file, as JSON or HTML."""
    if not path.is_file():
        raise ValueError(f"File not found: {path}")
    try:
        return _from_file(path)
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError, zlib.error) as error:
        raise ValueError(f"{path.name} is damaged or is not Instagram's export ({error}).") from error
    except json.JSONDecodeError as error:
        raise ValueError(f"{path.name} does not hold valid JSON ({error}).") from error


def _from_file(path: Path) -> list[dict]:
    if path.suffix.lower() != ".zip":
        if path.stat().st_size > MAX_BYTES:
            raise ValueError("That file is too large to be a list of saved posts.")
        return _parse(path.name, path.read_text(encoding="utf-8", errors="replace"))
    found: dict[str, dict] = {}
    with zipfile.ZipFile(path) as archive:
        for item in archive.infolist():
            if (
                re.search(r"saved_(posts|collections)[^/]*\.(json|html)$", item.filename)
                and item.file_size <= MAX_BYTES
            ):
                for reel in _parse(item.filename, archive.read(item).decode("utf-8", "replace")):
                    found.setdefault(reel["id"], reel)
    if not found:
        raise ValueError("No saved posts in this zip. When requesting the export, include 'Saved'.")
    return list(found.values())
