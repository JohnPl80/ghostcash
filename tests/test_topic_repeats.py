"""Topics already made into videos are not proposed or selected again.

Regression (2026-12-06): Aetherians made "The toxic truth about cleaning
your crystals in tap water" twice; YouTube gave the second copy 0 views.
"""

from ghostcash.config.schema import Config
from ghostcash.content.duplicates import is_similar_topic
from ghostcash.content.generation import select_candidate_topics
from ghostcash.content.topics import _build_prompt, generate_topics


def _made(conn, topic):
    conn.execute(
        "INSERT INTO content (topic, category, title, script, content_type, status) "
        "VALUES (?, 'CRYSTALS', ?, 'x', 'SHORT', 'PUBLISHED')",
        (topic, topic),
    )
    conn.commit()


def _candidate(conn, topic, score):
    conn.execute(
        "INSERT INTO topics (topic, category, overall_score, status) "
        "VALUES (?, 'CRYSTALS', ?, 'CANDIDATE')",
        (topic, score),
    )
    conn.commit()


def test_similar_topic_detection():
    a = "The toxic truth about cleaning your crystals in tap water"
    assert is_similar_topic(a, "The toxic truth about cleaning crystals in tap water")
    assert is_similar_topic(a, a.upper() + "!")
    assert not is_similar_topic(a, "Why Scorpio's ancient symbol was actually an eagle")
    assert not is_similar_topic(a, "")
    # different ideas in the same series stay apart
    assert not is_similar_topic("Aries and The Emperor card: the ram's crown",
                                "Taurus and The Hierophant card: the bull's keys")
    assert not is_similar_topic("How to turn off Windows startup apps",
                                "How to turn off Windows notifications")


def test_selection_skips_topics_already_made(migrated_conn):
    _made(migrated_conn, "The toxic truth about cleaning your crystals in tap water")
    _candidate(migrated_conn, "The toxic truth about cleaning crystals in tap water", 0.9)
    _candidate(migrated_conn, "Why lapis lazuli was royal currency", 0.5)
    picked = [t.topic for t in select_candidate_topics(migrated_conn, 1)]
    assert picked == ["Why lapis lazuli was royal currency"]
    status = migrated_conn.execute(
        "SELECT status FROM topics WHERE topic LIKE 'The toxic%'"
    ).fetchone()[0]
    assert status == "REJECTED"


def test_prompt_lists_topics_already_made():
    prompt = _build_prompt(["CRYSTALS"], 5, {}, "X", "", "", ["Tap water and crystals"])
    assert "Already made" in prompt and "Tap water and crystals" in prompt
    assert "Already made" not in _build_prompt(["CRYSTALS"], 5, {}, "X", "", "", [])


class _FakeAI:
    def __init__(self, topics):
        self.topics = topics
        self.prompt = ""

    def structured_generate(self, prompt, schema):
        self.prompt = prompt
        return {"topics": self.topics}


def _raw(topic):
    return {
        "topic": topic, "category": "AI", "hook": "h", "target_audience": "t",
        "freshness": "EVERGREEN", "evergreen_score": 0.5, "curiosity_score": 0.5,
        "shareability_score": 0.5, "commercial_score": 0.5, "audience_usefulness_score": 0.5,
        "production_cost_score": 0.5, "competition_score": 0.5,
    }


def test_generation_drops_repeats_of_made_topics_and_within_batch(migrated_conn):
    _made(migrated_conn, "How to turn off Windows startup apps")
    ai = _FakeAI([_raw("How to turn off Windows startup apps!"),
                  _raw("How to use Claude to summarise a PDF"),
                  _raw("How to use Claude to summarise a PDF file")])
    got = [t.topic for t in generate_topics(ai, migrated_conn, Config(), count=3)]
    assert got == ["How to use Claude to summarise a PDF"]
    assert "How to turn off Windows startup apps" in ai.prompt


def test_same_idea_in_different_words_is_a_repeat():
    # Regression 2026-12-16: made twice; YouTube gave the second 0 views.
    assert is_similar_topic(
        "Why Scorpio's ancient symbol was actually an eagle",
        "Why Scorpio's original symbol was an eagle and what it means for the sign",
    )


def test_different_ideas_on_one_subject_are_not_repeats():
    assert not is_similar_topic(
        "How to negotiate a higher salary using the bracket technique",
        "How to use ChatGPT voice mode to negotiate your salary with confidence",
    )
    assert not is_similar_topic(
        "Seneca on why busy people are actually wasting their lives",
        "Seneca on why being busy all day does not mean you have a purpose",
    )
    # Sign + card pairs take turns through content.topic_rotation instead.
    assert not is_similar_topic(
        "Aries and The Emperor card: what the fiery ram shares with the throne",
        "Aries and the Emperor card: the history of its imagery",
    )
