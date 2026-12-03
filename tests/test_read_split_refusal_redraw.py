"""Lane B's redraw read (scripts/read_split_refusal_redraw_20261203.py, DESIGN 9.305 (6)) on throwaway files: a
"copy of live", the same copy after hand-made chain steps, and the trail chain_on_copy.Trail records. Proves:
  * every difference is named by the step that made it; the one outside the verses is listed apart, not in
    B's rows file, and does not fail the read;
  * a cell a finish step changed after the build is listed with its step even when it ends equal to live
    (the ἴδιος shape: the build leaves 'his own' on the article, fix_idios_own moves it back);
  * a Greek word that changes place is followed (D3) and its printed form moves with it;
  * Job 22:8's EU-Job22:8 rows at @3 go to superseded and two new rows carry the cure where the phrase now sits;
    any other correction skipped inside the verses is a CHECK;
  * active corrections on redrawn rows and a word-spot note on them are listed; a wrong pinned file stops;
  * the databases are byte-identical after.
Run:  python tests/test_read_split_refusal_redraw.py
"""
import contextlib
import hashlib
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
import read_split_refusal_redraw_20261203 as R      # noqa: E402
import chain_on_copy as CC                           # noqa: E402
import build_words_from_abp as BW                    # noqa: E402

WCOLS = "verse_id, position, english, english_head, strongs, strongs_base, morph, lemma, italic_words, is_pn, " \
        "english_head_norm"
SRC_WORDS = [
    (1, 1, "I", "I", "2525", "G2525", "V-FAI1S", "καθίστημι", "", 0, "i"),
    (1, 2, "will place you;", "place", "4771", "G4771", "P-2AS", "σύ", "", 0, "place"),
    (1, 3, "a", "a", "1", "G1", "N", "ἄλφα", "", 0, "a"),
    (1, 4, "b", "b", "2", "G2", "N", "βῆτα", "", 0, "b"),
    (2, 3, "and the mighty;", "mighty", "3", "G3", "N", "γ", "", 0, "mighty"),
    (2, 4, None, None, "4", "G4", "V", "δ", "", 0, None),
    (3, 1, None, None, "3588", "G3588", "T-NPN", "ὁ", "", 0, None),
    (3, 2, "his own", "own", "2398", "G2398", "A-NPN", "ἴδιος", "", 0, "own"),
    (4, 1, "In", "In", "1722", "G1722", "PREP", "ἐν", "", 0, "in"),
]


