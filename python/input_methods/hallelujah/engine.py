import json
import os
import sqlite3
import string
import threading
from collections import OrderedDict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import textdistance
from autocorrect import Speller
from loguru import logger
from pyphonetics import FuzzySoundex

MAX_CANDIDATES = 9
POOL_LIMIT = 50
PREFIX_LIMIT = 10
SPELL_LIMIT = 3
PINYIN_LIMIT = 3
PHONETIC_MIN_LEN = 4
MAX_DISPLAY_LEN = 50
CACHE_SIZE = 512
TRANSLATION_CACHE_SIZE = 4096
DB_FILENAME = "words_with_frequency_and_translation_and_ipa.sqlite3"


@dataclass(frozen=True)
class Candidate:
    commit_text: str
    display_text: str
    source: str = "word"


def default_substitutions_path() -> Path:
    home = os.environ.get("USERPROFILE") or os.environ.get("HOME") or str(Path.home())
    return Path(home) / "hallelujah.json"


def _substitution_values(value) -> List[str]:
    if isinstance(value, str):
        return [value] if value else []
    if isinstance(value, list):
        return [item for item in value if isinstance(item, str) and item]
    return []


class HallelujahEngine:
    def __init__(self, dict_dir=None, db_path=None, substitutions_path=None):
        base_dir = Path(__file__).resolve().parent
        self.dict_dir = Path(dict_dir) if dict_dir is not None else base_dir / "dict"
        self.db_path = (
            Path(db_path) if db_path is not None else self.dict_dir / DB_FILENAME
        )
        self.substitutions_path = (
            Path(substitutions_path)
            if substitutions_path is not None
            else default_substitutions_path()
        )
        self.show_ipa = True
        self.substitutions: Dict[str, List[str]] = {}
        self._substitutions_loaded = False
        self._substitutions_mtime_ns: Optional[int] = None
        self._db_connection: Optional[sqlite3.Connection] = None

        self.fuzzy_soundex = None
        self.spellchecker = None

        self._query_prefix_cached = lru_cache(maxsize=CACHE_SIZE)(self._query_prefix)
        self._suggest_cached = lru_cache(maxsize=CACHE_SIZE)(self._suggest)
        self._translation_memo: OrderedDict = OrderedDict()

        self.reload_substitutions(force=True)

        self._prefix_warm_results: Dict[str, List[str]] = {}
        self._warm_cancel = threading.Event()
        self._prefix_warm_done = threading.Event()
        self._warm_thread: Optional[threading.Thread] = None
        self._start_prefix_warmup()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

    def close(self):
        self._warm_cancel.set()
        thread = self._warm_thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=5)
        self._warm_thread = None
        if self._db_connection is not None:
            self._db_connection.close()
            self._db_connection = None
        self._query_prefix_cached.cache_clear()
        self._suggest_cached.cache_clear()
        self._translation_memo.clear()

    def _get_db(self) -> sqlite3.Connection:
        if self._db_connection is None:
            self._db_connection = self._connect_readonly(self.db_path)
        return self._db_connection

    @staticmethod
    def _connect_readonly(db_path: Path) -> sqlite3.Connection:
        uri = f"{Path(db_path).resolve().as_uri()}?mode=ro&immutable=1"
        return sqlite3.connect(uri, uri=True, check_same_thread=False)

    def _start_prefix_warmup(self):
        if self._warm_thread is not None:
            return
        self._warm_thread = threading.Thread(
            target=self._warm_prefixes_worker,
            name="hallelujah-prefix-warm",
            daemon=True,
        )
        self._warm_thread.start()

    def _warm_prefixes_worker(self):
        conn = None
        try:
            conn = self._connect_readonly(self.db_path)
            for ch in string.ascii_lowercase:
                if self._warm_cancel.is_set():
                    break
                self._prefix_warm_results[ch] = self._query_prefix_on(
                    conn, ch, POOL_LIMIT
                )
        except Exception as exc:
            logger.warning("Single-letter prefix warm-up failed: {}", exc)
        finally:
            if conn is not None:
                conn.close()
            self._prefix_warm_done.set()

    def _query_prefix(self, query: str, limit: int = PREFIX_LIMIT) -> List[str]:
        if not query or limit <= 0:
            return []
        warm = self._prefix_warm_results.get(query)
        if warm is not None and (
            len(warm) < POOL_LIMIT or len(warm) >= limit
        ):
            return list(warm[:limit])
        return self._query_prefix_on(self._get_db(), query, limit)

    @staticmethod
    def _query_prefix_on(
        conn: sqlite3.Connection, query: str, limit: int = PREFIX_LIMIT
    ) -> List[str]:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT word FROM words WHERE word >= ? AND word < ? "
            "ORDER BY frequency DESC, word ASC LIMIT ?",
            (query, query + "\uffff", limit),
        )
        return [row[0] for row in cursor.fetchall()]

    def _pinyin_words(self, query: str) -> List[str]:
        cursor = self._get_db().cursor()
        cursor.execute(
            "SELECT words FROM cedict_pinyin WHERE pinyin = ?", (query,)
        )
        row = cursor.fetchone()
        if not row or not row[0]:
            return []
        return row[0].split("\n")[:PINYIN_LIMIT]

    def _ensure_suggest_data(self):
        if self.spellchecker is not None:
            return
        fuzzy_soundex = FuzzySoundex()
        spellchecker = Speller()
        self.fuzzy_soundex = fuzzy_soundex
        self.spellchecker = spellchecker

    def _soundex_words(self, code: str) -> List[str]:
        cursor = self._get_db().cursor()
        cursor.execute(
            "SELECT words FROM fuzzy_soundex_words WHERE code = ?", (code,)
        )
        row = cursor.fetchone()
        return row[0].split("\n") if row and row[0] else []

    def _suggest(self, query: str) -> List[str]:
        if not query:
            return []
        self._ensure_suggest_data()
        alternatives = self.spellchecker.get_candidates(query)
        alternatives.sort(key=lambda item: item[0], reverse=True)
        spell_words = [word for _, word in alternatives]

        if len(query) < PHONETIC_MIN_LEN:
            return spell_words

        phonetic_words: List[str] = []
        try:
            encoded_key = self.fuzzy_soundex.phonetics(query)
            phonetic_words = self._soundex_words(encoded_key)
            phonetic_words.sort(
                key=lambda word: textdistance.damerau_levenshtein(query, word)
            )
        except Exception as exc:
            logger.warning("Phonetic suggestion failed for {!r}: {}", query, exc)

        pinyin_words = self._pinyin_words(query)
        return spell_words[:SPELL_LIMIT] + pinyin_words + phonetic_words

    def _lookup_translations(self, words: Tuple[str, ...]) -> Dict[str, Tuple[str, str]]:
        ordered = list(dict.fromkeys(words))
        if not ordered:
            return {}
        memo = self._translation_memo
        missing = [w for w in ordered if w not in memo]
        if missing:
            placeholders = ", ".join("?" * len(missing))
            cursor = self._get_db().cursor()
            cursor.execute(
                f"SELECT word, translation, ipa FROM words WHERE word IN ({placeholders})",
                missing,
            )
            found = {
                word: ((translation or "").replace("|", " "), ipa or "")
                for word, translation, ipa in cursor.fetchall()
            }
            for w in missing:
                memo[w] = found.get(w, ("", ""))
                while len(memo) > TRANSLATION_CACHE_SIZE:
                    memo.popitem(last=False)
        for w in ordered:
            memo.move_to_end(w)
        return {w: memo[w] for w in ordered}

    def reload_substitutions(self, force: bool = False) -> bool:
        try:
            mtime_ns = self.substitutions_path.stat().st_mtime_ns
        except OSError:
            mtime_ns = None

        if (
            not force
            and self._substitutions_loaded
            and mtime_ns == self._substitutions_mtime_ns
        ):
            return False

        if mtime_ns is None:
            changed = bool(self.substitutions)
            self.substitutions = {}
            self._substitutions_loaded = True
            self._substitutions_mtime_ns = None
            return changed

        try:
            with open(self.substitutions_path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if not isinstance(raw, dict):
                raise ValueError("expected a JSON object")
        except (ValueError, OSError) as exc:
            logger.warning(
                "Failed to load substitutions from {}: {}",
                self.substitutions_path,
                exc,
            )
            self._substitutions_loaded = True
            self._substitutions_mtime_ns = mtime_ns
            return False

        parsed = {}
        for key, value in raw.items():
            values = _substitution_values(value)
            if values:
                parsed[str(key).lower()] = values

        self.substitutions = parsed
        self._substitutions_loaded = True
        self._substitutions_mtime_ns = mtime_ns
        return True

    def candidates(
        self,
        prefix: str,
        show_ipa: Optional[bool] = None,
        limit: int = MAX_CANDIDATES,
    ) -> List[Candidate]:
        if not prefix or limit <= 0:
            return []
        pool_limit = limit
        if show_ipa is None:
            show_ipa = self.show_ipa

        query = prefix.lower()
        selected = []
        seen_commit = set()
        seen_words = set()

        def add_candidate(commit_text: str, source: str, db_word: Optional[str]):
            if (
                len(selected) >= pool_limit
                or not commit_text
                or commit_text in seen_commit
            ):
                return
            seen_commit.add(commit_text)
            selected.append((commit_text, source, db_word))

        def add_words(words):
            for word in words:
                if len(selected) >= pool_limit:
                    break
                if word in seen_words:
                    continue
                seen_words.add(word)
                if word.lower().startswith(query):
                    commit_text = prefix + word[len(query):]
                else:
                    commit_text = word
                add_candidate(commit_text, "word", word)

        for value in _substitution_values(self.substitutions.get(query)):
            if len(selected) >= pool_limit:
                break
            add_candidate(value, "substitution", None)

        add_candidate(prefix, "input", query)
        add_words(self._query_prefix_cached(query, pool_limit))
        if len(selected) < pool_limit:
            add_words(self._suggest_cached(query))

        lookup_words = tuple(
            db_word
            for _, source, db_word in selected
            if source != "substitution" and db_word
        )
        translations = self._lookup_translations(lookup_words) if show_ipa else {}

        results = []
        for commit_text, source, db_word in selected:
            if source == "substitution" or not show_ipa:
                display_text = commit_text
            else:
                translation, ipa = translations.get(db_word, ("", ""))
                parts = [commit_text]
                if ipa:
                    parts.append(f"[{ipa}]")
                if translation:
                    parts.append(translation)
                display_text = " ".join(parts)[:MAX_DISPLAY_LEN]
            results.append(Candidate(commit_text, display_text, source))

        return results
