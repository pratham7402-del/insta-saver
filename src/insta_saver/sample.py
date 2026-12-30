"""Made-up numbers, so people can see the dashboard before they have a library. The page says they are a sample."""

from __future__ import annotations

import random
import time
from pathlib import Path

from .store import Store

SKILLS = [
    ("Show the result in the first second", "hooks"),
    ("Say the price before the product", "pricing"),
    ("Cut on the movement, not after it", "editing"),
    ("Ask one question people can answer in a word", "comments"),
    ("Put the caption where the thumb is not", "captions"),
    ("End where the video began, so it loops", "storytelling"),
]


def fill(path: Path) -> None:
    pick = random.Random(7)
    now = int(time.time())
    with Store(path) as store:
        for ago in range(800):
            busy = 1 - ago / 900
            for n in range(int(pick.random() * 5 * busy)):
                reel, when = f"sample{ago}_{n}", now - ago * 86400 - n * 60
                store.watched(reel, f"/sample/Sample reel {800 - ago}-{n + 1}.mp4", 30, [])
                skills = sorted(SKILLS, key=lambda s: SKILLS.index(s) + pick.random() * 8)[: pick.randint(1, 4)]
                store.add_lessons(
                    reel, "Sample", [{"lesson": s, "evidence": "Sample", "at": 1, "topic": t} for s, t in skills]
                )
                store.db.execute("UPDATE reels SET watched_at = ? WHERE id = ?", (when, reel))
                store.db.execute("UPDATE lessons SET created_at = ? WHERE reel_id = ?", (when, reel))
            for n in range(int(pick.random() * 4 * busy)):
                draft = store.add_draft(
                    f"{ago}-{n}", "sample_viewer", "How did you do this?", "The steps are in the caption."
                )
                if ago > 1 or n:
                    store.mark(draft, "sent" if pick.random() < 0.8 else "discarded", "The steps are in the caption.")
                when = now - ago * 86400
                store.db.execute("UPDATE replies SET created_at = ?, handled_at = ? WHERE id = ?", (when, when, draft))
        store.db.commit()
