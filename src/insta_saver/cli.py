"""The command line: run the server, connect Instagram, approve replies."""

from __future__ import annotations

import argparse
import atexit
import getpass
import os
import shutil
import sys
import tempfile
import threading
from pathlib import Path

from . import __version__, instagram
from .store import Store


def clean(text: str) -> str:
    """Drop control characters, so a comment cannot rewrite what the terminal shows."""
    return "".join(c if c.isprintable() else " " for c in text or "")


def connect() -> int:
    print("Paste an access token for your own Instagram professional account. It is not shown as you type.")
    print("Get one from your Meta app: Instagram > API setup with Instagram business login > Generate token.")
    token = getpass.getpass("Token: ").strip()
    if not token:
        print("Nothing was saved.")
        return 1
    name = instagram.me(token).get("username", "?")  # a token that does not work is not kept
    instagram.save_token(token)
    print(f"Connected to @{clean(name)}. The token is stored on this computer only. Connect again when it expires.")
    return 0


def replies() -> int:
    with Store() as store:
        for d in store.replies():
            if d["status"] != "sending":
                continue
            print(f"\nInstagram never confirmed this reply to @{clean(d['username'])}: {clean(d['draft'])}")
            seen = input("  Look at the post. Is it there? [y]es, [n]o, [l]ater: ").strip().lower()
            if seen in {"y", "n"}:
                try:
                    store.resolve(d["id"], seen == "y")
                except ValueError as error:
                    print(f"  {error}")
        drafts = store.drafts()
        if not drafts:
            print("No replies are waiting.")
            return 0
        for n, d in enumerate(drafts, 1):
            text = d["draft"]
            print(f"\n[{n} of {len(drafts)}] @{clean(d['username'])}: {clean(d['comment'])}")
            while True:
                print(f"  Reply: {clean(text)}")
                choice = input("  [s]end, [e]dit, [d]iscard, [l]ater, [q]uit: ").strip().lower()
                if choice == "e":
                    text = input("  New reply: ").strip() or text
                    continue
                if choice in {"s", "d", "l", "q"}:
                    break
            if choice == "q":
                break
            if choice == "d":
                store.discard(d["id"])
            if choice == "s":
                try:
                    instagram.send_draft(store, d["id"], text)
                except instagram.NotSent as error:
                    print(f"  Not sent, and still a draft: {error}", file=sys.stderr)
                    continue
                except instagram.InstagramError as error:
                    print(f"  Not confirmed: {error} Check the post before trying again.", file=sys.stderr)
                    continue
                print("  Sent.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="insta-saver", description="Search what your saved reels taught you.")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("serve", help="run the MCP server (the default)")
    commands.add_parser("connect", help="connect your own Instagram professional account")
    commands.add_parser("replies", help="approve, edit or discard drafted replies")
    board = commands.add_parser("dashboard", help="open your numbers and drafted replies in the browser")
    board.add_argument("--sample", action="store_true", help="show made-up numbers, to see what it looks like")
    options = parser.parse_args(argv)
    command = options.command or "serve"
    if command == "serve":
        from .server import server

        server.run()
        return 0
    if command == "dashboard":
        from . import dashboard, sample

        if options.sample:
            place = tempfile.mkdtemp(prefix="insta-saver-sample-")
            atexit.register(shutil.rmtree, place, True)
            os.environ.update(INSTA_SAVER_HOME=place, INSTA_SAVER_VIDEOS=place, INSTA_SAVER_SAMPLE="1")
            sample.fill(Path(place) / "library.db")
        address = dashboard.start()
        print(f"Your dashboard: {address}\nOnly this computer can open it. Press Ctrl-C to close it.", flush=True)
        dashboard.show(address)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            print()
        return 0
    if not sys.stdin.isatty():
        print(f"`insta-saver {command}` needs a person at a terminal.", file=sys.stderr)
        return 2
    try:
        return connect() if command == "connect" else replies()
    except (ValueError, OSError) as error:
        print(error, file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print()
        return 1
