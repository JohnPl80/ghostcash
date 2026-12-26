"""Remakes of proven winners (optimization/remakes.py, owner's decision 2026-12-26)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from ghostcash.config.schema import Config
from ghostcash.content.generation import _build_prompt, select_candidate_topics
from ghostcash.models.topic import Topic
from ghostcash.optimization.remakes import queue_remakes

NOW = datetime(2026, 12, 27, 3, 0, tzinfo=UTC)


def _video(conn, topic: str, views: dict[str, int]) -> int:
    cursor = conn.execute(
        "INSERT INTO content (topic, category, title, script, content_type, status) "
        "VALUES (?, 'ZODIAC', ?, 'x', 'SHORT', 'PUBLISHED')",
        (topic, topic),
    )
    content_id = cursor.lastrowid
    for platform, count in views.items():
        row = conn.execute("SELECT id FROM platforms WHERE name = ?", (platform,)).fetchone()
        platform_id = (
            row[0]
            if row
            else conn.execute(
                "INSERT INTO platforms (name, buffer_channel_id) VALUES (?, ?)",
                (platform, platform),
            ).lastrowid
        )
        conn.execute(
            "INSERT INTO content_performance (content_id, platform_id, views) VALUES (?, ?, ?)",
            (content_id, platform_id, count),
        )
    conn.commit()
    return content_id


def _seed(conn):
    eagle = _video(
        conn,
        "Why Scorpio was originally represented by an eagle",
        {"INSTAGRAM": 1493, "YOUTUBE": 21},
    )
    _video(
        conn,
        "Why Scorpio's ancient symbol was actually an eagle",
        {"INSTAGRAM": 624, "YOUTUBE": 41},
    )
    aries = _video(
        conn, "Aries and The Emperor card: the fiery ram", {"INSTAGRAM": 585, "YOUTUBE": 194}
    )
    sound = _video(
        conn, "Using Solfeggio frequencies in old chant", {"INSTAGRAM": 182, "YOUTUBE": 431}
    )
    _video(conn, "Moonstone in Roman times", {"INSTAGRAM": 90, "YOUTUBE": 10})  # under 300
    return eagle, aries, sound


def test_queues_top_videos_once_per_idea(migrated_conn):
    eagle, aries, sound = _seed(migrated_conn)
    queued = queue_remakes(migrated_conn, Config(), now=NOW)
    # The second Scorpio eagle video shares the idea of the first: skipped.
    assert [q.content_id for q in queued] == [eagle, aries, sound]
    rows = migrated_conn.execute(
        "SELECT remake_of, status, overall_score FROM topics ORDER BY id"
    ).fetchall()
    assert [r["remake_of"] for r in rows] == [eagle, aries, sound]
    assert all(r["status"] == "CANDIDATE" and r["overall_score"] > 1.0 for r in rows)


def test_waits_for_the_interval_and_skips_recent_remakes(migrated_conn):
    _seed(migrated_conn)
    assert len(queue_remakes(migrated_conn, Config(), now=NOW)) == 3
    assert queue_remakes(migrated_conn, Config(), now=NOW + timedelta(days=13)) == []
    # Two weeks later the same three ideas were remade too recently.
    again = queue_remakes(migrated_conn, Config(), now=NOW + timedelta(days=14))
    assert again == []


def test_off_when_count_is_zero(migrated_conn):
    _seed(migrated_conn)
    config = Config()
    config.optimization.remake_count = 0
    assert queue_remakes(migrated_conn, config, now=NOW) == []


def test_remake_passes_repeat_and_rotation_checks(migrated_conn):
    eagle, aries, _ = _seed(migrated_conn)
    queue_remakes(migrated_conn, Config(), now=NOW)
    groups = [["Aries", "Emperor"]]
    picked = select_candidate_topics(migrated_conn, 3, groups)
    assert [t.remake_of for t in picked][:2] == [eagle, aries]
    statuses = {r["status"] for r in migrated_conn.execute("SELECT status FROM topics").fetchall()}
    assert statuses == {"CANDIDATE"}  # nothing retired as a repeat


def test_prompt_asks_for_new_words_only_for_remakes():
    remake = Topic(topic="Why Scorpio was an eagle", category="ZODIAC", remake_of=7)
    plain = Topic(topic="Why Scorpio was an eagle", category="ZODIAC")
    assert "completely new words" in _build_prompt(remake, 80, None, None)
    assert "completely new words" not in _build_prompt(plain, 80, None, None)
