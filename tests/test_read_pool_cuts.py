"""The full-count read of source pools (scripts/read_pool_cuts_20261130.py) on a throwaway database built
from abp_texts' own tokens. Proves: a verse laid out as the source is WHOLE; the Mat 25:21 and Exo 2:10 cuts
planted as live shows them are CUT, BAD, the build's re-run makes the same cut, the app feed holds each as
one slot, and the stranded 'I' is in the dictionary only through Strong's 'i.e.'; a clean cut is CLEAN; a
held G1473 line reads as a pool, one with no blank tag after it as not a pool; a missing known positive
fails the controls; the database is byte-identical after. Never touches bible.db.

Run:  python tests/test_read_pool_cuts.py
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
import read_pool_cuts_20261130 as R                 # noqa: E402
from classify_split_pairs import source_verses, tokens  # noqa: E402

SRC = source_verses()
VERSES = ("Mat 25:21", "Exo 2:10", "Gen 49:8", "Psa 41:8", "Luk 12:22")
LEX = [("G2525", "appoint, make, ordain, set", "to place down (permanently), i.e. (figuratively) to designate"),
       ("G337", "kill, take up", "to take up, i.e. adopt"),
       ("G3004", "say, speak", "to say")]


import abp_app_feed as F                           # noqa: E402


@unittest.skipUnless(F.FEED_PATH.is_file(), "real feed TSV not present (gitignored)")
class ReadPoolCuts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "t.db")
        self.out = os.path.join(self.tmp.name, "out")

    def make(self, plant=True, clean=True):
        c = sqlite3.connect(self.db)
        c.executescript("""CREATE TABLE verses (id INTEGER PRIMARY KEY, book, chapter INT, verse INT);
            CREATE TABLE words (verse_id INT, position INT, english, strongs);
            CREATE TABLE abp_surface (verse_id INT, position INT, form TEXT, translit TEXT);
            CREATE TABLE lexicon (strongs, kjv_def, strongs_def);
            CREATE TABLE abp_corrections (book, chapter, verse, position, field, status, applied_at);""")
        c.executemany("INSERT INTO lexicon VALUES (?,?,?)", LEX)
        for vid, v in enumerate(VERSES, 1):
            b, ch, vs = R.ref3(v)
            c.execute("INSERT INTO verses VALUES (?,?,?,?)", (vid, b, ch, vs))
            rows = [[e, st] for e, st, _k, _r in tokens(SRC[v])]
            if plant and v == "Mat 25:21":          # live: @18 'I' G2525, @19 'will place you —' G4571
                rows[18:20] = [["I", "2525"], ["will place you —", "4571"]]
            if plant and v == "Exo 2:10":           # live: @26 'I' G337, @27 'took him up.' G846
                rows[26:28] = [["I", "337"], ["took him up.", "846"]]
            if clean and v == "Luk 12:22":          # a clean cut: 'I say' on λέγω, 'to you,' on ὑμῖν
                i = next(k for k, (e, st) in enumerate(rows) if e == "I say to you," or e.startswith("I say to you"))
                rows[i:i + 2] = [["to you,", "5213"], ["I say", "3004"]]
            for p, (e, st) in enumerate(rows):
                c.execute("INSERT INTO words VALUES (?,?,?,?)", (vid, p, e or None, st))
        c.commit()
        w, v = (c.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("words", "verses"))
        c.close()
        return w, v

    def run_read(self, counts, positives=None):
        w, v = counts
        buf = io.StringIO()
        pos = positives if positives is not None else {("Mat 25:21", "2525"), ("Exo 2:10", "337")}
        orig = R.BW._split_compounds

        def as_it_ran(rows, lex, carry=False, ren=None, refuse_helpers=True, refusals=None):
            # this read ran 11/30, before the DESIGN 9.302 refusal: the build as it was then
            return orig(rows, lex, carry, ren=ren, refuse_helpers=False, refusals=refusals)
        with mock.patch.multiple(R, WORDS_N=w, VERSES_N=v, SURFACE_N=0, ACTIVE_N=0, POSITIVES=pos), \
                mock.patch.object(R.BW, "_pronoun_sources", lambda: (None, None)), \
                mock.patch.object(R.BW, "_split_compounds", as_it_ran), \
                contextlib.redirect_stdout(buf):
            rc = R.main(["--db", self.db, "--out", self.out])
        return rc, buf.getvalue()

    def tsv(self, name):
        with open(os.path.join(self.out, name), encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))

    def test_bad_cuts_read_with_their_cause(self):
        rc, out = self.run_read(self.make())
        self.assertEqual(rc, 0, out)
        bad = {r["verse"]: r for r in self.tsv("bad.tsv")}
        self.assertEqual(sorted(bad), ["Exo 2:10", "Mat 25:21"], out)
        for v in bad.values():
            self.assertEqual(v["rebuilt_same"], "yes", v)
            self.assertEqual(v["feed"], "one slot holds the whole phrase", v)
            self.assertIn("i: only from Strong's 'i.e.'", v["dictionary"])
        self.assertIn("control, the 21 known positives all CUT, BAD: PASS", out)

    def test_whole_clean_and_held_lines(self):
        rc, out = self.run_read(self.make())
        counts = {(r["class"], r["holder_kind"]): int(r["pools"]) for r in self.tsv("counts.tsv")}
        self.assertGreater(counts.get(("WHOLE", "pronoun"), 0), 0)
        self.assertGreaterEqual(counts.get(("CUT, CLEAN", "pronoun"), 0), 1, out)
        held = {r["verse"]: r["class"] for r in self.tsv("held9.tsv")}
        self.assertEqual(len(held), 9)
        self.assertTrue(held["Gen 49:8"].startswith("WHOLE"), held["Gen 49:8"])
        self.assertTrue(held["Psa 41:8"].startswith("not a pool"), held["Psa 41:8"])
        self.assertEqual(held["Isa 29:16"], "a pool in the source, but its verse is not on live")

    def test_missing_positive_fails_and_db_unchanged(self):
        counts = self.make(plant=False)
        before = Path(self.db).read_bytes()
        rc, out = self.run_read(counts)
        self.assertEqual(rc, 2, out)
        self.assertIn("FAILED, missing", out)
        self.assertEqual(before, Path(self.db).read_bytes())


if __name__ == "__main__":
    unittest.main()
