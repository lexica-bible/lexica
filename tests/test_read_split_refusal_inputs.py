"""Lane B's input read (scripts/read_split_refusal_inputs_20261201.py) on a throwaway bible.db + notes.db, the
real build over the named verse with a stand-in lexicon (G1473 given σέ's dictionary, without 'I'). Proves: Mat
25:21's two changed rows are found; live vs the OFF build counts the dash fold apart and lists the rest; the
printed form, a correction and a word-spot note on the changed rows are counted; a wrong refused file stops the
read; both databases are byte-identical after. Never touches bible.db or notes.db.

Run:  python tests/test_read_split_refusal_inputs.py
"""
import contextlib
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import read_split_refusal_inputs_20261201 as R      # noqa: E402
import abp_app_feed as F                             # noqa: E402
from classify_split_pairs import source_verses, tokens  # noqa: E402

SRC = source_verses()
LEX = [("2525", "appoint, be, conduct, make, ordain, set",
        "to place down (permanently), i.e. (figuratively) to designate, constitute, convoy"),
       ("1473", "thee, thou", "thee")]


@unittest.skipUnless(F.FEED_PATH.is_file(), "real feed TSV not present (gitignored)")
class ReadSplitRefusalInputs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        d = self.tmp.name
        self.db, self.notes, self.out = os.path.join(d, "t.db"), os.path.join(d, "n.db"), os.path.join(d, "out")
        c = sqlite3.connect(self.db)
        c.executescript("""CREATE TABLE verses (id INTEGER PRIMARY KEY, book, chapter INT, verse INT);
            CREATE TABLE words (verse_id INT, position INT, english, english_head, strongs, strongs_base, greek_pos INT,
                                bracket_id INT, italic INT, italic_words, smcap_words, is_pn INT, morph, lemma);
            CREATE TABLE abp_surface (verse_id INT, position INT, form TEXT, translit TEXT);
            CREATE TABLE lexicon (strongs, kjv_def, strongs_def);
            CREATE TABLE abp_corrections (book, chapter, verse, position, field, source_value, corrected_value,
                                          ledger_ref, status, applied_at);
            CREATE TABLE pn_slot_binding (book INTEGER, chapter INTEGER, verse INTEGER, position INTEGER, name TEXT,
                                          entity_uniq TEXT);""")
        c.executemany("INSERT INTO lexicon VALUES (?,?,?)", LEX)
        c.execute("INSERT INTO verses VALUES (1, 'Mat', 25, 21)")
        rows = [[e, st] for e, st, _k, _r in tokens(SRC["Mat 25:21"])]
        rows[18:20] = [["I", "2525"], ["will place you —", "4571"]]
        for p, (e, st) in enumerate(rows):
            c.execute("INSERT INTO words VALUES (1,?,?,?,?,?,NULL,NULL,0,'','',0,NULL,NULL)",
                      (p, e or None, e or None, st, "G" + st.split(".")[0] if st else ""))
        c.execute("INSERT INTO abp_surface VALUES (1, 18, 'καταστήσω', 'katastḗsō')")
        c.execute("INSERT INTO abp_corrections VALUES ('Mat', 25, 21, 19, 'english', 'x', 'y', 'TEST-1', 'active', 'ingest')")
        c.commit()
        self.counts = tuple(c.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("words", "verses"))
        c.close()
        n = sqlite3.connect(self.notes)
        n.execute("CREATE TABLE notes (code TEXT, id TEXT, json TEXT, updated TEXT, deleted INTEGER)")
        n.execute("INSERT INTO notes VALUES ('u', '1', ?, 't', 0)",
                  (json.dumps({"corpus": "abp", "book": "Mat", "chapter": 25, "start": {"verse": 21, "pos": 19},
                               "end": {"verse": 21, "pos": 19}}),))
        n.commit()
        n.close()
        self.refused = os.path.join(d, "refused.tsv")
        with open(self.refused, "w", encoding="utf-8", newline="\n") as f:
            f.write("verse\tbuild\tkind\tholder_pos\tholder_num\tholder_before\tholder_after_old\treceiver_pos\t"
                    "receiver_num\treceived_old\n")
            f.write("Mat 25:21\tfeed\trefused\t19\t4571\tI will place you --\twill place you --\t18\t2525\tI\n")

    def run_read(self, refused_sha=None):
        w, v = self.counts
        buf = io.StringIO()
        with mock.patch.multiple(R, WORDS_N=w, VERSES_N=v, SURFACE_N=1, ACTIVE_N=1, PROOF_VERSES=1, PROOF_ROWS=2,
                                 REFUSED_SHA=refused_sha or R.sha(self.refused)), \
                mock.patch.object(R.BW, "_pronoun_sources", lambda: (None, None)), \
                contextlib.redirect_stdout(buf):
            rc = R.main(["--db", self.db, "--notes", self.notes, "--out", self.out, "--refused", self.refused])
        return rc, buf.getvalue()

    def test_inputs(self):
        before = (Path(self.db).read_bytes(), Path(self.notes).read_bytes())
        rc, out = self.run_read()
        self.assertEqual(rc, 0, out[-3000:])
        self.assertIn("changed rows 2 in 1 verses", out)
        self.assertIn("dash-fold only 1", out)
        self.assertIn("printed forms 1; corrections (every ledger and status) 1", out)
        self.assertIn("active corrections keyed to a changed row: 1", out)
        self.assertIn("word-spot 1, whole-verse 0", out)
        self.assertEqual(before, (Path(self.db).read_bytes(), Path(self.notes).read_bytes()))

    def test_wrong_refused_file_stops(self):
        rc, out = self.run_read(refused_sha="0" * 64)
        self.assertEqual(rc, 1)
        self.assertIn("is not the lane-A proof's refused.tsv", out)


if __name__ == "__main__":
    unittest.main()
