"""Meta's official Instagram API, for your own professional account.

Reads your posts, their numbers and their comments. The only thing that can change anything is `reply`, which the MCP
server never calls: it is used by `insta-saver replies` and the dashboard, where a person approves each one.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

from .store import Store, home

API = "https://graph.instagram.com/v27.0"
METRICS = "views,reach,saved,shares,likes,comments,ig_reels_avg_watch_time,reels_skip_rate"


class InstagramError(ValueError):
    pass


def save_token(token: str) -> None:
    path = home() / "instagram-token"
    path.unlink(missing_ok=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
        file.write(token.strip())


def connected() -> bool:
    return (home() / "instagram-token").is_file()


def _token() -> str:
    path = home() / "instagram-token"
    if not path.is_file():
        raise InstagramError("Instagram is not connected. The user can run `insta-saver connect` in a terminal.")
    return path.read_text().strip()


def _id(value: str) -> str:
    if not re.fullmatch(r"\d{5,30}", value):
        raise InstagramError(f"{value!r} is not an Instagram id.")
    return value


def _call(path: str, method: str = "GET", **params: str | int) -> dict:
    token = _token()
    data = urllib.parse.urlencode(params)
    request = urllib.request.Request(
        f"{API}/{path}" + (f"?{data}" if method == "GET" and data else ""),
        data=data.encode() if method == "POST" else None,
        headers={"Authorization": f"Bearer {token}"},
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        try:
            detail = json.load(error)["error"]["message"]
        except (ValueError, KeyError, TypeError):
            detail = error.reason
        raise InstagramError(f"Instagram said: {str(detail).replace(token, '***')}") from None
    except (urllib.error.URLError, TimeoutError, ValueError) as error:
        raise InstagramError(f"Instagram could not be reached ({type(error).__name__}).") from None


def me() -> dict:
    data = _call("me", fields="user_id,username")
    return data["data"][0] if isinstance(data.get("data"), list) and data["data"] else data


def posts(limit: int) -> list[dict]:
    fields = "id,caption,permalink,timestamp,media_product_type,like_count,comments_count"
    return _call("me/media", fields=fields, limit=limit).get("data", [])


def numbers(media_id: str) -> dict[str, float]:
    found = {}
    for metric in _call(f"{_id(media_id)}/insights", metric=METRICS).get("data", []):
        values = metric.get("values") or [{}]
        found[metric["name"]] = values[0].get("value", metric.get("total_value", {}).get("value"))
    return found


def comments(media_id: str) -> list[dict]:
    fields = "id,text,username,timestamp,replies{username}"
    return _call(f"{_id(media_id)}/comments", fields=fields, limit=50).get("data", [])


def comment(comment_id: str) -> dict:
    return _call(_id(comment_id), fields="id,text,username")


def reply(comment_id: str, message: str) -> str:
    return _call(f"{_id(comment_id)}/replies", "POST", message=message)["id"]


def send_draft(store: Store, reply_id: int, text: str) -> None:
    """Send one approved draft. It is claimed first: if Instagram's answer is lost, it must not go out twice."""
    if not text.strip() or len(text) > 1000:
        raise ValueError("A reply needs between 1 and 1000 characters.")
    _token()  # not connected: say so while it is still a draft
    comment_id = store.claim(reply_id, text)
    store.mark(reply_id, "sent", text, reply(comment_id, text))
