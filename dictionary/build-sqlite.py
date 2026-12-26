#!/usr/bin/env python3
"""Rebuild derived parts of hallelujah's words sqlite database.

Changes applied in place (idempotent):
  * Builds `cedict_pinyin` from cedict.json so runtime does not load cedict.json
    into Python memory (words are newline-joined, capped at PINYIN_STORE_LIMIT).
  * Drops redundant `idx_word` (word is PRIMARY KEY with its own autoindex).
  * VACUUMs, enforces `journal_mode = DELETE` and sets `PRAGMA user_version`.

Usage: python3 dictionary/build-sqlite.py [--db PATH] [--cedict PATH]
"""

import argparse
import json
import sqlite3
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
DEFAULT_DB = (
    REPO_ROOT
    / "python"
    / "input_methods"
    / "hallelujah"
    / "dict"
    / "words_with_frequency_and_translation_and_ipa.sqlite3"
)
DEFAULT_CEDICT = HERE / "cedict.json"

SCHEMA_VERSION = 3
PINYIN_STORE_LIMIT = 10


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--cedict", type=Path, default=DEFAULT_CEDICT)
    args = parser.parse_args()

    with open(args.cedict, encoding="utf-8") as f:
        cedict = json.load(f)

    rows = []
    for pinyin, words in cedict.items():
        picked = [w for w in words[:PINYIN_STORE_LIMIT] if isinstance(w, str) and w]
        if any("\n" in w for w in picked):
            raise ValueError(f"newline in pinyin entry {pinyin!r} breaks delimiter")
        if picked:
            rows.append((pinyin, "\n".join(picked)))

    size_before = args.db.stat().st_size
    conn = sqlite3.connect(str(args.db))
    try:
        cur = conn.cursor()
        cur.execute("DROP TABLE IF EXISTS cedict_pinyin")
        cur.execute(
            "CREATE TABLE cedict_pinyin (pinyin TEXT PRIMARY KEY, words TEXT)"
        )
        cur.executemany("INSERT INTO cedict_pinyin VALUES (?, ?)", rows)
        cur.execute("DROP INDEX IF EXISTS idx_word")
        conn.commit()
        cur.execute("PRAGMA journal_mode = DELETE")
        cur.execute("PRAGMA user_version = %d" % SCHEMA_VERSION)
        conn.commit()
        cur.execute("VACUUM")
        conn.commit()
        cur.execute("PRAGMA journal_mode")
        mode = cur.fetchone()[0]
        assert mode == "delete", f"expected journal_mode=delete, got {mode}"
    finally:
        conn.close()

    size_after = args.db.stat().st_size
    print(f"cedict_pinyin rows: {len(rows)} (capped at {PINYIN_STORE_LIMIT})")
    print(
        f"database: {args.db} ({size_before / 1048576:.2f} MB -> "
        f"{size_after / 1048576:.2f} MB, schema version {SCHEMA_VERSION}, journal={mode})"
    )


if __name__ == "__main__":
    main()
