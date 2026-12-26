#!/usr/bin/env python3
"""Rebuild derived parts of hallelujah's words sqlite database.

Changes applied in place (idempotent):
  * Builds `cedict_pinyin` from cedict.json (words newline-joined, capped at
    PINYIN_STORE_LIMIT) so runtime does not load cedict.json into memory.
  * Builds `fuzzy_soundex_words` from fuzzy_soundex_encoded_words.json (words
    newline-joined per FuzzySoundex code) so runtime does not load it either.
  * Drops redundant `idx_word` (word is PRIMARY KEY with its own autoindex).
  * VACUUMs, enforces `journal_mode = DELETE` and sets `PRAGMA user_version`.

Usage: python3 dictionary/build-sqlite.py [--db PATH] [--cedict PATH] [--soundex PATH]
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
DEFAULT_SOUNDEX = HERE / "fuzzy_soundex_encoded_words.json"

SCHEMA_VERSION = 4
PINYIN_STORE_LIMIT = 10


def _load_cedict_rows(path: Path):
    with open(path, encoding="utf-8") as f:
        cedict = json.load(f)
    rows = []
    for pinyin, words in cedict.items():
        picked = [w for w in words[:PINYIN_STORE_LIMIT] if isinstance(w, str) and w]
        if any("\n" in w for w in picked):
            raise ValueError(f"newline in pinyin entry {pinyin!r} breaks delimiter")
        if picked:
            rows.append((pinyin, "\n".join(picked)))
    return rows


def _load_soundex_rows(path: Path):
    with open(path, encoding="utf-8") as f:
        buckets = json.load(f)
    rows = []
    for code, words in buckets.items():
        picked = [w for w in words if isinstance(w, str) and w]
        if any("\n" in w for w in picked):
            raise ValueError(f"newline in soundex entry {code!r} breaks delimiter")
        if picked:
            rows.append((str(code), "\n".join(picked)))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--cedict", type=Path, default=DEFAULT_CEDICT)
    parser.add_argument("--soundex", type=Path, default=DEFAULT_SOUNDEX)
    args = parser.parse_args()

    cedict_rows = _load_cedict_rows(args.cedict)
    soundex_rows = _load_soundex_rows(args.soundex)

    size_before = args.db.stat().st_size
    conn = sqlite3.connect(str(args.db))
    try:
        cur = conn.cursor()
        cur.execute("DROP TABLE IF EXISTS cedict_pinyin")
        cur.execute(
            "CREATE TABLE cedict_pinyin (pinyin TEXT PRIMARY KEY, words TEXT)"
        )
        cur.executemany("INSERT INTO cedict_pinyin VALUES (?, ?)", cedict_rows)
        cur.execute("DROP TABLE IF EXISTS fuzzy_soundex_words")
        cur.execute(
            "CREATE TABLE fuzzy_soundex_words (code TEXT PRIMARY KEY, words TEXT)"
        )
        cur.executemany("INSERT INTO fuzzy_soundex_words VALUES (?, ?)", soundex_rows)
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
    print(
        f"cedict_pinyin rows: {len(cedict_rows)} (capped at {PINYIN_STORE_LIMIT}); "
        f"fuzzy_soundex_words rows: {len(soundex_rows)}"
    )
    print(
        f"database: {args.db} ({size_before / 1048576:.2f} MB -> "
        f"{size_after / 1048576:.2f} MB, schema version {SCHEMA_VERSION}, journal={mode})"
    )


if __name__ == "__main__":
    main()
