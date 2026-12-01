"""The lane-A proof read (scripts/read_split_refusal_20261201.py) on a throwaway database, over every abp_texts
verse with a stand-in lexicon (Rahlfs/TAGNT off; G1473 given σέ's dictionary, without 'I', as the retag gives on
PA). The 12/1 moves read is run first on the same database, as it ran (refusal off), and its moves_bad.tsv is
the prior. Proves: M2 - the proof read's OFF build reproduces that read move for move; M1 - the changed build
makes every other move unchanged; M3 - Mat 25:21 refused, Act 12:5 not; R1 - only verses with a refused move
change; the app step's verdicts never change; Mat 25:21's changed rows show the phrase whole on σέ next to
live's cut; a wrong prior file stops the read; the build's pass is put back; the database is byte-identical.

Run:  python tests/test_read_split_refusal.py
"""
import contextlib
import csv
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
import read_split_refusal_20261201 as R2            # noqa: E402
import read_split_moves_20261130 as R1              # noqa: E402
import abp_app_feed as F                            # noqa: E402
from classify_split_pairs import source_verses, tokens  # noqa: E402

SRC = source_verses()
LEX = [("2525", "appoint, be, conduct, make, ordain, set",
        "to place down (permanently), i.e. (figuratively) to designate, constitute, convoy"),
       ("1473", "thee, thou", "thee"),
       ("3767", "then, therefore", "certainly, or accordingly"), ("3303", "indeed, truly", "a particle")]


@unittest.skipUnless(F.FEED_PATH.is_file(), "real feed TSV not present (gitignored)")
class ReadSplitRefusal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        d = cls.tmp.name
        cls.db = os.path.join(d, "t.db")
        c = sqlite3.connect(cls.db)
        c.executescript("""CREATE TABLE verses (id INTEGER PRIMARY KEY, book, chapter INT, verse INT);
            CREATE TABLE words (verse_id INT, position INT, english, english_head, strongs, strongs_base,
                                greek_pos INT, bracket_id INT);
            CREATE TABLE abp_surface (verse_id INT, position INT, form TEXT, translit TEXT);
            CREATE TABLE lexicon (strongs, kjv_def, strongs_def);
            CREATE TABLE abp_corrections (book, chapter, verse, position, field, ledger_ref, corrected_value,
                                          status, applied_at);""")
        c.executemany("INSERT INTO lexicon VALUES (?,?,?)", LEX)
        for vid, v in enumerate(("Mat 25:21", "Act 12:5"), 1):
            b, cv = v.split(" ")
            ch, vs = cv.split(":")
            c.execute("INSERT INTO verses VALUES (?,?,?,?)", (vid, b, int(ch), int(vs)))
            rows = [[e, st] for e, st, _k, _r in tokens(SRC[v])]
            if v == "Mat 25:21":
                rows[18:20] = [["I", "2525"], ["will place you —", "4571"]]
            for p, (e, st) in enumerate(rows):
                c.execute("INSERT INTO words VALUES (?,?,?,?,?,?,?,?)", (vid, p, e or None, e or None, st,
                                                                      "G" + st.split(".")[0] if st else "", None, None))
        c.execute("INSERT INTO abp_surface VALUES (1, 18, 'καταστήσω', 'katastḗsō')")
        c.commit()
        cls.counts = tuple(c.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("words", "verses"))
        c.close()
        cls.before = Path(cls.db).read_bytes()
        # the prior: the 12/1 read, as it ran (refusal off)
        orig = R1.BW._split_compounds

        def as_it_ran(rows, lex, carry=False, ren=None, refuse_helpers=True, refusals=None):
            return orig(rows, lex, carry, ren=ren, refuse_helpers=False, refusals=refusals)
        cls.out1 = os.path.join(d, "out1")
        w, v = cls.counts
        with mock.patch.multiple(R1, WORDS_N=w, VERSES_N=v, SURFACE_N=1, ACTIVE_N=0,
                                 POSITIVES={("Mat 25:21", "2525")}, NEG_PHRASE={("Act 12:5", "Then indeed")},
                                 NEG_NUM=set()), \
                mock.patch.object(R1.BW, "_pronoun_sources", lambda: (None, None)), \
                mock.patch.object(R1.BW, "_split_compounds", as_it_ran), \
                contextlib.redirect_stdout(io.StringIO()):
            assert R1.main(["--db", cls.db, "--out", cls.out1]) == 0
        cls.prior = os.path.join(cls.out1, "moves_bad.tsv")
        with open(os.path.join(cls.out1, "counts.tsv"), encoding="utf-8") as f:
            cls.prior_moves = sum(int(r["moves"]) for r in csv.DictReader(f, delimiter="\t"))
        with open(cls.prior, encoding="utf-8") as f:
            cls.prior_bad = sum(1 for _ in f) - 1

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run2(self, prior_sha=None):
        w, v = self.counts
        out = os.path.join(self.tmp.name, "out2")
        buf = io.StringIO()
        real = R2.BW._split_compounds
        with mock.patch.multiple(R2, WORDS_N=w, VERSES_N=v, SURFACE_N=1, ACTIVE_N=0,
                                 PRIOR_SHA=prior_sha or R2.sha(self.prior), PRIOR_MOVES=self.prior_moves,
                                 PRIOR_BAD=self.prior_bad, POSITIVES={("Mat 25:21", "2525")},
                                 NEG_PHRASE={("Act 12:5", "Then indeed")}, NEG_NUM=set(), LIVE_DIFFERS=()), \
                mock.patch.object(R2.BW, "_pronoun_sources", lambda: (None, None)), \
                contextlib.redirect_stdout(buf):
            rc = R2.main(["--db", self.db, "--out", out, "--prior", self.prior])
        self.assertIs(R2.BW._split_compounds, real, "the build's pass must be put back")
        return rc, buf.getvalue(), out

    def test_all_checks_pass_and_mat_25_21_whole(self):
        rc, log, out = self.run2()
        self.assertEqual(rc, 0, log[-4000:])
        for line in ("M1 moves ON = moves OFF minus the refused", "M2 the OFF build = the 12/1 read",
                     "R1 verses whose final rows differ"):
            self.assertIn(line, log)
        self.assertIn("app-step verdict differs OFF vs ON: 0", log)
        with open(os.path.join(out, "changed_rows.tsv"), encoding="utf-8", newline="") as f:
            ch = [r for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE) if r["verse"] == "Mat 25:21"]
        on = {r["on_strongs"]: r["on_english"] for r in ch}
        self.assertTrue(any(e and "will place you" in e and e.split()[0] == "I" for e in on.values()), ch)
        self.assertIn("\\N", [r["on_english"] for r in ch])            # the receiver blank
        self.assertEqual(self.before, Path(self.db).read_bytes())

    def test_wrong_prior_stops(self):
        rc, log, _ = self.run2(prior_sha="0" * 64)
        self.assertEqual(rc, 1)
        self.assertIn("is not the 12/1 moves_bad.tsv", log)


if __name__ == "__main__":
    unittest.main()
