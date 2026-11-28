"""The read of the 229 not-detected cut tags (scripts/read_split_not_detected_20261128.py), on a throwaway
database built from abp_texts' own tokens for the 230 lines' verses. Proves: every line lines up when live
holds the build's rows; the 2Sa 3:35 control passes only as written 11/28; each other verdict fires on a
row made to fit it; a pronoun-retagged row still counts; live counts off the last read fail the controls;
the database is opened read-only and is byte-identical after. Never touches bible.db.

Run:  python tests/test_read_split_not_detected.py
"""
import contextlib
import csv
import hashlib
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
import read_split_not_detected_20261128 as R       # noqa: E402
from classify_split_pairs import source_verses, tokens  # noqa: E402

ENTRIES = R.load_entries()


class ReadNotDetected(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "t.db")
        self.out = os.path.join(self.tmp.name, "out")
        self.make()

    def make(self):
        """One words row per source token (the build's positions), number and English as the build emits them;
        a form on every numbered row; 2Sa 3:35 as written 11/28; counts patched to the stand-in's own."""
        src = source_verses()
        c = sqlite3.connect(self.db)
        c.executescript("""CREATE TABLE verses (id INTEGER PRIMARY KEY, book, chapter INT, verse INT);
            CREATE TABLE words (verse_id INT, position INT, english, english_head, strongs, strongs_base,
                                greek_pos INT, bracket_id INT, italic INT, italic_words);
            CREATE TABLE abp_surface (verse_id INT, position INT, form TEXT, translit TEXT);
            CREATE TABLE abp_corrections (book, chapter, verse, position, field, source_value, corrected_value,
                                          status, applied_at, ledger_ref);""")
        self.vid = {}
        for i, v in enumerate(sorted({e["verse"] for e in ENTRIES}), 1):
            b, ch, vs = R.ref3(v)
            c.execute("INSERT INTO verses VALUES (?,?,?,?)", (i, b, ch, vs))
            self.vid[v] = i
            for p, (eng, st, _k, _raw) in enumerate(tokens(src[v])):
                num = "" if st in ("", "*") else st
                c.execute("INSERT INTO words VALUES (?,?,?,?,?,?,?,?,0,'')",
                          (i, p, eng, eng, num, "G" + num.split(".")[0] if num else "", None, None))
                if num:
                    c.execute("INSERT INTO abp_surface VALUES (?,?,?,?)", (i, p, "λογος", "logos"))
        v = self.vid["2Sa 3:35"]
        for p in R.CONTROL_STRIP:
            c.execute("UPDATE words SET strongs='', strongs_base='' WHERE verse_id=? AND position=?", (v, p))
            c.execute("DELETE FROM abp_surface WHERE verse_id=? AND position=?", (v, p))
            for f, s in (("strongs", "4018.4"), ("strongs_base", "G4018")):
                c.execute("INSERT INTO abp_corrections VALUES ('2Sa',3,35,?,?,?,'','active','ingest','SPLIT-DOUBLE')",
                          (p, f, s))
        c.execute("UPDATE abp_surface SET form=? WHERE verse_id=? AND position=?", (R.CONTROL_FORM, v, R.CONTROL_KEEP))
        c.commit()
        self.counts = tuple(c.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("words", "verses", "abp_surface"))
        c.close()

    def run_read(self, counts=None):
        w, v, s = counts or self.counts
        buf = io.StringIO()
        with mock.patch.multiple(R, WORDS_N=w, VERSES_N=v, SURFACE_N=s, ACTIVE_N=4), \
                mock.patch.object(sys, "argv", ["r", "--db", self.db, "--out", self.out]), \
                contextlib.redirect_stdout(buf), self.assertRaises(SystemExit) as cm:
            R.main()
        with open(os.path.join(self.out, "entries.tsv"), encoding="utf-8", newline="") as f:
            ent = {(r["verse"], r["source_position"]): r for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE)}
        return cm.exception.code, buf.getvalue(), ent

    def edit(self, sql, args):
        c = sqlite3.connect(self.db)
        c.execute(sql, args)
        c.commit()
        c.close()

    def test_all_line_up_and_control_passes(self):
        before = hashlib.sha256(Path(self.db).read_bytes()).hexdigest()
        code, out, ent = self.run_read()
        self.assertEqual(code, 0, out)
        self.assertIn("control, 2Sa 3:35 G4018.4 (written 11/28): ONE ROW LEFT", out)
        self.assertIn("NOT-DETECTED READ CONTROLS: PASS", out)
        verdicts = {k: r["verdict"] for k, r in ent.items()}
        self.assertEqual(len(verdicts), 230)
        self.assertEqual(verdicts.pop(("2Sa 3:35", "5")), "ONE ROW LEFT")
        self.assertEqual(set(verdicts.values()), {"LINES UP"})
        self.assertEqual(hashlib.sha256(Path(self.db).read_bytes()).hexdigest(), before)
        with open(os.path.join(self.out, "rows.tsv"), encoding="utf-8") as f:
            self.assertEqual(sum(1 for _ in f) - 1, sum(len(e["pieces"]) for e in ENTRIES))

    def test_each_verdict_fires(self):
        e1 = next(e for e in ENTRIES if e["verse"] == "1Ki 1:1")          # they put | around, G4016 @9
        e2 = next(e for e in ENTRIES if e["verse"] == "1Ki 14:15")        # provoking | to anger, G3949 @41
        e3 = next(e for e in ENTRIES if e["verse"] == "1Ki 16:2")         # led | into sin, G1814.2 @22
        v1, v2, v3 = (self.vid[e["verse"]] for e in (e1, e2, e3))
        self.edit("UPDATE words SET english='moved' WHERE verse_id=? AND position=?", (v1, e1["pos"]))
        self.edit("UPDATE words SET strongs='', strongs_base='' WHERE verse_id=? AND position=?", (v2, e2["pos"]))
        self.edit("UPDATE words SET strongs='1814', strongs_base='G1814' WHERE verse_id=? AND position=?",
                  (v3, e3["pos"] + 1))      # the base number only: the dotted rule says it is NOT the line's number
        self.edit("UPDATE words SET strongs='1814', strongs_base='G1814' WHERE verse_id=? AND position=?", (v3, e3["pos"]))
        code, out, ent = self.run_read()
        self.assertEqual(code, 0, out)
        self.assertEqual(ent[("1Ki 1:1", str(e1["pos"]))]["verdict"], "LINES UP, ENGLISH DIFFERS")
        self.assertEqual(ent[("1Ki 14:15", str(e2["pos"]))]["verdict"], "ONE ROW LEFT")
        self.assertEqual(ent[("1Ki 16:2", str(e3["pos"]))]["verdict"], "DOES NOT LINE UP")
        for v in ("#%d 1Ki 1:1" % e1["n"], "#%d 1Ki 14:15" % e2["n"], "#%d 1Ki 16:2" % e3["n"]):
            self.assertIn(v, out)

    def test_pronoun_family_counts(self):
        e = next(e for e in ENTRIES if e["number"] == "1473")
        self.edit("UPDATE words SET strongs='846', strongs_base='G846' WHERE verse_id=? AND position BETWEEN ? AND ?",
                  (self.vid[e["verse"]], e["pos"], e["pos"] + len(e["pieces"]) - 1))
        code, out, ent = self.run_read()
        self.assertEqual(code, 0, out)
        self.assertEqual(ent[(e["verse"], str(e["pos"]))]["verdict"], "LINES UP")
        self.assertIn("'846'", out)

    def test_bad_base_cell_does_not_count(self):
        e = next(e for e in ENTRIES if e["verse"] == "1Ki 1:1")
        self.edit("UPDATE words SET strongs_base='4016' WHERE verse_id=? AND position=?", (self.vid[e["verse"]], e["pos"]))
        _code, _out, ent = self.run_read()
        self.assertEqual(ent[("1Ki 1:1", str(e["pos"]))]["verdict"], "ONE ROW LEFT")

    def test_control_fails_if_not_written(self):
        v = self.vid["2Sa 3:35"]
        self.edit("UPDATE words SET strongs='4018.4', strongs_base='G4018' WHERE verse_id=? AND position=5", (v,))
        code, out, _ent = self.run_read()
        self.assertEqual(code, 2, out)
        self.assertIn("FAILED - do not trust the read", out)

    def test_counts_off_fail(self):
        w, v, s = self.counts
        code, out, _ent = self.run_read((w + 1, v, s))
        self.assertEqual(code, 2, out)
        self.assertIn("NOT as last read", out)

    def test_input_pin(self):
        with mock.patch.object(R, "ND_SHA", "0" * 64), self.assertRaises(R.Stop):
            R.load_entries()


if __name__ == "__main__":
    unittest.main()
