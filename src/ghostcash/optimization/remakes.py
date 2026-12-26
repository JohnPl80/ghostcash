"""Remakes of proven winners (CLAUDE.md section 15: "allow controlled
variations of proven winners"; owner's decision 2026-12-26).

Every `optimization.remake_interval_days`, the `remake_count` most-viewed
videos (at least `remake_min_views` views, all platforms together) are
queued as new topic candidates that remake them. The topic keeps the
winner's idea; content generation is told to write it again in completely
new words (content/generation.py), and topic selection lets it past the
repeat and rotation checks. A video whose idea was remade within the last
two intervals is not picked again, and two picks never share one idea.

Evidence: Aetherians' Scorpio eagle idea, made three times in different
words, got 665, 653 and 1,514 views - the third its best video yet.

No AI call, no external request: database only. Idempotent: the last run
time is kept in `settings` (key `last_remake_at`).
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from ghostcash.config.schema import Config
from ghostcash.content.duplicates import is_similar_topic, topic_key_words

SETTING_KEY = "last_remake_at"


def _same_idea(a: str, b: str) -> bool:
    """Looser than the repeat check: two videos sharing two key words
    ("Scorpio" + "eagle") count as one idea, so one remake covers them."""
    return is_similar_topic(a, b) or len(topic_key_words(a) & topic_key_words(b)) >= 2


@dataclass
class QueuedRemake:
    topic_id: int
    content_id: int
    topic: str
    views: int


def _last_run(conn: sqlite3.Connection) -> datetime | None:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (SETTING_KEY,)).fetchone()
    if not row or not row[0]:
        return None
    try:
        value = datetime.fromisoformat(str(row[0]))
    except ValueError:
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def queue_remakes(
    conn: sqlite3.Connection, config: Config, now: datetime | None = None
) -> list[QueuedRemake]:
    """Queue this interval's remakes; returns what was queued ([] when not due)."""
    opt = config.optimization
    if opt.remake_count <= 0 or opt.remake_interval_days <= 0:
        return []
    now = now or datetime.now(UTC)
    last = _last_run(conn)
    if last is not None and now - last < timedelta(days=opt.remake_interval_days):
        return []

    since = (now - timedelta(days=2 * opt.remake_interval_days)).isoformat()
    recent_remakes = [
        str(r[0])
        for r in conn.execute(
            "SELECT topic FROM topics WHERE remake_of IS NOT NULL AND created_at >= ?",
            (since,),
        ).fetchall()
    ]
    rows = conn.execute(
        """
        SELECT c.id AS content_id, c.topic AS topic, c.category AS category,
               SUM(cp.views) AS views
        FROM content c
        JOIN content_performance cp ON cp.content_id = c.id
        WHERE c.topic IS NOT NULL AND c.topic != ''
        GROUP BY c.id
        HAVING SUM(cp.views) >= ?
        ORDER BY SUM(cp.views) DESC, c.id DESC
        """,
        (opt.remake_min_views,),
    ).fetchall()

    top_score = conn.execute(
        "SELECT MAX(overall_score) FROM topics WHERE status = 'CANDIDATE'"
    ).fetchone()[0]
    score = max(float(top_score or 0.0), 1.0) + 0.01

    queued: list[QueuedRemake] = []
    for row in rows:
        topic = str(row["topic"])
        if any(_same_idea(topic, t) for t in recent_remakes):
            continue
        if any(_same_idea(topic, q.topic) for q in queued):
            continue
        cursor = conn.execute(
            "INSERT INTO topics (topic, category, overall_score, status, remake_of) "
            "VALUES (?, ?, ?, 'CANDIDATE', ?)",
            (topic, row["category"], score, row["content_id"]),
        )
        queued.append(
            QueuedRemake(int(cursor.lastrowid), int(row["content_id"]), topic, int(row["views"]))
        )
        if len(queued) >= opt.remake_count:
            break

    conn.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value, "
        "updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')",
        (SETTING_KEY, now.isoformat()),
    )
    conn.commit()
    return queued
