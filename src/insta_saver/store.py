"""The library: saved reels, the lessons taken from them, and reply drafts. One SQLite file on this computer."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import time
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS reels (
    id TEXT PRIMARY KEY, url TEXT, author TEXT, saved_at INTEGER, file TEXT, seconds REAL,
    transcript TEXT, watched_at INTEGER, summary TEXT
);
CREATE TABLE IF NOT EXISTS lessons (
    id INTEGER PRIMARY KEY, reel_id TEXT NOT NULL REFERENCES reels(id), at REAL, lesson TEXT NOT NULL,
    evidence TEXT NOT NULL, topic TEXT NOT NULL, created_at INTEGER NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS lesson_words USING fts5(lesson, evidence, topic, tokenize='porter unicode61');
CREATE TABLE IF NOT EXISTS replies (
    id INTEGER PRIMARY KEY, comment_id TEXT NOT NULL UNIQUE, username TEXT, comment TEXT, draft TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft', created_at INTEGER NOT NULL, sent_id TEXT, handled_at INTEGER
);
CREATE TABLE IF NOT EXISTS files (path TEXT PRIMARY KEY, reel_id TEXT, changed REAL, problem TEXT);
"""
COMMON = set(
    "a an and are for from how in is it my of on or that the this to what when which with do i should me".split()
)


def home() -> Path:
    path = Path(os.environ.get("INSTA_SAVER_HOME") or Path.home() / ".insta-saver").expanduser()
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


