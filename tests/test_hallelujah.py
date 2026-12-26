import json
import os
import shutil
import sqlite3
import string
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parent
PYTHON_DIR = REPO_ROOT / "python"
for _p in (str(PYTHON_DIR), str(TESTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import keycodes  # noqa: E402
import textdistance  # noqa: E402
from loguru import logger  # noqa: E402
from textService import COMMAND_LEFT_CLICK, KeyEvent  # noqa: E402

from input_methods.hallelujah import ime_hallelujah  # noqa: E402
from input_methods.hallelujah.ime_hallelujah import (  # noqa: E402
    PAGE_SIZE,
)
from input_methods.hallelujah.engine import (  # noqa: E402
    MAX_CANDIDATES,
    POOL_LIMIT,
    PREFIX_LIMIT,
    Candidate,
    HallelujahEngine,
)

from hallelujah_keys import (  # noqa: E402
    VK_BACK,
    VK_DOWN,
    VK_ESCAPE,
    VK_NEXT,
    VK_OEM_3,
    VK_PRIOR,
    VK_RETURN,
    VK_SPACE,
    VK_UP,
    build_key_msg,
)


def setUpModule():
    logger.remove()


class HallelujahEngineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = HallelujahEngine()

    @classmethod
    def tearDownClass(cls):
        cls.engine.close()

    def setUp(self):
        self.engine.show_ipa = True

    def use_substitutions_file(self, path):
        old_path = self.engine.substitutions_path
        self.engine.substitutions_path = Path(path)
        self.engine.reload_substitutions(force=True)

        def restore():
            self.engine.substitutions_path = old_path
            self.engine.reload_substitutions(force=True)

        self.addCleanup(restore)

    def test_dictionaries_lazy_suggest_data_and_sqlite_lookups(self):
        self.assertEqual(self.engine._pinyin_words("nihao")[0], "你好")
        self.assertIn("algorithm", self.engine._pinyin_words("suanfa"))
        self.assertFalse((self.engine.dict_dir / "cedict.json").exists())
        self.assertFalse(
            (self.engine.dict_dir / "fuzzy_soundex_encoded_words.json").exists()
        )

        with tempfile.TemporaryDirectory() as tmp:
            with HallelujahEngine(
                substitutions_path=Path(tmp) / "s.json"
            ) as eng:
                self.assertIsNone(eng.spellchecker)
                words = eng._suggest("kerrage")
                self.assertIsNotNone(eng.spellchecker)
                self.assertIn("courage", words)

    def test_soundex_table_full_integrity_and_missing_code(self):
        with open(
            REPO_ROOT / "dictionary" / "fuzzy_soundex_encoded_words.json",
            encoding="utf-8",
        ) as f:
            source = json.load(f)

        cursor = self.engine._get_db().cursor()
        rows = cursor.execute(
            "SELECT code, words FROM fuzzy_soundex_words"
        ).fetchall()
        db_map = {
            code: words.split("\n") if words else [] for code, words in rows
        }
        self.assertEqual(len(db_map), len(source))
        self.assertEqual(db_map, source)

        self.assertEqual(self.engine._soundex_words("__nonexistent__"), [])

        self.engine._ensure_suggest_data()
        spell_top3 = [
            w
            for _, w in sorted(
                self.engine.spellchecker.get_candidates("kerrage"),
                key=lambda item: item[0],
                reverse=True,
            )[:3]
        ]
        self.assertNotIn("courage", spell_top3)
        kerrage = [
            c.commit_text
            for c in self.engine.candidates("kerrage", limit=POOL_LIMIT)
        ]
        self.assertIn("courage", kerrage)

    def test_soundex_threshold_and_fixed_code_bucket_sort(self):
        self.engine._ensure_suggest_data()
        with mock.patch.object(
            self.engine,
            "_soundex_words",
            side_effect=AssertionError("soundex must not be queried for len < 4"),
        ), mock.patch.object(
            self.engine,
            "_pinyin_words",
            side_effect=AssertionError("pinyin must not be queried for len < 4"),
        ):
            short_words = self.engine._suggest("hel")
            self.assertTrue(short_words)

        with tempfile.TemporaryDirectory() as tmp:
            with HallelujahEngine(
                substitutions_path=Path(tmp) / "s.json"
            ) as eng:
                eng._ensure_suggest_data()
                with mock.patch.object(
                    eng.fuzzy_soundex, "phonetics", return_value="D513"
                ), mock.patch.object(
                    eng, "_soundex_words", wraps=eng._soundex_words
                ) as soundex_spy, mock.patch.object(
                    eng.spellchecker, "get_candidates", return_value=[]
                ), mock.patch.object(eng, "_pinyin_words", return_value=[]):
                    query = "dumpxyz"
                    got = eng._suggest(query)
                    soundex_spy.assert_called_once_with("D513")

                bucket = eng._soundex_words("D513")
                expected = sorted(
                    bucket,
                    key=lambda w: textdistance.damerau_levenshtein(query, w),
                )
                self.assertEqual(got, expected)

                with mock.patch.object(
                    eng.fuzzy_soundex, "phonetics", return_value="ZZZZZZ"
                ), mock.patch.object(
                    eng.spellchecker, "get_candidates", return_value=[]
                ), mock.patch.object(eng, "_pinyin_words", return_value=[]):
                    self.assertEqual(eng._suggest(query), [])

    def test_db_schema_has_pinyin_table_without_redundant_index(self):
        uri = f"{self.engine.db_path.resolve().as_uri()}?mode=ro&immutable=1"
        conn = sqlite3.connect(uri, uri=True)
        try:
            names = {
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master"
                ).fetchall()
            }
            self.assertIn("cedict_pinyin", names)
            self.assertIn("fuzzy_soundex_words", names)
            self.assertIn("sqlite_autoindex_words_1", names)
            self.assertNotIn("idx_word", names)
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            self.assertEqual(version, 4)
        finally:
            conn.close()

        with open(self.engine.db_path, "rb") as f:
            header = f.read(20)
        self.assertEqual(header[18:20], b"\x01\x01")

    def test_build_sqlite_script_idempotent(self):
        script = REPO_ROOT / "dictionary" / "build-sqlite.py"
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / "words.sqlite3"
            shutil.copy2(self.engine.db_path, dst)
            sizes = []
            for _ in range(2):
                proc = subprocess.run(
                    [sys.executable, str(script), "--db", str(dst)],
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                sizes.append(dst.stat().st_size)
            self.assertEqual(sizes[0], sizes[1])

            with HallelujahEngine(
                db_path=dst, substitutions_path=Path(tmp) / "s.json"
            ) as eng:
                self.assertEqual(eng._pinyin_words("nihao")[0], "你好")
                kerrage = [
                    c.commit_text for c in eng.candidates("kerrage", limit=50)
                ]
                self.assertIn("courage", kerrage)
                self.assertIn(
                    "algorithm",
                    [c.commit_text for c in eng.candidates("suanfa", limit=50)],
                )

    def test_prefix_query_and_pinyin_and_spellcheck(self):
        hel = self.engine.candidates("hel")
        self.assertLessEqual(len(hel), MAX_CANDIDATES)
        self.assertEqual(hel[0].commit_text, "hel")
        self.assertIn("help", [c.commit_text for c in hel])

        pinyin = self.engine.candidates("pinyin")
        self.assertIn("拼音", [c.commit_text for c in pinyin])

        fuzzy = self.engine.candidates("aosome")
        self.assertIn("awesome", [c.commit_text for c in fuzzy])

    def test_empty_prefix_returns_no_candidates(self):
        self.assertEqual(self.engine.candidates(""), [])

    def test_lazy_suggest_merge_matches_eager_reference(self):
        subs = {"s": ["s", "see", "she"], "todo": ["fix [bug] now"]}
        queries = [
            "h", "he", "hel", "sh", "s", "test", "hello", "aosome", "kerrage",
            "suanfa", "hezuo", "pinyin", "xylophoneqzz", "Hel", "todo",
        ]
        with mock.patch.object(self.engine, "substitutions", subs):
            for q in queries:
                query = q.lower()
                expected = []
                seen_commit, seen_words = set(), set()

                def add(ct):
                    if ct and ct not in seen_commit:
                        seen_commit.add(ct)
                        expected.append(ct)

                for value in subs.get(query, []):
                    add(value)
                add(q)
                for word in self.engine._query_prefix(
                    query
                ) + self.engine._suggest(query):
                    if word in seen_words:
                        continue
                    seen_words.add(word)
                    add(q + word[len(query):] if word.lower().startswith(query) else word)

                actual = self.engine.candidates(q, show_ipa=False)
                self.assertEqual(
                    [c.commit_text for c in actual],
                    expected[:MAX_CANDIDATES],
                    msg=q,
                )

    def test_lazy_suggest_not_computed_when_window_full(self):
        with mock.patch.object(
            self.engine,
            "_suggest_cached",
            side_effect=AssertionError("suggest should be skipped"),
        ):
            items = self.engine.candidates("hel")
            self.assertEqual(len(items), MAX_CANDIDATES)

        with mock.patch.object(
            self.engine, "_suggest_cached", wraps=self.engine._suggest_cached
        ) as spy:
            items = self.engine.candidates("xylophoneqzz")
            self.assertTrue(spy.called)
            self.assertTrue(len(items) >= 1)

    def test_translation_memo_caches_per_word_and_missing_words(self):
        with tempfile.TemporaryDirectory() as tmp:
            with HallelujahEngine(
                substitutions_path=Path(tmp) / "s.json"
            ) as engine:
                with mock.patch.object(
                    engine, "_get_db", wraps=engine._get_db
                ) as get_db:
                    first = engine._lookup_translations(("hello",))
                    self.assertTrue(first["hello"][0])
                    self.assertEqual(get_db.call_count, 1)

                    second = engine._lookup_translations(("hello", "help"))
                    self.assertEqual(second["hello"], first["hello"])
                    self.assertEqual(get_db.call_count, 2)

                    again = engine._lookup_translations(("hello",))
                    self.assertEqual(again, first)
                    self.assertEqual(get_db.call_count, 2)

                    engine._lookup_translations(("notawordxyz123",))
                    self.assertEqual(get_db.call_count, 3)
                    missing = engine._lookup_translations(("notawordxyz123",))
                    self.assertEqual(missing, {"notawordxyz123": ("", "")})
                    self.assertEqual(get_db.call_count, 3)

    def test_candidate_limits_and_dedup(self):
        for query in ("h", "sh", "hello", "suanfa", "hezuo", "aosome"):
            items = self.engine.candidates(query)
            self.assertLessEqual(len(items), MAX_CANDIDATES)
            commits = [c.commit_text for c in items]
            self.assertEqual(len(commits), len(set(commits)))
            for item in items:
                self.assertIsInstance(item, Candidate)
                self.assertFalse(item.display_text.endswith(" "))
                self.assertLessEqual(len(item.display_text), 50)

    def test_show_ipa_toggles_display_without_changing_commit(self):
        shown = self.engine.candidates("hello", show_ipa=True)
        self.assertEqual(shown[0].commit_text, "hello")
        self.assertIn("[", shown[0].display_text)
        self.assertIn("]", shown[0].display_text)

        hidden = self.engine.candidates("hello", show_ipa=False)
        self.assertEqual([c.commit_text for c in shown], [c.commit_text for c in hidden])
        for item in hidden:
            self.assertEqual(item.display_text, item.commit_text)

    def test_case_preserved_for_prefix_matches(self):
        items = self.engine.candidates("Hel")
        self.assertEqual(items[0].commit_text, "Hel")
        self.assertIn("Help", [c.commit_text for c in items])

    def test_substitution_brackets_and_multiple_values(self):
        with mock.patch.object(
            self.engine,
            "substitutions",
            {"todo": ["fix [bug] now", "fix issue"]},
        ):
            items = self.engine.candidates("todo")
            self.assertEqual(items[0].commit_text, "fix [bug] now")
            self.assertEqual(items[0].display_text, "fix [bug] now")
            self.assertEqual(items[0].source, "substitution")
            self.assertEqual(items[1].commit_text, "fix issue")

    def test_substitutions_reload_mtime_missing_and_invalid_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            sub_file = Path(tmp) / "hallelujah.json"
            sub_file.write_text(json.dumps({"yem": "you expand me"}), encoding="utf-8")
            self.use_substitutions_file(sub_file)

            self.assertEqual(
                self.engine.candidates("yem")[0].commit_text, "you expand me"
            )
            self.assertFalse(self.engine.reload_substitutions())

            sub_file.write_text(
                json.dumps({"yem": "you expand me now"}), encoding="utf-8"
            )
            current_mtime = sub_file.stat().st_mtime_ns
            os.utime(sub_file, ns=(current_mtime + 1_000_000, current_mtime + 1_000_000))
            self.assertTrue(self.engine.reload_substitutions())
            self.assertEqual(
                self.engine.candidates("yem")[0].commit_text, "you expand me now"
            )

            sub_file.write_text("{not valid json", encoding="utf-8")
            current_mtime = sub_file.stat().st_mtime_ns
            os.utime(sub_file, ns=(current_mtime + 2_000_000, current_mtime + 2_000_000))
            self.assertFalse(self.engine.reload_substitutions())
            self.assertEqual(
                self.engine.candidates("yem")[0].commit_text, "you expand me now"
            )

            sub_file.unlink()
            self.assertTrue(self.engine.reload_substitutions())
            self.assertEqual(self.engine.substitutions, {})

    def test_readonly_db_open_creates_no_sidecar_or_copies(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = self.engine.db_path
            dst = Path(tmp) / "words.sqlite3"
            shutil.copy2(src, dst)
            os.chmod(dst, 0o444)

            try:
                with HallelujahEngine(db_path=dst) as ro_engine:
                    items = ro_engine.candidates("hello")
                    self.assertEqual(items[0].commit_text, "hello")
                    self.assertTrue(len(items) > 1)

                self.assertEqual(os.listdir(tmp), ["words.sqlite3"])
            finally:
                os.chmod(dst, 0o644)

    def test_background_prefix_warmup_populates_sorted_top10(self):
        with tempfile.TemporaryDirectory() as tmp:
            sub_path = Path(tmp) / "subs.json"
            with HallelujahEngine(substitutions_path=sub_path) as engine:
                self.assertTrue(engine._prefix_warm_done.wait(timeout=15))
                self.assertEqual(
                    set(engine._prefix_warm_results.keys()),
                    set(string.ascii_lowercase),
                )
                self.assertEqual(len(engine._prefix_warm_results), 26)

                ro_uri = f"{engine.db_path.resolve().as_uri()}?mode=ro"
                ref_conn = sqlite3.connect(ro_uri, uri=True)
                try:
                    for ch in string.ascii_lowercase:
                        expected = engine._query_prefix_on(ref_conn, ch)
                        self.assertEqual(engine._query_prefix(ch), expected)
                        self.assertTrue(1 <= len(expected) <= PREFIX_LIMIT)
                finally:
                    ref_conn.close()

                engine._query_prefix_cached.cache_clear()
                with mock.patch.object(
                    engine,
                    "_get_db",
                    side_effect=AssertionError("warm hit should not touch shared DB"),
                ):
                    self.assertEqual(
                        engine._query_prefix("s"),
                        engine._prefix_warm_results["s"][:PREFIX_LIMIT],
                    )

    def test_engine_close_joins_background_warm_thread(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = HallelujahEngine(substitutions_path=Path(tmp) / "subs.json")
            thread = engine._warm_thread
            self.assertIsNotNone(thread)
            engine.close()
            self.assertFalse(thread.is_alive())
            self.assertTrue(engine._prefix_warm_done.is_set())


    def test_pool_limit_up_to_50_and_warm_dict_not_truncating(self):
        items50 = self.engine.candidates("he", limit=50)
        items9 = self.engine.candidates("he", limit=9)
        self.assertGreater(len(items50), 9)
        self.assertLessEqual(len(items50), 50)
        self.assertEqual(
            [c.commit_text for c in items50[:9]],
            [c.commit_text for c in items9],
        )

        self.assertTrue(self.engine._prefix_warm_done.wait(timeout=15))
        warm_s = self.engine._prefix_warm_results["s"]
        self.assertEqual(len(warm_s), POOL_LIMIT)

        big = self.engine.candidates("s", limit=POOL_LIMIT)
        self.assertEqual(len(big), POOL_LIMIT)

        with tempfile.TemporaryDirectory() as tmp:
            with HallelujahEngine(
                substitutions_path=Path(tmp) / "s.json"
            ) as eng:
                self.assertTrue(eng._prefix_warm_done.wait(timeout=15))
                with mock.patch.object(
                    eng,
                    "_get_db",
                    side_effect=AssertionError("pool warm hit should skip DB"),
                ):
                    self.assertEqual(
                        eng._query_prefix("s", limit=POOL_LIMIT),
                        eng._prefix_warm_results["s"],
                    )
                    self.assertEqual(
                        eng._query_prefix("s", limit=MAX_CANDIDATES),
                        eng._prefix_warm_results["s"][:MAX_CANDIDATES],
                    )
                beyond = eng._query_prefix("s", limit=POOL_LIMIT + 10)
                self.assertEqual(len(beyond), POOL_LIMIT + 10)


class HallelujahTextServiceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = HallelujahEngine()

    @classmethod
    def tearDownClass(cls):
        cls.engine.close()

    def setUp(self):
        self.engine.show_ipa = True
        self.engine.substitutions = {}
        self.service = self.make_service()

    def make_service(self):
        service = ime_hallelujah.HallelujahTextService({}, engine=self.engine)
        service.handleRequest(
            {"method": "onActivate", "isKeyboardOpen": True, "seqNum": 0}
        )
        return service

    def handle(self, msg):
        return self.service.handleRequest(msg)

    def key_down(self, key_code, char_code=None, **kwargs):
        msg = build_key_msg(key_code, char_code=char_code, **kwargs)
        filter_reply = self.handle({**msg, "method": "filterKeyDown"})
        if filter_reply.get("return"):
            return self.handle({**msg, "method": "onKeyDown"})
        return filter_reply

    def type_text(self, text):
        last = {}
        for ch in text:
            last = self.key_down(ord(ch.upper()), char_code=ord(ch))
        return last

    def test_key_codes_match_keycodes_module(self):
        for name in ("VK_BACK", "VK_RETURN", "VK_ESCAPE", "VK_SPACE", "VK_UP", "VK_OEM_3"):
            self.assertEqual(globals()[name], getattr(keycodes, name))

    def test_import_has_no_user_dir_side_effects(self):
        self.assertIsNone(ime_hallelujah._default_engine)
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(
                os.environ,
                {"USERPROFILE": tmp, "userprofile": tmp, "LOCALAPPDATA": tmp},
            ):
                fresh = ime_hallelujah.HallelujahTextService({}, engine=self.engine)
                self.assertEqual(list(Path(tmp).iterdir()), [])
                self.assertIsNotNone(fresh)

    def test_typing_and_enter_space_digit_commit_rules(self):
        reply = self.type_text("hello")
        self.assertEqual(reply["compositionString"], "hello")
        self.assertTrue(reply["showCandidates"])

        enter_reply = self.key_down(VK_RETURN)
        self.assertEqual(enter_reply["commitString"], "hello")
        self.assertEqual(enter_reply["compositionString"], "")

        self.type_text("hello")
        space_reply = self.key_down(VK_SPACE, char_code=ord(" "))
        self.assertEqual(space_reply["commitString"], "hello ")
        self.assertEqual(space_reply["compositionString"], "")

        self.type_text("hello")
        first_word = self.service._candidate_items[1].commit_text
        num_reply = self.key_down(ord("2"), char_code=ord("2"))
        self.assertEqual(num_reply["commitString"], first_word + " ")
        self.assertEqual(num_reply["compositionString"], "")

    def test_ctrl_and_alt_keys_pass_through_while_composing(self):
        self.type_text("hel")
        for ch in ("c", "v", "x", "a", "z"):
            msg = build_key_msg(ord(ch.upper()), ctrl=True)
            self.assertFalse(self.handle({**msg, "method": "filterKeyDown"})["return"])
            direct = self.service.onKeyDown(KeyEvent(msg))
            self.assertFalse(direct)
            self.assertEqual(self.service.compositionString, "hel")

        alt_msg = build_key_msg(ord("F"), alt=True)
        self.assertFalse(
            self.handle({**alt_msg, "method": "filterKeyDown"})["return"]
        )
        self.assertFalse(self.service.onKeyDown(KeyEvent(alt_msg)))
        self.assertEqual(self.service.compositionString, "hel")

    def test_idle_digits_and_special_keys_not_intercepted(self):
        for key_code, char_code in ((ord("5"), ord("5")), (VK_SPACE, 32), (VK_RETURN, 13)):
            msg = build_key_msg(key_code, char_code=char_code)
            self.assertFalse(
                self.handle({**msg, "method": "filterKeyDown"})["return"]
            )

    def test_out_of_range_and_zero_digits_keep_composition(self):
        self.type_text("xylophoneq")
        reply = self.key_down(ord("9"), char_code=ord("9"))
        self.assertEqual(reply.get("commitString"), "xylophoneq9")
        self.assertEqual(reply["compositionString"], "")

        self.type_text("hel")
        zero_reply = self.key_down(ord("0"), char_code=ord("0"))
        self.assertEqual(zero_reply.get("commitString"), "hel0")
        self.assertEqual(zero_reply["compositionString"], "")

    def test_escape_cancels_without_committing(self):
        self.type_text("hell")
        reply = self.key_down(VK_ESCAPE)
        self.assertTrue(reply["return"])
        self.assertEqual(reply["compositionString"], "")
        self.assertFalse(reply["showCandidates"])
        self.assertNotIn("commitString", reply)
        self.assertFalse(self.service.isComposing())

        after = self.type_text("w")
        self.assertEqual(after["compositionString"], "w")

    def test_pagination_via_page_keys_and_number_selection(self):
        reply = self.type_text("he")
        pool = list(self.service._all_candidate_items)
        self.assertGreater(len(pool), PAGE_SIZE)
        self.assertEqual(
            self.service.candidateList,
            [c.display_text for c in pool[:PAGE_SIZE]],
        )

        pg = self.key_down(VK_NEXT)
        self.assertEqual(self.service._candidate_page, 1)
        self.assertEqual(self.service.candidateCursor, 0)
        self.assertEqual(
            pg["candidateList"],
            [c.display_text for c in pool[PAGE_SIZE : 2 * PAGE_SIZE]],
        )
        self.assertLessEqual(len(pg["candidateList"]), PAGE_SIZE)

        self.key_down(VK_DOWN)
        self.key_down(VK_DOWN)
        self.assertEqual(self.service.candidateCursor, 2)
        self.key_down(VK_PRIOR)
        self.assertEqual(self.service._candidate_page, 0)
        self.key_down(VK_DOWN)
        self.assertEqual(self.service.candidateCursor, 1)
        top_pgup = self.key_down(VK_PRIOR)
        self.assertTrue(top_pgup["return"])
        self.assertEqual(self.service._candidate_page, 0)
        self.assertEqual(self.service.candidateCursor, 1)

        self.key_down(VK_NEXT)
        page2_first = pool[PAGE_SIZE].commit_text
        sel = self.key_down(ord("1"), char_code=ord("1"))
        self.assertEqual(sel["commitString"], page2_first + " ")
        self.assertEqual(self.service._all_candidate_items, [])
        self.assertEqual(self.service._candidate_page, 0)

    def test_up_down_auto_page_smooth_landings_and_no_wrap(self):
        self.type_text("he")
        pool = list(self.service._all_candidate_items)
        pool_len = len(pool)
        self.assertGreater(pool_len, 2 * PAGE_SIZE)

        for _ in range(PAGE_SIZE - 1):
            self.key_down(VK_DOWN)
        self.assertEqual(self.service._candidate_page, 0)
        self.assertEqual(self.service.candidateCursor, PAGE_SIZE - 1)

        self.key_down(VK_DOWN)
        self.assertEqual(self.service._candidate_page, 1)
        self.assertEqual(self.service.candidateCursor, 0)
        self.assertEqual(self.service._candidate_items[0].commit_text, pool[PAGE_SIZE].commit_text)

        self.key_down(VK_UP)
        self.assertEqual(self.service._candidate_page, 0)
        self.assertEqual(self.service.candidateCursor, PAGE_SIZE - 1)
        self.assertEqual(
            self.service._candidate_items[self.service.candidateCursor].commit_text,
            pool[PAGE_SIZE - 1].commit_text,
        )

        for _ in range(pool_len + 5):
            self.key_down(VK_UP)
        self.assertEqual(self.service._candidate_page, 0)
        self.assertEqual(self.service.candidateCursor, 0)

        for _ in range(pool_len + 5):
            self.key_down(VK_DOWN)
        expected_page, expected_cursor = divmod(pool_len - 1, PAGE_SIZE)
        self.assertEqual(self.service._candidate_page, expected_page)
        self.assertEqual(self.service.candidateCursor, expected_cursor)

        last_commit = pool[pool_len - 1].commit_text
        self.key_down(VK_DOWN)
        self.assertEqual(self.service._candidate_page, expected_page)
        self.assertEqual(self.service.candidateCursor, expected_cursor)
        enter = self.key_down(VK_RETURN)
        self.assertEqual(enter["commitString"], last_commit)

    def test_typing_and_escape_reset_page_and_list_stays_within_selkeys(self):
        self.type_text("he")
        self.key_down(VK_NEXT)
        self.key_down(VK_NEXT)
        self.assertEqual(self.service._candidate_page, 2)

        typed = self.key_down(ord("L"), char_code=ord("l"))
        self.assertEqual(typed["compositionString"], "hel")
        self.assertEqual(self.service._candidate_page, 0)
        self.assertLessEqual(len(typed["candidateList"]), PAGE_SIZE)

        self.key_down(VK_NEXT)
        esc = self.key_down(VK_ESCAPE)
        self.assertFalse(esc["showCandidates"])
        self.assertEqual(self.service._all_candidate_items, [])
        self.assertEqual(self.service._candidate_page, 0)

    def test_backspace_and_arrow_cursor(self):
        self.type_text("hel")
        self.key_down(VK_DOWN)
        self.key_down(VK_DOWN)
        self.assertEqual(self.service.candidateCursor, 2)

        self.key_down(ord("L"), char_code=ord("l"))
        self.assertEqual(self.service.candidateCursor, 0)

        back = self.key_down(VK_BACK)
        self.assertEqual(back["compositionString"], "hel")
        self.key_down(VK_BACK)
        self.key_down(VK_BACK)
        empty = self.key_down(VK_BACK)
        self.assertEqual(empty["compositionString"], "")
        self.assertFalse(self.service.isComposing())

    def test_ctrl_oem3_toggle_idle_and_composing(self):
        idle_toggle = self.key_down(VK_OEM_3, ctrl=True)
        self.assertTrue(idle_toggle["return"])
        self.assertFalse(self.engine.show_ipa)
        self.assertNotIn("showCandidates", idle_toggle)
        self.assertFalse(self.service.isComposing())
        self.assertIn("changeButton", idle_toggle)
        self.assertFalse(idle_toggle["changeButton"][0]["toggled"])

        self.type_text("hello")
        shown_before = list(self.service.candidateList)
        composing_toggle = self.key_down(VK_OEM_3, ctrl=True)
        self.assertTrue(self.engine.show_ipa)
        self.assertEqual(composing_toggle["compositionString"], "hello")
        self.assertNotEqual(composing_toggle["candidateList"], shown_before)

    def test_language_bar_toggle_button(self):
        service = self.service
        service.onActivate()
        add_reply = service.currentReply
        self.assertEqual(len(add_reply["addButton"]), 1)
        self.assertEqual(add_reply["addButton"][0]["type"], "toggle")
        service.currentReply = {}

        reply = service.handleRequest(
            {
                "method": "onCommand",
                "id": ime_hallelujah.COMMAND_TOGGLE_IPA,
                "type": COMMAND_LEFT_CLICK,
            }
        )
        self.assertTrue(reply["success"])
        self.assertFalse(self.engine.show_ipa)
        self.assertFalse(reply["changeButton"][0]["toggled"])

    def test_composition_terminated_resets_candidate_state(self):
        self.type_text("hel")
        reply = self.handle(
            {"method": "onCompositionTerminated", "forced": False, "seqNum": 99}
        )
        self.assertTrue(reply["success"])
        self.assertEqual(reply["compositionString"], "")
        self.assertFalse(reply["showCandidates"])
        self.assertEqual(reply["candidateList"], [])
        self.assertFalse(self.service.isComposing())

        after = self.type_text("a")
        self.assertEqual(after["compositionString"], "a")

    def test_shared_engine_survives_other_instance_deactivate(self):
        other = ime_hallelujah.HallelujahTextService({}, engine=self.engine)
        other.handleRequest(
            {"method": "onActivate", "isKeyboardOpen": True, "seqNum": 1}
        )
        other.currentReply = {}

        self.type_text("hel")
        self.handle({"method": "onDeactivate", "seqNum": 2})
        self.assertEqual(self.service.compositionString, "")
        self.assertFalse(self.service.showCandidates)
        other_reply = other.handleRequest(
            {"method": "onDeactivate", "seqNum": 3}
        )
        self.assertIn("removeButton", other_reply)

        fresh = self.make_service()
        reply = fresh.handleRequest(
            {
                **build_key_msg(ord("H"), char_code=ord("h")),
                "method": "onKeyDown",
            }
        )
        self.assertEqual(reply["compositionString"], "h")
        self.assertTrue(len(reply["candidateList"]) > 1)

    def test_substitutions_hot_reload_via_handle_request(self):
        with tempfile.TemporaryDirectory() as tmp:
            sub_file = Path(tmp) / "hallelujah.json"
            sub_file.write_text(json.dumps({"yem": "you expand me"}), encoding="utf-8")
            old_path = self.engine.substitutions_path
            self.engine.substitutions_path = sub_file
            self.engine.reload_substitutions(force=True)
            self.addCleanup(self._restore_subs, old_path)

            self.type_text("yem")
            self.assertEqual(
                self.service._candidate_items[0].commit_text, "you expand me"
            )
            self.key_down(VK_RETURN)
            self.assertEqual(self.service.compositionString, "")

            sub_file.write_text(json.dumps({"yem": "brand new"}), encoding="utf-8")
            mtime = sub_file.stat().st_mtime_ns
            os.utime(sub_file, ns=(mtime + 1_000_000, mtime + 1_000_000))

            typed = self.type_text("yem")
            self.assertEqual(
                self.service._candidate_items[0].commit_text, "brand new"
            )
            self.assertEqual(typed["compositionString"], "yem")

    def _restore_subs(self, old_path):
        self.engine.substitutions_path = old_path
        self.engine.reload_substitutions(force=True)


if __name__ == "__main__":
    unittest.main()
