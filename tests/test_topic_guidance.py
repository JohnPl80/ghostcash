"""`content.topic_guidance`: per-channel rules added to the topic prompt.

Category labels never reach the AI (only the keys do), so this is how a
channel steers what topics get proposed - e.g. the search phrasings people
actually use on YouTube (2026-12-01 Trends research).
"""

from pathlib import Path

from ghostcash.config.loader import load_config
from ghostcash.content.topics import _build_prompt

ROOT = Path(__file__).resolve().parents[1]


def test_prompt_without_guidance_is_unchanged():
    base = _build_prompt(["AI"], 5, {}, "Shortcut Club", "")
    assert _build_prompt(["AI"], 5, {}, "Shortcut Club", "", "") == base
    assert "Channel guidance" not in base


def test_guidance_is_added_with_whitespace_collapsed():
    prompt = _build_prompt(["AI"], 5, {}, "X", "", "Favour   how-to\n tips.")
    assert "Channel guidance: Favour how-to tips." in prompt


def test_each_channel_config_has_topic_guidance():
    for path in ("config/config.example.yaml", "config/brands/aetherians.yaml",
                 "config/brands/oldwisdom.yaml"):
        config = load_config(ROOT / path, load_env_file=False)
        assert config.content.topic_guidance.strip(), path


def test_channel_guidance_matches_the_research():
    aeth = load_config(ROOT / "config/brands/aetherians.yaml", load_env_file=False)
    assert "tarot" in aeth.content.topic_guidance.lower()
    ow = load_config(ROOT / "config/brands/oldwisdom.yaml", load_env_file=False)
    assert "stoic" in ow.content.topic_guidance.lower()
    main = load_config(ROOT / "config/config.example.yaml", load_env_file=False)
    assert "how to use" in main.content.topic_guidance.lower()


def test_aetherians_has_a_tarot_category():
    text = (ROOT / "config/brands/aetherians_categories.yaml").read_text()
    assert "key: TAROT" in text