class Store:
    def __init__(self, path: Path | None = None):
        self.db = sqlite3.connect(path or home() / "library.db", timeout=20)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        if "handled_at" not in {c["name"] for c in self._all("PRAGMA table_info(replies)")}:
            self.db.execute("ALTER TABLE replies ADD COLUMN handled_at INTEGER")  # libraries made before the dashboard

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *_: object) -> None:
        self.db.close()

    def _all(self, sql: str, *args: Any) -> list[dict]:
        return [dict(row) for row in self.db.execute(sql, args)]

    # Reels

    def add_reels(self, reels: list[dict]) -> int:
        with self.db:
            before = self.db.total_changes
            self.db.executemany(
                "INSERT OR IGNORE INTO reels (id, url, author, saved_at) VALUES (:id, :url, :author, :saved_at)", reels
            )
            return self.db.total_changes - before

    def reel(self, reel_id: str) -> dict:
        found = self._all("SELECT * FROM reels WHERE id = ?", reel_id)
        if not found:
            raise ValueError(f"No reel {reel_id!r} in the library.")
        return found[0]

    def watched(self, reel_id: str, file: str, seconds: float, transcript: list[dict]) -> None:
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO reels (id) VALUES (?)", (reel_id,))
            self.db.execute(
                "UPDATE reels SET file = ?, seconds = ?, transcript = ?, watched_at = ? WHERE id = ?",
                (file, seconds, json.dumps(transcript), int(time.time()), reel_id),
            )
            # Two copies of one video are one reel, so remember every file and not just the last.
            self.db.execute("INSERT OR REPLACE INTO files (path, reel_id) VALUES (?, ?)", (file, reel_id))

    def unreadable(self, file: str, changed: float, problem: str) -> None:
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO files (path, changed, problem) VALUES (?, ?, ?)", (file, changed, problem)
            )

    def files(self) -> dict[str, dict]:
        """Every video file already dealt with. One that could not be read is worth another try once it changes."""
        old = {r["file"]: {"problem": None} for r in self._all("SELECT file FROM reels WHERE file IS NOT NULL")}
        return old | {r["path"]: r for r in self._all("SELECT * FROM files")}

    def named_in(self, text: str) -> str | None:
        """The saved reel whose id is part of a file name."""
        found = self._all(
            "SELECT id FROM reels WHERE length(id) >= 11 AND url IS NOT NULL AND instr(?, id) ORDER BY length(id) DESC",
            text,
        )
        return found[0]["id"] if found else None

    def unwatched(self, limit: int) -> list[dict]:
        return self._all(
            "SELECT id, url, author, saved_at FROM reels WHERE watched_at IS NULL ORDER BY saved_at DESC LIMIT ?", limit
        )

    def counts(self) -> dict[str, int]:
        return self._all(
            "SELECT (SELECT count(*) FROM reels) AS reels, (SELECT count(watched_at) FROM reels) AS watched, "
            "(SELECT count(DISTINCT reel_id) FROM lessons) AS with_lessons, (SELECT count(*) FROM lessons) AS lessons, "
            "(SELECT count(*) FROM replies WHERE status = 'draft') AS reply_drafts"
        )[0]

    # Lessons

    def add_lessons(self, reel_id: str, summary: str, lessons: list[dict]) -> int:
        """Replace what was learned from one reel."""
        if self.reel(reel_id)["watched_at"] is None:
            raise ValueError("Watch this reel before saving lessons from it.")
        seconds = self.reel(reel_id)["seconds"] or 0
        for lesson in lessons:
            if not lesson["lesson"].strip() or not lesson["evidence"].strip():
                raise ValueError("Each lesson needs evidence: what was said or shown.")
            if not 0 <= lesson["at"] <= seconds + 1:
                raise ValueError(f"{lesson['at']} s is outside this reel, which lasts {seconds:.0f} s.")
        with self.db:
            self.db.execute(
                "DELETE FROM lesson_words WHERE rowid IN (SELECT id FROM lessons WHERE reel_id = ?)", (reel_id,)
            )
            self.db.execute("DELETE FROM lessons WHERE reel_id = ?", (reel_id,))
            self.db.execute("UPDATE reels SET summary = ? WHERE id = ?", (summary, reel_id))
            for lesson in lessons:
                row = self.db.execute(
                    "INSERT INTO lessons (reel_id, at, lesson, evidence, topic, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (reel_id, lesson["at"], lesson["lesson"], lesson["evidence"], lesson["topic"], int(time.time())),
                )
                self.db.execute(
                    "INSERT INTO lesson_words (rowid, lesson, evidence, topic) VALUES (?, ?, ?, ?)",
                    (row.lastrowid, lesson["lesson"], lesson["evidence"], lesson["topic"]),
                )
        return len(lessons)

    def search(self, question: str, limit: int) -> list[dict]:
        words = [w for w in re.findall(r"\w+", question.lower()) if w not in COMMON]
        if not words:
            return []
        match = " OR ".join(f'"{w}"*' for w in words)
        return self._all(
            "SELECT l.lesson, l.evidence, l.topic, l.at, r.id AS reel_id, r.author, r.url, r.file "
            "FROM lesson_words JOIN lessons l ON l.id = lesson_words.rowid JOIN reels r ON r.id = l.reel_id "
            "WHERE lesson_words MATCH ? ORDER BY bm25(lesson_words) LIMIT ?",
            match,
            limit,
        )

    def topics(self) -> list[dict]:
        return self._all(
            "SELECT topic, count(*) AS lessons, count(DISTINCT reel_id) AS reels FROM lessons "
            "GROUP BY topic ORDER BY reels DESC, lessons DESC LIMIT 40"
        )

    def recent(self, hours: float) -> list[dict]:
        return self._all(
            "SELECT l.lesson, l.evidence, l.topic, l.at, r.id AS reel_id, r.author, r.url, r.summary FROM lessons l "
            "JOIN reels r ON r.id = l.reel_id WHERE l.created_at >= ? ORDER BY l.reel_id, l.at",
            int(time.time() - hours * 3600),
        )

    def watched_reels(self) -> list[dict]:
        """Every watched reel with its lessons, newest first."""
        reels = self._all(
            "SELECT id, url, author, saved_at, file, seconds, watched_at, summary FROM reels "
            "WHERE watched_at IS NOT NULL ORDER BY watched_at DESC, id"
        )
        lessons: dict[str, list[dict]] = {}
        for lesson in self._all("SELECT id, reel_id, at, lesson, evidence, topic, created_at FROM lessons ORDER BY at"):
            lessons.setdefault(lesson.pop("reel_id"), []).append(lesson)
        return [{**reel, "lessons": lessons.get(reel["id"], [])} for reel in reels]

    # Replies

    def add_draft(self, comment_id: str, username: str, comment: str, draft: str) -> int:
        with self.db:
            old = self._all("SELECT id, status FROM replies WHERE comment_id = ?", comment_id)
            if old and old[0]["status"] != "draft":
                raise ValueError(f"This comment was already handled ({old[0]['status']}).")
            self.db.execute(
                "INSERT INTO replies (comment_id, username, comment, draft, created_at) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT (comment_id) DO UPDATE SET draft = excluded.draft",
                (comment_id, username, comment, draft, int(time.time())),
            )
        return self._all("SELECT id FROM replies WHERE comment_id = ?", comment_id)[0]["id"]

    def drafts(self) -> list[dict]:
        return self._all("SELECT * FROM replies WHERE status = 'draft' ORDER BY id")

    def replies(self) -> list[dict]:
        return self._all("SELECT * FROM replies ORDER BY id DESC")

    def claim(self, reply_id: int, text: str) -> str:
        """Take a draft for sending, once. Returns the comment it answers."""
        with self.db:
            taken = self.db.execute(
                "UPDATE replies SET status = 'sending', draft = ?, handled_at = ? WHERE id = ? AND status = 'draft'",
                (text, int(time.time()), reply_id),
            ).rowcount
        if not taken:
            raise ValueError("This reply was already handled.")
        return self._all("SELECT comment_id FROM replies WHERE id = ?", reply_id)[0]["comment_id"]

    def release(self, reply_id: int) -> None:
        """Make a claimed reply a draft again."""
        with self.db:
            self.db.execute(
                "UPDATE replies SET status = 'draft', handled_at = NULL WHERE id = ? AND status = 'sending'",
                (reply_id,),
            )

    def resolve(self, reply_id: int, sent: bool) -> None:
        """The person looked at the post and says whether an unconfirmed reply is there."""
        found = self._all("SELECT status, handled_at FROM replies WHERE id = ?", reply_id)
        if not found or found[0]["status"] != "sending":
            raise ValueError("This reply was already handled.")
        if time.time() - (found[0]["handled_at"] or 0) < 60:
            raise ValueError("It may still be on its way. Look at the post again in a minute.")
        if not sent:
            self.release(reply_id)
            return
        with self.db:
            self.db.execute("UPDATE replies SET status = 'sent' WHERE id = ?", (reply_id,))

    def discard(self, reply_id: int) -> None:
        with self.db:
            done = self.db.execute(
                "UPDATE replies SET status = 'discarded' WHERE id = ? AND status IN ('draft', 'discarded')", (reply_id,)
            ).rowcount
        if not done:
            raise ValueError("This reply was already handled.")

    def handled(self) -> set[str]:
        return {r["comment_id"] for r in self._all("SELECT comment_id FROM replies")}

    def mark(self, reply_id: int, status: str, draft: str, sent_id: str | None = None) -> None:
        with self.db:
            self.db.execute(
                "UPDATE replies SET status = ?, draft = ?, sent_id = ?, handled_at = ? WHERE id = ?",
                (status, draft, sent_id, int(time.time()), reply_id),
            )