def h(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def make_src(path):
    c = sqlite3.connect(str(path))
    c.executescript(f"""
        CREATE TABLE verses (id INTEGER PRIMARY KEY, book TEXT, chapter INTEGER, verse INTEGER, text TEXT);
        CREATE TABLE words (id INTEGER PRIMARY KEY, {WCOLS.replace(',', ' ,')});
        CREATE TABLE abp_surface (verse_id INTEGER, position INTEGER, form TEXT, translit TEXT);
        CREATE TABLE abp_corrections (id INTEGER PRIMARY KEY, book TEXT, chapter INTEGER, verse INTEGER,
            position INTEGER, field TEXT, source_value TEXT, corrected_value TEXT, ledger_ref TEXT, reason TEXT,
            status TEXT, applied_at TEXT);
        INSERT INTO verses VALUES (1,'Mat',25,21,'m'), (2,'Job',22,8,'j'), (3,'Joh',1,11,'o'), (4,'Gen',1,1,'g');
        INSERT INTO abp_surface VALUES (1,1,'καταστήσω','katastēsō'), (1,2,'σε','se'), (1,3,'α','a'),
                                       (1,4,'β','b');
        INSERT INTO abp_corrections VALUES
          (324,'Job',22,8,3,'english','and the mighty discriminated.;','and the mighty;','EU-Job22:8','r',
           'active','ingest'),
          (325,'Job',22,8,3,'english_head','discriminated','mighty','EU-Job22:8','r','active','ingest'),
          (400,'Mat',25,21,2,'italic_words','','you','EU-X','r','active','ingest');""")
    c.executemany(f"INSERT INTO words ({WCOLS}) VALUES ({','.join('?' * 11)})", SRC_WORDS)
    c.commit()
    c.close()


def make_chain(d, extra_skip=False):
    """built.db + trail.db: the build, then fix_idios_own, dedup (outside), the words corrections."""
    src, built = d / "src.db", d / "built.db"
    t = CC.Trail(d / "trail.db")
    s = sqlite3.connect(str(src))
    t.baseline(s)
    b = sqlite3.connect(str(built))
    s.backup(b)
    s.close()
    up = "UPDATE words SET {} WHERE verse_id=? AND position=?"
    for sets, vid, pos in [
            ("english=NULL, english_head=NULL, english_head_norm=NULL", 1, 1),
            ("english='I will place you;', english_head='I', english_head_norm='i'", 1, 2),
            ("strongs='2', strongs_base='G2', lemma='βῆτα', english='b', english_head='b', english_head_norm='b'", 1, 3),
            ("strongs='1', strongs_base='G1', lemma='ἄλφα', english='a', english_head='a', english_head_norm='a'", 1, 4),
            ("english=NULL, english_head=NULL, english_head_norm=NULL", 2, 3),
            ("english='and the mighty discriminated.;', english_head='discriminated', "
             "english_head_norm='discriminated'", 2, 4),
            ("english='his own', english_head='own', english_head_norm='own'", 3, 1),
            ("english=NULL, english_head=NULL, english_head_norm=NULL", 3, 2)]:
        b.execute(up.format(sets), (vid, pos))
    b.commit()
    steps = d / "steps"
    steps.mkdir()
    t.record(2, "2 build", 0, b, str(steps / "02.out"))
    b.execute(up.format("english=NULL, english_head=NULL, english_head_norm=NULL"), (3, 1))
    b.execute(up.format("english='his own', english_head='own', english_head_norm='own'"), (3, 2))
    b.commit()
    t.record(3, "3.09 fix_idios_own.py", 0, b, str(steps / "03.out"))
    b.execute(up.format("english='in'"), (4, 1))
    b.commit()
    t.record(4, "3.10 dedup_words.py", 0, b, str(steps / "04.out"))
    lines = ["  !! SKIP Job 22:8 pos 3 english: cell ''… matches NEITHER source NOR corrected",
             "  !! SKIP Job 22:8 pos 3 english_head: cell ''… matches NEITHER source NOR corrected",
             "  !! SKIP Gen 1:1 pos 9 english: 0 matching slot(s) — expected exactly 1"]
    if extra_skip:
        lines.append("  !! SKIP Mat 25:21 pos 2 italic_words: cell ''… matches NEITHER source NOR corrected")
    out = steps / "05.out"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    t.record(5, "3.15 apply_abp_corrections.py --apply --only words", 1, b, str(out))
    b.close()
    assert t.compact({1, 2, 3})[0] == 0          # nothing outside ends as the copy had it
    t.db.close()


class Redraw(unittest.TestCase):
    def run_read(self, extra_skip=False, wrong_pin=False):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        make_src(d / "src.db")
        make_chain(d, extra_skip)
        (d / "refused.tsv").write_text("verse\tbuild\tkind\nMat 25:21\tON\trefused\nJob 22:8\tON\trefused\n"
                                       "Joh 1:11\tON\trefused\nAct 1:1\tON\texempt\n", encoding="utf-8")
        (d / "proof.tsv").write_text("verse\tposition\nMat 25:21\t1\nMat 25:21\t2\nJoh 1:11\t1\nJob 22:8\t3\n",
                                     encoding="utf-8")
        nc = sqlite3.connect(str(d / "notes.db"))
        nc.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, json TEXT, deleted INTEGER)")
        nc.execute("INSERT INTO notes VALUES (7, ?, 0)", (json.dumps(
            {"book": "Mat", "chapter": 25, "start": {"verse": 21, "pos": 2}, "end": {"verse": 21, "pos": 2}}),))
        nc.execute("INSERT INTO notes VALUES (8, ?, 1)", (json.dumps(
            {"book": "Mat", "chapter": 25, "start": {"verse": 21, "pos": 1}, "end": {"verse": 21, "pos": 1}}),))
        nc.commit()
        nc.close()
        before = {p: h(d / p) for p in ("src.db", "built.db", "notes.db", "trail.db")}
        pin = "0" * 64 if wrong_pin else h(d / "refused.tsv")
        buf = io.StringIO()
        with mock.patch.object(R, "REFUSED_SHA", pin), mock.patch.object(R, "PROOF_ROWS_SHA", h(d / "proof.tsv")), \
                mock.patch.object(R, "VERSES_N", 3), contextlib.redirect_stdout(buf):
            rc = R.main(["--src", str(d / "src.db"), "--built", str(d / "built.db"), "--trail", str(d / "trail.db"),
                         "--out", str(d / "out"), "--refused", str(d / "refused.tsv"),
                         "--proof-rows", str(d / "proof.tsv"), "--notes", str(d / "notes.db"),
                         "--live", str(d / "live.db")])
        after = {p: h(d / p) for p in before}
        self.assertEqual(before, after)
        return rc, buf.getvalue(), d / "out"

    def tearDown(self):
        self.tmp.cleanup()

    def tsv(self, path):
        rows = Path(path).read_text(encoding="utf-8").splitlines()
        return [r.split("\t") for r in rows[1:]]

    def test_the_redraw(self):
        rc, out, o = self.run_read()
        self.assertEqual(rc, 0, out)
        self.assertIn("REDRAW READ CHECKS: PASS", out)
        # outside: Gen 1:1, its own item, named by its step, not in B's rows file
        outside = self.tsv(o / "outside.tsv")
        self.assertEqual([(r[1], r[2], r[3], r[6]) for r in outside], [("Gen 1:1", "1", "english", "3.10 dedup_words.py")])
        rows = self.tsv(o / "rows_split_refusal_redraw.tsv")
        self.assertFalse([r for r in rows if r[1] == "Gen 1:1"])
        # ἴδιος: equal to live at the end, still listed with fix_idios_own
        cc = self.tsv(o / "chain_changed.tsv")
        joh = sorted((r[1], r[2], r[5], r[6]) for r in cc if r[0] == "Joh 1:11")
        self.assertIn(("1", "english", "3.09 fix_idios_own.py", "yes"), joh)
        self.assertIn(("2", "english", "3.09 fix_idios_own.py", "yes"), joh)
        self.assertIn("fix_idios_own among them: 1 verses: Joh 1:11", out)
        self.assertFalse([r for r in rows if r[1] == "Joh 1:11"])
        # D3 + forms
        self.assertIn("D3 every Greek word on a redrawn row followed to its new position: 6 of 6 - PASS", out)
        forms = {(r[2], r[4], r[5]) for r in rows if r[0] == "abp_surface"}
        self.assertEqual(forms, {("3", "α|a", "β|b"), ("4", "β|b", "α|a")})
        greek = {(r[2], r[3], r[7]) for r in rows if r[0] == "words" and r[1] == "Mat 25:21" and r[3] == "strongs"}
        self.assertEqual(greek, {("3", "strongs", "chain-equal (moves with its Greek word)"),
                                 ("4", "strongs", "chain-equal (moves with its Greek word)")})
        # Job 22:8 re-key
        rk = [r for r in rows if r[0] == "abp_corrections"]
        self.assertEqual(sorted((r[2], r[3], r[4], r[5]) for r in rk if r[5] == "superseded"),
                         [("3", "id 324 english", "active", "superseded"),
                          ("3", "id 325 english_head", "active", "superseded")])
        head = BW._head_word("and the mighty;", None)
        self.assertIn(("4", "new english", "and the mighty discriminated.;", "and the mighty;"),
                      {(r[2], r[3], r[4], r[5]) for r in rk})
        self.assertIn(("4", "new english_head", "discriminated", head), {(r[2], r[3], r[4], r[5]) for r in rk})
        job4 = {r[3]: r[5] for r in rows if r[0] == "words" and r[1] == "Job 22:8" and r[2] == "4"}
        self.assertEqual(job4["english"], "and the mighty;")
        self.assertEqual(job4["english_head"], head)
        # corrections + notes listed; the outside skip is shown as OUTSIDE
        self.assertIn("id 400 Mat 25:21 @2 italic_words [EU-X]", out)
        self.assertIn("[OUTSIDE] !! SKIP Gen 1:1 pos 9 english", out)
        self.assertIn("note 7: Mat 25:21 from 21@2 to 21@2; redrawn rows in its span: [2]", out)
        self.assertNotIn("note 8", out)
        self.assertIn("the re-proof's only 1 [(('Joh', 1, 11), 1)]", out)

    def test_another_skip_inside_is_a_check(self):
        rc, out, _o = self.run_read(extra_skip=True)
        self.assertEqual(rc, 2)
        self.assertIn("nothing re-keyed; CHECK", out)

    def test_a_wrong_pinned_file_stops(self):
        rc, out, _o = self.run_read(wrong_pin=True)
        self.assertEqual(rc, 1)
        self.assertIn("is not the pinned file", out)


if __name__ == "__main__":
    unittest.main(verbosity=1)
