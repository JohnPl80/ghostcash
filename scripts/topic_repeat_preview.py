"""Read-only: list pairs of topics already made that the repeat check now calls
the same idea. Used to check the rule against real data before it matters.

Usage: python scripts/topic_repeat_preview.py data/ghostcash.db [more.db ...]
"""

from __future__ import annotations

import sqlite3
import sys

from ghostcash.content.duplicates import is_similar_topic


def main(paths: list[str]) -> None:
    for path in paths:
        try:
            conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
            rows = conn.execute(
                "SELECT id, topic FROM content WHERE topic IS NOT NULL AND topic != '' "
                "ORDER BY id DESC LIMIT 300"
            ).fetchall()
        except sqlite3.Error as exc:
            print(f"{path}: cannot read ({exc})")
            continue
        pairs = [
            (a, b)
            for i, a in enumerate(rows)
            for b in rows[i + 1 :]
            if is_similar_topic(a[1], b[1])
        ]
        print(f"{path}: {len(rows)} topics, {len(pairs)} pair(s) count as the same idea")
        for (ia, ta), (ib, tb) in pairs:
            print(f"  #{ib} {tb[:70]}\n  #{ia} {ta[:70]}\n")


if __name__ == "__main__":
    main(sys.argv[1:])
