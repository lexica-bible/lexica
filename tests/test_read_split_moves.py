"""The mechanism-keyed read (scripts/read_split_moves_20261130.py) on a throwaway database. The real build runs
over every abp_texts verse (Rahlfs/TAGNT off here, so the pronoun retag is stood in by giving G1473 a dictionary
without 'I', as σέ's has on PA). Proves: Mat 25:21's 'I' handed to καθίστημι is a BAD move, matched only through
Strong's 'i.e.', and live (planted as the site shows it) has this cut; Act 12:5 'Then indeed' is not BAD; with no
'i.e.' in καθίστημι's dictionary the move never happens and the positive control fails; the build's
_split_compounds is put back after the run; the database is byte-identical after. Never touches bible.db.

Run:  python tests/test_read_split_moves.py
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
import read_split_moves_20261130 as R              # noqa: E402
from classify_split_pairs import source_verses, tokens  # noqa: E402

SRC = source_verses()
LEX_IE = [("G2525", "appoint, be, conduct, make, ordain, set",
           "to place down (permanently), i.e. (figuratively) to designate, constitute, convoy"),
          ("G1473", "thee, thou", "thee"),
          ("G3767", "then, therefore", "certainly, or accordingly"), ("G3303", "indeed, truly", "a particle")]


import abp_app_feed as F                           # noqa: E402


@unittest.skipUnless(F.FEED_PATH.is_file(), "real feed TSV not present (gitignored)")
class ReadSplitMoves(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "t.db")
        self.out = os.path.join(self.tmp.name, "out")

    def make(self, lexrows):
        c = sqlite3.connect(self.db)
        c.executescript("""CREATE TABLE verses (id INTEGER PRIMARY KEY, book, chapter INT, verse INT);
            CREATE TABLE words (verse_id INT, position INT, english, strongs);
            CREATE TABLE abp_surface (verse_id INT, position INT, form TEXT, translit TEXT);
            CREATE TABLE lexicon (strongs, kjv_def, strongs_def);
            CREATE TABLE abp_corrections (status, applied_at);""")
        c.executemany("INSERT INTO lexicon VALUES (?,?,?)", lexrows)
        for vid, v in enumerate(("Mat 25:21", "Act 12:5"), 1):
            b, cv = v.split(" ")
            ch, vs = cv.split(":")
            c.execute("INSERT INTO verses VALUES (?,?,?,?)", (vid, b, int(ch), int(vs)))
            rows = [[e, st] for e, st, _k, _r in tokens(SRC[v])]
            if v == "Mat 25:21":                    # live as the site shows it
                rows[18:20] = [["I", "2525"], ["will place you —", "4571"]]
            for p, (e, st) in enumerate(rows):
                c.execute("INSERT INTO words VALUES (?,?,?,?)", (vid, p, e or None, st))
        c.commit()
        w, v = (c.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("words", "verses"))
        c.close()
        return w, v

    def run_read(self, counts):
        w, v = counts
        buf = io.StringIO()
        orig = R.BW._split_compounds

        def real(rows, lex, carry=False, ren=None, refuse_helpers=True, refusals=None):
            # this read ran 12/1, before the DESIGN 9.302 refusal: the build as it was then
            return orig(rows, lex, carry, ren=ren, refuse_helpers=False, refusals=refusals)
        with mock.patch.multiple(R, WORDS_N=w, VERSES_N=v, SURFACE_N=0, ACTIVE_N=0,
                                 POSITIVES={("Mat 25:21", "2525")}, NEG_PHRASE={("Act 12:5", "Then indeed")},
                                 NEG_NUM=set()), \
                mock.patch.object(R.BW, "_pronoun_sources", lambda: (None, None)), \
                mock.patch.object(R.BW, "_split_compounds", real), \
                contextlib.redirect_stdout(buf):
            rc = R.main(["--db", self.db, "--out", self.out])
            self.assertIs(R.BW._split_compounds, real, "the build's pass must be put back")
        return rc, buf.getvalue()

    def bad_rows(self):
        with open(os.path.join(self.out, "moves_bad.tsv"), encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))

    def test_mat_25_21_is_bad_by_ie_and_live_has_it(self):
        rc, out = self.run_read(self.make(LEX_IE))
        self.assertEqual(rc, 0, out[-3000:])
        m = [r for r in self.bad_rows() if r["verse"] == "Mat 25:21"]
        self.assertEqual(len(m), 1, out[-3000:])
        self.assertEqual((m[0]["receiver_num"], m[0]["received"]), ("2525", "I"))
        self.assertEqual(m[0]["live_has_this_cut"], "yes")
        self.assertEqual(m[0]["matched_by"], "i: Strong's 'i.e.'")
        self.assertEqual(m[0]["lexicon_row"], "G2525")
        self.assertNotIn("Act 12:5", [r["verse"] for r in self.bad_rows()])
        self.assertIn("control, the 8 negatives are not BAD moves: PASS", out)

    def test_without_ie_no_move_and_control_fails(self):
        lex = [("G2525", "appoint, be, conduct, make, ordain, set", "to place down (permanently), to designate")] + LEX_IE[1:]
        counts = self.make(lex)
        before = Path(self.db).read_bytes()
        rc, out = self.run_read(counts)
        self.assertEqual(rc, 2, out[-3000:])
        self.assertIn("FAILED, missing [('Mat 25:21', '2525')]", out)
        self.assertEqual(before, Path(self.db).read_bytes())


if __name__ == "__main__":
    unittest.main()
