"""Lane B's draft read (scripts/read_split_refusal_draft_20261201.py) on a throwaway bible.db whose rows ARE the
build's OFF output (Rahlfs off, a stand-in lexicon: G1473 without 'I', πρόσωπον with 'the'), dash-folded, with
Job 22:8's EU-Job22:8 cure applied at @3 as on live, and an empty BibleHub scrape. Proves: D1-D3 pass; Mat 25:21's
rows go whole onto σέ with the printed form following καταστήσω; Job 22:8's two EU rows at @3 go to superseded and
two new rows carry the cure at the phrase's new position; a live cell off the build fails D2; a wrong refused file
stops the read; the databases are byte-identical after.

Run:  python tests/test_read_split_refusal_draft.py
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
import read_split_refusal_draft_20261201 as R      # noqa: E402
import abp_app_feed as F                            # noqa: E402

LEX = [("2525", "appoint, be, conduct, make, ordain, set",
        "to place down (permanently), i.e. (figuratively) to designate, constitute, convoy"),
       ("1473", "thee, thou", "thee"),
       ("4383", "appearance, countenance, face", "the front (as being towards view), i.e. the countenance"),
       ("5100", "a, any, certain, some", "an enclitic indefinite pronoun")]
VERSES = (("Mat", 25, 21), ("Job", 22, 8))


@unittest.skipUnless(F.FEED_PATH.is_file(), "real feed TSV not present (gitignored)")
class ReadSplitRefusalDraft(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        d = self.tmp.name
        self.db, self.bh, self.out = os.path.join(d, "t.db"), os.path.join(d, "bh.db"), os.path.join(d, "out")
        b = sqlite3.connect(self.bh)
        b.execute("CREATE TABLE bh_words (book, chapter, verse, position, strongs, english, italic_words, smcap_words, "
                  "greek_pos)")
        b.commit()
        b.close()
        c = sqlite3.connect(self.db)
        c.executescript("""CREATE TABLE verses (id INTEGER PRIMARY KEY, book, chapter INT, verse INT);
            CREATE TABLE words (verse_id INT, position INT, english, english_head, strongs, strongs_base, greek_pos INT,
                                bracket_id INT, italic INT, italic_words, smcap_words, is_pn INT, morph, lemma);
            CREATE TABLE abp_surface (verse_id INT, position INT, form TEXT, translit TEXT);
            CREATE TABLE lexicon (strongs, kjv_def, strongs_def);
            CREATE TABLE abp_corrections (id INTEGER PRIMARY KEY, book, chapter, verse, position, field, source_value,
                                          corrected_value, ledger_ref, status, applied_at);""")
        c.executemany("INSERT INTO lexicon VALUES (?,?,?)", LEX)
        c.commit()
        lex = R.BW.load_lexicon(c)
        app = R.BW.AppTransplant(R.BW.abp_source_texts())
        ren, names = R.BW.build_attestation_map(), R.BW.load_name_roster()
        for vid, key in enumerate(VERSES, 1):
            c.execute("INSERT INTO verses VALUES (?,?,?,?)", (vid, *key))
            raw = next(w for ab, ch, vs, w in R.BW.iter_verses(*R.BW._abp_sources()) if (ab, ch, vs) == key)
            off = R.build_both(app, key, raw, [], lex, ren, names, None, None)[False]
            for r in off:
                c.execute("INSERT INTO words VALUES (?,?,?,?,?,?,?,?,?,?,?,0,?,?)",
                          (vid, r[0], R.fold(r[1]), r[2], r[3], R.cell("strongs_base", r[4]), r[5], r[6], r[7], r[8],
                           r[9], r[10], r[11]))
                if r[3] == "2525":
                    c.execute("INSERT INTO abp_surface VALUES (?,?,?,?)", (vid, r[0], "καταστήσω", "katastḗsō"))
        # Job 22:8: the EU cure as on live, on the row holding 'faces of some discriminated.;'
        p, eng, head = c.execute("SELECT position, english, english_head FROM words WHERE verse_id=2 AND english LIKE "
                                 "'%discriminated%'").fetchone()
        c.execute("UPDATE words SET english='faces of some;', english_head='some' WHERE verse_id=2 AND position=?", (p,))
        c.execute("INSERT INTO abp_corrections (book, chapter, verse, position, field, source_value, corrected_value, "
                  "ledger_ref, status, applied_at) VALUES ('Job',22,8,?,'english',?,'faces of some;','EU-Job22:8',"
                  "'active','ingest')", (p, eng))
        c.execute("INSERT INTO abp_corrections (book, chapter, verse, position, field, source_value, corrected_value, "
                  "ledger_ref, status, applied_at) VALUES ('Job',22,8,?,'english_head',?,'some','EU-Job22:8',"
                  "'active','ingest')", (p, head))
        c.commit()
        self.counts = tuple(c.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
                            for t in ("words", "verses", "abp_surface"))
        c.close()
        self.refused = os.path.join(d, "refused.tsv")
        with open(self.refused, "w", encoding="utf-8", newline="\n") as f:
            f.write("verse\tbuild\tkind\n" "Mat 25:21\tfeed\trefused\n" "Job 22:8\tfeed\trefused\n")

    def run_read(self, refused_sha=None):
        w, v, s = self.counts
        buf = io.StringIO()
        with mock.patch.multiple(R, WORDS_N=w, VERSES_N=v, SURFACE_N=s, ACTIVE_N=2, PROOF_VERSES=2, PROOF_ROWS=4,
                                 REFUSED_SHA=refused_sha or R.sha(self.refused)), \
                mock.patch.object(R.BW, "_pronoun_sources", lambda: (None, None)), \
                contextlib.redirect_stdout(buf):
            rc = R.main(["--db", self.db, "--out", self.out, "--refused", self.refused, "--bh", self.bh])
        return rc, buf.getvalue()

    def rows(self):
        with open(os.path.join(self.out, "rows_split_refusal.tsv"), encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))

    def test_draft(self):
        before = (Path(self.db).read_bytes(), Path(self.bh).read_bytes())
        rc, out = self.run_read()
        self.assertEqual(rc, 0, out[-4000:])
        for line in ("D1 changed rows 4 in 2 verses", "D3 every Greek word", "the rows file:"):
            self.assertIn(line, out)
        self.assertIn("set by an active correction 2", out)
        rows = self.rows()
        mat = [r for r in rows if r["verse"] == "Mat 25:21"]
        eng = {r["position"]: r["after"] for r in mat if r["column"] == "english"}
        self.assertIn("I will place you —", eng.values())
        form = [r for r in mat if r["table"] == "abp_surface"]
        self.assertEqual(len(form), 2)                         # the form leaves one row and lands on the other
        job = [r for r in rows if r["verse"] == "Job 22:8" and r["table"] == "abp_corrections"]
        self.assertEqual(sorted(r["after"] for r in job if r["before"] == "active"), ["superseded", "superseded"])
        new = {r["column"]: (r["before"], r["after"]) for r in job if r["column"].startswith("new ")}
        self.assertEqual(new["new english"], ("the faces of some discriminated.;", "the faces of some;"))
        jw = [r for r in rows if r["verse"] == "Job 22:8" and r["table"] == "words" and r["column"] == "english"]
        self.assertIn("the faces of some;", [r["after"] for r in jw])
        self.assertEqual(before, (Path(self.db).read_bytes(), Path(self.bh).read_bytes()))

    def test_live_off_the_build_fails(self):
        c = sqlite3.connect(self.db)
        c.execute("UPDATE words SET english='not the build' WHERE verse_id=1 AND position=19")
        c.commit()
        c.close()
        rc, out = self.run_read()
        self.assertEqual(rc, 2, out[-3000:])
        self.assertIn("other 1 - FAILED", out)

    def test_wrong_refused_file_stops(self):
        rc, out = self.run_read(refused_sha="0" * 64)
        self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
