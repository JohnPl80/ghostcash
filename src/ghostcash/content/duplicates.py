"""Duplicate detection (CLAUDE.md section 15).

"Semantic-ish duplicate detection using a cheap local mechanism" is
implemented here as:

  1. An exact-match fingerprint: SHA-256 of the normalized script text,
     stored on `content.fingerprint`, for instant identical-text checks.
  2. Lexical similarity (difflib.SequenceMatcher) against a window of
     recent scripts, for near-duplicates that aren't byte-identical.

Be clear about what this does and doesn't catch: it's textual/lexical
similarity, not true semantic similarity. Two scripts saying the same
thing in very different words will NOT be flagged. That's a deliberate
trade-off for "cheap and local" (no embeddings, no external API calls,
no vector database) - CLAUDE.md sections 4 and 67 prefer boring and
free over sophisticated. If near-duplicates start slipping through in
practice, upgrading to embedding-based similarity is the natural next
step, at the cost of an API call (and $) per piece of content.
"""

from __future__ import annotations

import difflib
import hashlib
import re
import sqlite3

_NON_ALNUM = re.compile(r"[^a-z0-9\s]")
_WHITESPACE = re.compile(r"\s+")


def normalize_text(text: str) -> str:
    text = text.lower()
    text = _NON_ALNUM.sub(" ", text)
    text = _WHITESPACE.sub(" ", text).strip()
    return text


def compute_fingerprint(script: str) -> str:
    return hashlib.sha256(normalize_text(script).encode("utf-8")).hexdigest()


def find_near_duplicate(
    conn: sqlite3.Connection,
    script: str,
    similarity_threshold: float,
    exclude_content_id: int | None = None,
    window: int = 200,
) -> int | None:
    """Return the id of the most similar recent content row that meets
    or exceeds `similarity_threshold`, or None if no such row exists.

    Compares against the most recent `window` content rows with a
    non-empty script (recent winners are the ones most worth
    protecting against accidental re-generation).
    """
    normalized_new = normalize_text(script)
    if not normalized_new:
        return None

    rows = conn.execute(
        "SELECT id, script FROM content "
        "WHERE script IS NOT NULL AND script != '' AND id != COALESCE(?, -1) "
        "ORDER BY id DESC LIMIT ?",
        (exclude_content_id, window),
    ).fetchall()

    for row in rows:
        normalized_existing = normalize_text(row["script"])
        if not normalized_existing:
            continue
        ratio = difflib.SequenceMatcher(None, normalized_new, normalized_existing).ratio()
        if ratio >= similarity_threshold:
            return int(row["id"])

    return None


TOPIC_TEXT_THRESHOLD = 0.88  # character-level likeness
TOPIC_WORDS_THRESHOLD = 0.8  # share of shared words


def is_similar_topic(a: str, b: str) -> bool:
    """True when two topic lines say the same thing in near-identical words.

    Compares normalized text, and the share of shared words, so a reworded
    repeat ("...your crystals in tap water" / "...crystals in tap water") is
    caught while two different ideas on the same subject are not.
    """
    na, nb = normalize_text(a), normalize_text(b)
    if not na or not nb:
        return False
    if difflib.SequenceMatcher(None, na, nb).ratio() >= TOPIC_TEXT_THRESHOLD:
        return True
    wa, wb = set(na.split()), set(nb.split())
    if len(wa & wb) / len(wa | wb) >= TOPIC_WORDS_THRESHOLD:
        return True
    return same_key_words(a, b)


# Same idea, different wording (regression 2026-12-16: "Why Scorpio's ancient
# symbol was actually an eagle" was made again as "Why Scorpio's original
# symbol was an eagle and what it ..."; YouTube gave the repeat 0 views).
# Two topics repeat when they share at least TOPIC_KEY_MIN_SHARED key words and
# those make up at least TOPIC_KEY_SHARE of the shorter topic's key words.
TOPIC_KEY_MIN_SHARED = 3
TOPIC_KEY_SHARE = 0.75

_FILLER_WORDS = frozenset(
    """
    a an the and or but nor of to in on at by for from with without into onto over
    under about as is are was were be been being it its this that these those there
    here than then so if not no do does did done can could will would should may
    might must you your yours we our us they their them he his she her i me my
    who whom whose what which why how when where while
    actually really truly simply just very more most less least all any every each
    some many much few one two three four five first new old real true
    secret secrets hidden simple easy quick fast best better ultimate exact
    way ways thing things reason reasons truth fact facts trick tricks tip tips
    use using used make making makes get getting gets
    turn off set setting settings change stop enable disable
    """.split()
)


def _stem(word: str) -> str:
    if len(word) > 5 and word.endswith("ies"):  # stories -> story, not aries -> ary
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def topic_key_words(text: str) -> set[str]:
    """The words that carry a topic's idea: no filler, no 2-letter words, plurals folded."""
    words = normalize_text(text.replace("'s ", " ").replace("’s ", " ")).split()
    return {_stem(w) for w in words if len(w) > 2 and w not in _FILLER_WORDS}


def same_key_words(a: str, b: str) -> bool:
    ka, kb = topic_key_words(a), topic_key_words(b)
    shared = len(ka & kb)
    if shared < TOPIC_KEY_MIN_SHARED:
        return False
    return shared / min(len(ka), len(kb)) >= TOPIC_KEY_SHARE


def recent_made_topics(conn: sqlite3.Connection, window: int = 300) -> list[str]:
    """Topics already turned into videos, most recent first."""
    rows = conn.execute(
        "SELECT topic FROM content WHERE topic IS NOT NULL AND topic != '' "
        "ORDER BY id DESC LIMIT ?",
        (window,),
    ).fetchall()
    return [str(r["topic"]) for r in rows]


# ---------------------------------------------------------------------------
# Topic rotation (content.topic_rotation)
#
# A channel can list groups of words, e.g. [["Aries", "Emperor"], ...]. A topic
# that names every word of a group "uses" that group. Once a group has been
# used, no other topic using it is made until every group has had a turn; then
# a new round starts. Regression 2026-12-13: Aetherians made "Aries and The
# Emperor" and "Gemini and The Lovers" twice each while other signs waited.
# ---------------------------------------------------------------------------


def _has_word(text: str, word: str) -> bool:
    return re.search(rf"\b{re.escape(word.lower())}\b", text.lower()) is not None


def rotation_groups_in(text: str, groups: list[list[str]]) -> set[int]:
    """Indexes of the groups whose words all appear in `text` (whole words, any case)."""
    found: set[int] = set()
    for i, words in enumerate(groups):
        cleaned = [w for w in words if w and w.strip()]
        if cleaned and all(_has_word(text, w.strip()) for w in cleaned):
            found.add(i)
    return found


def rotation_used(made_topics: list[str], groups: list[list[str]]) -> set[int]:
    """Groups already used in the current round.

    `made_topics` is newest first; the rounds are replayed oldest first, a new
    round starting each time every group has had a turn.
    """
    used: set[int] = set()
    for text in reversed(made_topics):
        used = rotation_add(text, used, groups)
    return used


def rotation_blocks(topic: str, used: set[int], groups: list[list[str]]) -> bool:
    """True if `topic` uses a group that already had its turn this round."""
    return bool(rotation_groups_in(topic, groups) & used)


def rotation_add(topic: str, used: set[int], groups: list[list[str]]) -> set[int]:
    """`used` after `topic` is made; starts a new round once every group had a turn."""
    new = used | rotation_groups_in(topic, groups)
    return set() if groups and len(new) >= len(groups) else new
