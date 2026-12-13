"""content.topic_rotation: each group takes one turn per round (regression 2026-12-13)."""

from __future__ import annotations

from ghostcash.config.schema import Config
from ghostcash.content.duplicates import (
    rotation_add,
    rotation_blocks,
    rotation_groups_in,
    rotation_used,
)
from ghostcash.content.generation import select_candidate_topics
from ghostcash.content.topics import _build_prompt, generate_topics
from tests.test_topic_repeats import _candidate, _FakeAI, _made, _raw

GROUPS = [["Aries", "Emperor"], ["Gemini", "Lovers"], ["Pisces", "Moon"]]


def test_group_needs_every_word():
    assert rotation_groups_in("Aries and The Emperor card: the ram", GROUPS) == {0}
    assert rotation_groups_in("Why Aries is a fire sign", GROUPS) == set()
    assert rotation_groups_in("The Moon card and Pisces dreams", GROUPS) == {2}


def test_whole_words_only():
    assert rotation_groups_in("Ariesque emperors", GROUPS) == set()


def test_used_groups_block_until_round_ends():
    made = ["Gemini and The Lovers card", "Aries and The Emperor card"]  # newest first
    used = rotation_used(made, GROUPS)
    assert used == {0, 1}
    assert rotation_blocks("Aries and the Emperor: its history", used, GROUPS)
    assert not rotation_blocks("Pisces and The Moon card", used, GROUPS)
    assert not rotation_blocks("Rose quartz in Roman times", used, GROUPS)


def test_new_round_after_every_group_had_a_turn():
    used = rotation_add("Pisces and The Moon card", {0, 1}, GROUPS)
    assert used == set()
    # In history: the newest topics after a full round form the new round.
    made = [
        "Aries and The Emperor again",
        "Pisces and The Moon",
        "Gemini and The Lovers",
        "Aries and The Emperor",
    ]
    assert rotation_used(made, GROUPS) == {0}


def test_no_groups_means_no_rotation():
    assert rotation_used(["Aries and The Emperor"], []) == set()
    assert not rotation_blocks("Aries and The Emperor", set(), [])


def test_prompt_lists_waiting_groups():
    prompt = _build_prompt(["ZODIAC"], 5, {}, rotation_waiting=["Pisces and Moon"])
    assert "Pisces and Moon" in prompt
    assert "still have a turn" not in _build_prompt(["ZODIAC"], 5, {})


def test_selection_skips_used_pair_but_keeps_it(migrated_conn):
    _made(migrated_conn, "Aries and The Emperor card: the ram")
    _candidate(migrated_conn, "Aries and the Emperor: its imagery", 0.99)
    _candidate(migrated_conn, "Pisces and The Moon card", 0.5)
    picked = [t.topic for t in select_candidate_topics(migrated_conn, 2, GROUPS)]
    assert picked == ["Pisces and The Moon card"]
    status = migrated_conn.execute(
        "SELECT status FROM topics WHERE topic LIKE 'Aries%'"
    ).fetchone()[0]
    assert status == "CANDIDATE"  # waits for the next round, not thrown away


def test_generation_drops_used_pair_and_tells_ai_what_is_waiting(migrated_conn):
    _made(migrated_conn, "Gemini and The Lovers card: beyond romance")
    config = Config()
    config.content.topic_rotation = GROUPS
    ai = _FakeAI([_raw("Gemini and The Lovers: alchemical roots"),
                  _raw("Aries and The Emperor: the ram's throne"),
                  _raw("Aries and The Emperor card in Marseille decks")])
    got = [t.topic for t in generate_topics(ai, migrated_conn, config, count=3)]
    assert got == ["Aries and The Emperor: the ram's throne"]
    assert "Aries and Emperor" in ai.prompt and "Gemini and Lovers;" not in ai.prompt


def test_aetherians_config_rotates_all_twelve_signs():
    from ghostcash.config.loader import load_config

    cfg = load_config("config/brands/aetherians.yaml", load_env_file=False)
    groups = cfg.content.topic_rotation
    assert len(groups) == 12 and all(len(g) == 2 for g in groups)
    assert rotation_groups_in("Scorpio and the Death card", groups) == {7}
