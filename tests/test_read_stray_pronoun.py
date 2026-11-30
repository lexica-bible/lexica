"""The read of the Mat 25:21 shape (scripts/read_stray_pronoun_20261130.py) on a throwaway database. Proves:
the control fires when the two verses hold 'I' on G2525 and 'will place you;' on the pronoun; it FAILS when they
hold the source's layout (whole phrase on the pronoun); a planted case in another verse is counted in B and its
source read as pooled; a lone 'he' on the article or on οὗτος is never counted; a lone 'I' beside a pronoun
row that carries only pronoun words is A, not B; counts off the last read fail the controls; the database is
byte-identical after. Never touches bible.db.

Run:  python tests/test_read_stray_pronoun.py
"""
import contextlib
import io
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import read_stray_pronoun_20261130 as R            # noqa: E402
from classify_split_pairs import source_verses, tokens  # noqa: E402

SRC = source_verses()


class ReadStrayPronoun(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "t.db")
        self.out = os.path.join(self.tmp.name, "out")

    def make(self, shape=True, extra=()):
        """Mat 25:21 / 25:23 one row per source token; with shape=True the G1473 phrase is cut as live shows it:
        'I' on G2525 (before), 'will place you;' on G4571. extra: (verse, rows) with rows [(english, strongs)]."""
        c = sqlite3.connect(self.db)
        c.executescript("""CREATE TABLE verses (id INTEGER PRIMARY KEY, book, chapter INT, verse INT);
            CREATE TABLE words (verse_id INT, position INT, english, english_head, strongs, strongs_base,
                                greek_pos INT, bracket_id INT, italic INT, italic_words);
            CREATE TABLE abp_surface (verse_id INT, position INT, form TEXT, translit TEXT);
            CREATE TABLE lexicon (strongs_g, lemma);
            CREATE TABLE abp_corrections (book, chapter, verse, position, field, source_value, corrected_value,
                                          status, applied_at, ledger_ref);""")
        c.executemany("INSERT INTO lexicon VALUES (?,?)", [("G2525", "καθίστημι"), ("G4571", "σέ")])
        vid = 0
        for v in R.VERSES:
            vid += 1
            b, ch, vs = R.ref3(v)
            c.execute("INSERT INTO verses VALUES (?,?,?,?)", (vid, b, ch, vs))
            rows = [(e, st) for e, st, _k, _r in tokens(SRC[v])]
            if shape:
                i = next(k for k, (e, st) in enumerate(rows) if st == "1473" and e.startswith("I will place"))
                rows[i:i + 2] = [("I", "2525"), ("will place you;", "4571")]
            for p, (e, st) in enumerate(rows):
                num = "" if st in ("", "*") else st
                c.execute("INSERT INTO words VALUES (?,?,?,?,?,?,?,?,0,'')",
                          (vid, p, e, e, num, "G" + num.split(".")[0] if num else "", None, None))
        for v, rows in extra:
            vid += 1
            b, ch, vs = R.ref3(v)
            c.execute("INSERT INTO verses VALUES (?,?,?,?)", (vid, b, ch, vs))
            for p, (e, st) in enumerate(rows):
                c.execute("INSERT INTO words VALUES (?,?,?,?,?,?,?,?,0,'')", (vid, p, e, e, st, "G" + st.split(".")[0],
                                                                                None, None))
        c.commit()
        c.close()
        c = sqlite3.connect(self.db)
        w, v = (c.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("words", "verses"))
        c.close()
        return w, v

    def run_read(self, counts=None):
        w, v = counts
        buf = io.StringIO()
        with mock.patch.multiple(R, WORDS_N=w, VERSES_N=v, SURFACE_N=0, ACTIVE_N=0), contextlib.redirect_stdout(buf):
            rc = R.main(["--db", self.db, "--out", self.out])
        return rc, buf.getvalue()

    def b_rows(self):
        with open(os.path.join(self.out, "shape_b.tsv"), encoding="utf-8") as f:
            return [ln.rstrip("\n").split("\t") for ln in f][1:]

    def test_control_fires_on_the_live_shape(self):
        rc, out = self.run_read(self.make())
        self.assertEqual(rc, 0, out)
        self.assertIn("control: Mat 25:21 and Mat 25:23 G2525 among the B rows - PASS", out)
        b = self.b_rows()
        self.assertEqual(sorted((r[0], r[3], r[6], r[8]) for r in b),
                         [("Mat 25:21", "2525", "will place you;", "pooled after a pronoun"),
                          ("Mat 25:23", "2525", "will place you;", "pooled after a pronoun")])
        self.assertIn("<-- G2525", out)

    def test_control_fails_on_the_source_layout(self):
        rc, out = self.run_read(self.make(shape=False))
        self.assertEqual(rc, 2, out)
        self.assertIn("FAILED (the shape test does not fire on the known case)", out)
        self.assertEqual(self.b_rows(), [])

    def test_planted_case_counted_and_excluded_numbers_not(self):
        extra = [
            # a planted B: 'He' on a verb beside 'said to them' on αὐτός; source Joh 1:38 is real text
            ("Joh 1:38", [("He", "3004"), ("said to them,", "846")]),
            # a lone 'he' on the article and on οὗτος, beside a pronoun carrying other words: never A
            ("Joh 1:39", [("he", "3588"), ("he", "3778"), ("saw them", "846")]),
            # a lone 'I' beside a pronoun row with pronoun words only: A, not B
            ("Joh 1:40", [("I", "2525"), ("you", "4571")]),
        ]
        rc, out = self.run_read(self.make(extra=extra))
        self.assertEqual(rc, 0, out)
        verses = sorted(r[0] for r in self.b_rows())
        self.assertEqual(verses, ["Joh 1:38", "Mat 25:21", "Mat 25:23"])
        with open(os.path.join(self.out, "shape_a.tsv"), encoding="utf-8") as f:
            a = [ln.split("\t")[:2] for ln in f][1:]
        self.assertIn(["Joh 1:40", "0"], a)
        self.assertNotIn("Joh 1:39", [x[0] for x in a])

    def test_counts_off_fail_and_db_unchanged(self):
        w, v = self.make()
        before = Path(self.db).read_bytes()
        rc, out = self.run_read((w + 1, v))
        self.assertEqual(rc, 2, out)
        self.assertIn("NOT as last read", out)
        self.assertEqual(before, Path(self.db).read_bytes())


if __name__ == "__main__":
    unittest.main()
