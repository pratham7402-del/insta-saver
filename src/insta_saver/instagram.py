"""Meta's official Instagram API, for your own professional account.

Reads your posts, their numbers and their comments. The only thing that can change anything is `reply`, which the MCP
server never calls: it is used by `insta-saver replies` and the dashboard, where a person approves each one.
"""

from __future__ import annotations

import errno
import http.client
import json
import os
import re
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request

from .store import Store, home

API = "https://graph.instagram.com/v27.0"
METRICS = "views,reach,saved,shares,likes,comments"
REEL_METRICS = METRICS + ",ig_reels_avg_watch_time,reels_skip_rate"
MAX_PAGES = 10  # of 50 comments
NO_WAY_THERE = {errno.ECONNREFUSED, errno.ENETUNREACH, errno.EHOSTUNREACH, errno.ENETDOWN, errno.EHOSTDOWN}


class InstagramError(ValueError):
    pass


class NotSent(InstagramError):
    """Instagram refused the request or never received it, so it is safe to try again."""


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


def _call(path: str, method: str = "GET", token: str = "", **params: str | int) -> dict:
    token = token or _token()
    data = urllib.parse.urlencode(params)
    request = urllib.request.Request(
        f"{API}/{path}" + (f"?{data}" if method == "GET" and data else ""),
        data=data.encode() if method == "POST" else None,
        headers={"Authorization": f"Bearer {token}"},
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            answer = json.load(response)
            if not isinstance(answer, dict):
                raise ValueError
            return answer
    except urllib.error.HTTPError as error:
        try:
            told = json.load(error)["error"]
            detail, code = told["message"], told.get("code")
        except (ValueError, KeyError, TypeError, AttributeError, OSError, http.client.HTTPException):
            detail, code = error.reason, None
        text = f"Instagram said: {str(detail).replace(token, '***').rstrip('.')}."
        if code == 190:
            text += " Tokens last 60 days: run `insta-saver connect` with a new one."
        refused = 400 <= error.code < 500 and error.code != 408
        raise (NotSent if refused else InstagramError)(text) from None
    except (OSError, ValueError, http.client.HTTPException) as error:
        cause = getattr(error, "reason", error)
        never_left = isinstance(cause, socket.gaierror | ssl.SSLCertVerificationError) or (
            isinstance(cause, OSError) and cause.errno in NO_WAY_THERE
        )
        text = f"Instagram could not be reached ({type(cause).__name__})."
        raise (NotSent if never_left else InstagramError)(text) from None


def me(token: str = "") -> dict:
    data = _call("me", token=token, fields="user_id,username")
    return data["data"][0] if isinstance(data.get("data"), list) and data["data"] else data


def posts(limit: int) -> list[dict]:
    fields = "id,caption,permalink,timestamp,media_product_type,like_count,comments_count"
    return _call("me/media", fields=fields, limit=limit).get("data", [])


def numbers(media_id: str, reel: bool = False) -> dict[str, float]:
    found = {}
    for metric in _call(f"{_id(media_id)}/insights", metric=REEL_METRICS if reel else METRICS).get("data", []):
        values = metric.get("values") or [{}]
        found[metric["name"]] = values[0].get("value", metric.get("total_value", {}).get("value"))
    return found


def comments(media_id: str) -> tuple[list[dict], bool]:
    """The post's comments, and whether there are even more than were read."""
    fields = "id,text,username,timestamp,replies{username}"
    found: list[dict] = []
    after: dict[str, str] = {}
    for _ in range(MAX_PAGES):
        page = _call(f"{_id(media_id)}/comments", fields=fields, limit=50, **after)
        found += page.get("data", [])
        paging = page.get("paging") or {}
        cursor = (paging.get("cursors") or {}).get("after")
        if not paging.get("next") or not cursor:
            return found, False
        after = {"after": cursor}
    return found, True


def comment(comment_id: str) -> dict:
    return _call(_id(comment_id), fields="id,text,username")


def reply(comment_id: str, message: str) -> str:
    return _call(f"{_id(comment_id)}/replies", "POST", message=message).get("id", "")


def send_draft(store: Store, reply_id: int, text: str) -> None:
    """Send one approved draft. It is claimed first: if Instagram's answer is lost, it must not go out twice.

    It becomes a draft again only when it certainly was not sent. Otherwise the person looks at the post and says.
    """
    if not text.strip() or len(text) > 1000:
        raise ValueError("A reply needs between 1 and 1000 characters.")
    _token()  # not connected: say so while it is still a draft
    comment_id = store.claim(reply_id, text)
    try:
        sent_id = reply(comment_id, text)
    except NotSent:
        store.release(reply_id)
        raise
    store.mark(reply_id, "sent", text, sent_id)
