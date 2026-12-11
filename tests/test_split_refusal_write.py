"""Lane B of the split refusal, the live write (scripts/apply_split_refusal_20261210.py, DESIGN 9.300-9.309), on a
throwaway database built from the rows file's own before-values. Proves: the plan reads as 9.309 pinned it; it
changes exactly the planned words cells, form slots and Job 22:8's correction rows and nothing else; undo puts every
table back byte for byte; a differing before-value, a second apply, the nightly window, a change outside the plan,
a third note on a written row and a note whose text would change each save nothing / STOP; the chain compare and the
forms read fire on a planted difference. Never touches bible.db. The word-order, phrase-gloss and cert gates read
the real corpus and are not run here (check / after on PA run them).

Run:  python tests/test_split_refusal_write.py
"""
import contextlib
import copy
import csv
import hashlib
import io
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import apply_bible_text_batch_20261122 as B          # noqa: E402
import apply_split_refusal_20261210 as A             # noqa: E402
import restore_surface_fill as RS                    # noqa: E402
from build_abp_corrections import SCHEMA             # noqa: E402

PLAN = A.load_plan()
REAL = (A.ACTIVE, A.SURFACE, A.LEDGER_N)                # before setUp patches SURFACE
OUTSIDE = ROOT / "docs" / "handoffs" / "drafts" / "SPLIT_DOUBLES" / "outside_split_redraw_20261208.tsv"
WCOLS = ["verse_id", "position", "english", "english_head", "strongs", "strongs_base", "greek_pos", "bracket_id",
         "italic", "italic_words", "smcap_words", "is_pn", "morph", "lemma", "english_head_norm"]
FILLER = {"italic": 0, "greek_pos": 1, "bracket_id": 0, "is_pn": 0}
NOTES = [("95689a29-f505-4a98-8dda-311382c54ab7", "Mat", 8, (1, 1), (7, 5)),
         ("f9b814cc-894d-41cc-ab88-7725f2fac5e3", "Rom", 9, (13, 0), (24, 11)),
         ("02ee5bb7-7859-4098-b651-73b273eaf527", "Mat", 8, (1, 1), (2, 2))]


def _outside_rows():
    with open(OUTSIDE, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))


class SplitRefusalWrite(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "t.db")
        self.notes = os.path.join(self.tmp.name, "notes.db")
        n_surface, n_words, n_verses = self.make()
        self.make_notes(NOTES)
        for obj, name, value in ((A, "SURFACE", n_surface), (A, "WORDS_N", n_words), (A, "VERSES_N", n_verses),
                                 (A, "in_window", lambda now=None: False),
                                 (A, "_gates", lambda db: None), (A, "run_cert", lambda db: None),
                                 (RS, "translit_would_change", lambda conn: [])):
            p = mock.patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)

    def make(self):
        """verses / words / abp_surface / abp_corrections / kjv_strongs / lexicon shaped like live's: the plan's rows at
        their before-values, one untouched word + form per verse, the 19 outside cells at live's values, and the
        1,826 active corrections of the pinned member list (Job 22:8 @3's two at ids 324 / 325)."""
        c = sqlite3.connect(self.db)
        c.executescript(f"""CREATE TABLE verses (id INTEGER PRIMARY KEY, book, chapter INT, verse INT, text);
            CREATE TABLE words (id INTEGER PRIMARY KEY, verse_id INT, position INT, english TEXT, english_head TEXT,
                strongs TEXT, strongs_base TEXT, greek_pos INT, bracket_id INT, italic INT, italic_words TEXT,
                smcap_words TEXT, is_pn INT, morph TEXT, lemma TEXT, english_head_norm TEXT);
            CREATE TABLE lexicon (strongs_g, lemma);
            CREATE TABLE kjv_strongs (word_id INTEGER, strongs_id TEXT);
            INSERT INTO kjv_strongs VALUES (1, 'G2316'), (2, 'G2962'), (3, 'H3068');
            CREATE TABLE abp_surface (verse_id INT, position INT, form TEXT, translit TEXT,
                                      PRIMARY KEY (verse_id, position));""")
        c.executescript(SCHEMA)
        vid = {}

        def verse(k3):
            if k3 not in vid:
                vid[k3] = c.execute("INSERT INTO verses (book, chapter, verse, text) VALUES (?,?,?,'t')", k3).lastrowid
                c.execute("INSERT INTO words (verse_id, position, english, strongs, strongs_base, italic) "
                          "VALUES (?, 999, 'other', '2532', 'G2532', 0)", (vid[k3],))
                c.execute("INSERT INTO abp_surface VALUES (?, 999, 'και', 'kai')", (vid[k3],))
            return vid[k3]
        for (k3, pos), cols in sorted(PLAN["words"].items()):
            v = verse(k3)
            row = {cn: FILLER.get(cn, "x") for cn in WCOLS[2:]}
            row.update({cn: vals[0] for cn, vals in cols.items()})
            c.execute(f"INSERT INTO words ({', '.join(WCOLS)}) VALUES ({','.join('?' * len(WCOLS))})",
                      [v, pos] + [row[cn] for cn in WCOLS[2:]])
            b = PLAN["forms"].get((k3, pos), (None, None))[0]
            if b:
                c.execute("INSERT INTO abp_surface VALUES (?,?,?,?)", (v, pos, *b))
        for r in _outside_rows():
            v = verse(B._ref(r["verse"]))
            c.execute("INSERT INTO words (verse_id, position, english, strongs, strongs_base, italic) "
                      "VALUES (?,?,'w','1','G1',0)", (v, int(r["position"])))
            c.execute(f"UPDATE words SET {r['column']}=? WHERE verse_id=? AND position=?",
                      (r["copy_of_live"], v, int(r["position"])))
        nid = 1000
        for line in A.ACTIVE_OLD.read_text(encoding="utf-8").splitlines():
            b, ch, vs, pos, fld, led = line.split("\t")
            key = (b, int(ch), int(vs), int(pos), fld, led)
            i = {("Job", 22, 8, 3, "english", "EU-Job22:8"): 324,
                 ("Job", 22, 8, 3, "english_head", "EU-Job22:8"): 325}.get(key)
            if i is None:
                i, nid = nid, nid + 1
            c.execute("""INSERT INTO abp_corrections (id, book, chapter, verse, position, field, source_value,
                         corrected_value, reason, ledger_ref, applied_at, status, created)
                         VALUES (?,?,?,?,?,?,'a','b','r',?,'ingest','active','x')""", (i, *key))
        c.commit()
        c.execute("PRAGMA journal_mode=DELETE")
        counts = [c.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("abp_surface", "words", "verses")]
        c.close()
        return counts

    def make_notes(self, notes):
        if os.path.exists(self.notes):
            os.remove(self.notes)
        c = sqlite3.connect(self.notes)
        c.execute("CREATE TABLE notes (id TEXT PRIMARY KEY, json TEXT, deleted INT DEFAULT 0)")
        for nid, bk, ch, (v0, p0), (v1, p1) in notes:
            c.execute("INSERT INTO notes VALUES (?,?,0)", (nid, json.dumps(
                {"id": nid, "body": "PRIVATE", "corpus": "abp", "translation": "abp", "book": bk, "chapter": ch,
                 "start": {"verse": v0, "pos": p0}, "end": {"verse": v1, "pos": p1}})))
        c.commit()
        c.close()

    def run_mode(self, mode, *extra):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = A.main([mode, "--db", self.db, "--notes", self.notes, *extra])
        return rc, out.getvalue()

    def tables(self, db=None):
        c = sqlite3.connect(db or self.db)
        t = {name: sorted(c.execute(f"SELECT * FROM {name}"), key=repr)
             for name in ("words", "abp_surface", "abp_corrections", "verses", "kjv_strongs")}
        c.close()
        return t

    def digest(self):
        return hashlib.sha256(repr(self.tables()).encode()).hexdigest()

    # ── the plan ────────────────────────────────────────────────────────────────
    def test_the_plan(self):
        self.assertEqual(len(PLAN["words"]), 360)
        self.assertEqual(len(PLAN["keys3"]), 177)
        self.assertEqual(sum(len(c) for c in PLAN["words"].values()), 2420)
        self.assertEqual(len(PLAN["forms"]), 327)
        self.assertEqual(PLAN["supersede"], {324: "english", 325: "english_head"})
        self.assertEqual(A.changes(PLAN), 360 + 327 + 2 + 2)
        self.assertEqual(REAL, (1826, 394382, {"SPLIT-DOUBLE": 1024, "SPLIT-DOUBLE-2": 396}))
        mat = PLAN["words"][(("Mat", 25, 21), 18)]
        self.assertEqual(mat["english"], ("I", "I will place you —"))
        self.assertEqual(mat["strongs"], ("2525", "4571"))

    def test_the_member_list_is_the_old_one_re_keyed(self):
        old = [tuple(l.split("\t")) for l in A.ACTIVE_OLD.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(A.member_lines(old, PLAN), A.ACTIVE_NEW.read_text(encoding="utf-8"))
        self.assertEqual(B.sha(A.ACTIVE_NEW), A.ACTIVE_NEW_SHA)
        self.assertEqual(B.sha(A.ACTIVE_OLD), A.ACTIVE_OLD_SHA)

    def test_a_changed_rows_file_is_refused(self):
        p = os.path.join(self.tmp.name, "rows.tsv")
        shutil.copy(A.ROWS, p)
        with open(p, "a", encoding="utf-8", newline="\n") as f:
            f.write("words\tMat 25:21\t18\tgreek_pos\t1\t2\tinteger\tchain-equal\n")
        with self.assertRaises(A.Stop):
            A.load_plan(p)                       # the pin
        with self.assertRaises(A.Stop):
            A.load_plan(p, rows_sha=None)        # greek_pos is not a column this write may change

    # ── the write ───────────────────────────────────────────────────────────────
    def test_check_apply_after_then_undo(self):
        start, t0 = self.digest(), self.tables()
        outs = {}
        for mode in ("check", "apply", "after"):
            rc, outs[mode] = self.run_mode(mode)
            self.assertEqual(rc, 0, outs[mode][-3000:])
        self.assertIn("written: 691 changes", outs["apply"])
        self.assertIn("active corrections on a written (verse, position): 2 (ids [324, 325])", outs["check"])
        self.assertEqual(outs["check"].count("the text this note covers: unchanged"), 2)
        self.assertEqual(outs["after"].count("the text this note covers: unchanged"), 2)
        self.assertIn("before sha256", outs["check"])
        self.assertIn("kjv_strongs: 3 rows", outs["check"])
        self.assertNotIn("PRIVATE", outs["check"] + outs["after"])       # a note's own text is never printed
        t1 = self.tables()
        w0, w1 = set(t0["words"]), set(t1["words"])
        self.assertEqual((len(w0 - w1), len(w1 - w0)), (360, 360))
        self.assertEqual(t0["verses"], t1["verses"])
        self.assertEqual(t0["kjv_strongs"], t1["kjv_strongs"])
        s0, s1 = set(t0["abp_surface"]), set(t1["abp_surface"])
        self.assertEqual((len(s0 - s1), len(s1 - s0), len(s0), len(s1)), (247, 247, len(s0), len(s0)))
        c = sqlite3.connect(self.db)
        st = dict(c.execute("SELECT id, status FROM abp_corrections WHERE id IN (324, 325)"))
        new = c.execute("SELECT position, field, source_value, corrected_value, status FROM abp_corrections "
                        "WHERE created='2026-12-10' ORDER BY field").fetchall()
        mat = c.execute("SELECT w.position, w.english, w.strongs FROM words w JOIN verses v ON v.id=w.verse_id "
                        "WHERE v.book='Mat' AND v.chapter=25 AND v.verse=21 AND w.position IN (18, 19) "
                        "ORDER BY w.position").fetchall()
        c.close()
        self.assertEqual(st, {324: "superseded", 325: "superseded"})
        self.assertEqual(new, [(2, "english", "the faces of some discriminated.;", "the faces of some;", "active"),
                               (2, "english_head", "discriminated", "some", "active")])
        self.assertEqual(mat, [(18, "I will place you —", "4571"), (19, None, "2525")])
        rc, out = self.run_mode("undo")
        self.assertEqual(rc, 0, out[-3000:])
        self.assertEqual(self.digest(), start)
        rc, out = self.run_mode("check")
        self.assertEqual(rc, 0, out[-3000:])

    def test_second_apply_saves_nothing(self):
        self.assertEqual(self.run_mode("apply")[0], 0)
        d = self.digest()
        rc, out = self.run_mode("apply")
        self.assertEqual(rc, 1)
        self.assertIn("starting value(s) differ", out)
        self.assertEqual(self.digest(), d)

    def test_a_differing_before_value_saves_nothing(self):
        c = sqlite3.connect(self.db)
        c.execute("UPDATE words SET english='he' WHERE rowid=(SELECT w.rowid FROM words w JOIN verses v ON v.id=w.verse_id "
                  "WHERE v.book='Mat' AND v.chapter=25 AND v.verse=21 AND w.position=18)")
        c.commit()
        c.close()
        d = self.digest()
        self.assertEqual(self.run_mode("check")[0], 1)
        rc, out = self.run_mode("apply")
        self.assertEqual(rc, 1)
        self.assertEqual(self.digest(), d)

    def test_the_window_saves_nothing(self):
        d = self.digest()
        with mock.patch.object(A, "in_window", lambda now=None: True):
            rc, out = self.run_mode("apply")
        self.assertEqual(rc, 1)
        self.assertIn("12:30-14:30", out)
        self.assertEqual(self.digest(), d)

    def test_a_change_outside_the_plan_saves_nothing(self):
        real = A._write

        def write_more(conn, plan, forward):
            real(conn, plan, forward)
            conn.execute("UPDATE words SET english='stray' WHERE position=999 AND english='other' "
                         "AND rowid=(SELECT min(rowid) FROM words WHERE position=999)")
        d = self.digest()
        with mock.patch.object(A, "_write", write_more), mock.patch.object(A, "changes", lambda plan: 692):
            rc, out = self.run_mode("apply")
        self.assertEqual(rc, 1)
        self.assertIn("outside the plan", out)
        self.assertEqual(self.digest(), d)

    def test_a_planned_rows_other_column_moving_saves_nothing(self):
        real = A._write

        def write_more(conn, plan, forward):
            real(conn, plan, forward)
            conn.execute("UPDATE words SET greek_pos=7 WHERE rowid=(SELECT w.rowid FROM words w JOIN verses v ON "
                         "v.id=w.verse_id WHERE v.book='Mat' AND v.chapter=25 AND v.verse=21 AND w.position=18)")
        d = self.digest()
        with mock.patch.object(A, "_write", write_more), mock.patch.object(A, "changes", lambda plan: 692):
            rc, out = self.run_mode("apply")
        self.assertEqual(rc, 1)
        self.assertIn("outside the plan", out)
        self.assertEqual(self.digest(), d)

    # ── notes ───────────────────────────────────────────────────────────────────
    def test_a_third_note_on_a_written_row_stops(self):
        self.make_notes(NOTES + [("aaaa", "Job", 22, (8, 0), (8, 3))])
        rc, out = self.run_mode("check")
        self.assertEqual(rc, 1)
        self.assertIn("not the two of 9.309 (5)", out)

    def test_a_note_whose_text_would_change_stops(self):
        plan = copy.deepcopy(PLAN)
        k = (("Mat", 8, 2), 12)
        plan["words"][k]["english"] = (plan["words"][k]["english"][0], "cleanse me!")
        c = B._ro(self.db)
        try:
            with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(A.Stop):
                A.check_notes(c, plan, "before", self.notes)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                A.check_notes(c, PLAN, "before", self.notes)
        finally:
            c.close()
        self.assertIn("to cleanse me.", out.getvalue())

    # ── proof reads ─────────────────────────────────────────────────────────────
    def _built(self):
        """A stand-in for the chain's output on the written copy: the written copy + the redraw's 19 outside cells."""
        b = os.path.join(self.tmp.name, "built.db")
        shutil.copy(self.db, b)
        c = sqlite3.connect(b)
        for r in _outside_rows():
            c.execute(f"UPDATE words SET {r['column']}=? WHERE verse_id=(SELECT id FROM verses WHERE book=? AND "
                      f"chapter=? AND verse=?) AND position=?", (r["after_chain"], *B._ref(r["verse"]), int(r["position"])))
        c.commit()
        c.close()
        return b

    def test_chaincompare_passes_then_fires(self):
        self.assertEqual(self.run_mode("apply")[0], 0)
        b = self._built()
        rc, out = self.run_mode("chaincompare", "--built", b, "--outside", str(OUTSIDE))
        self.assertEqual(rc, 0, out[-3000:])
        self.assertIn("INSIDE the 177 verses: cells that differ 0", out)
        self.assertIn("all present yes; any other 0", out)
        c = sqlite3.connect(b)
        c.execute("UPDATE words SET english='to' WHERE verse_id=(SELECT id FROM verses WHERE book='Mat' AND chapter=8 "
                  "AND verse=2) AND position=11")
        c.commit()
        c.close()
        rc, out = self.run_mode("chaincompare", "--built", b, "--outside", str(OUTSIDE))
        self.assertEqual(rc, 1)
        self.assertIn("INSIDE the 177 verses: cells that differ 1", out)

    def test_forms_read(self):
        self.assertEqual(self.run_mode("apply")[0], 0)
        w = os.path.join(self.tmp.name, "written.db")
        c = sqlite3.connect(w)
        c.execute("CREATE TABLE abp_surface (verse_id INTEGER, position INTEGER, form TEXT, translit TEXT)")
        c.execute(f"ATTACH DATABASE '{self.db}' AS s")
        c.execute("INSERT INTO abp_surface SELECT verse_id, position, form, translit FROM s.abp_surface")
        c.commit()
        c.execute("DETACH DATABASE s")
        c.close()
        rep = os.path.join(self.tmp.name, "report.tsv")
        with open(rep, "w", encoding="utf-8", newline="\n") as f:
            f.write("book\tchapter\tverse\told_position\tnew_position\taction\tcls\tis_pn\tform\tkey2\tkey1\tresult\t"
                    "reason\tdetail\tlexicon\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = A.main(["forms", "--written", w, "--builder", self.db, "--report", rep])
        self.assertEqual(rc, 0, out.getvalue()[-2000:])
        self.assertIn("rebuilt by the builders 327, by a placed fill slot 0, NOT rebuilt 0", out.getvalue())
        c = sqlite3.connect(self.db)
        c.execute("DELETE FROM abp_surface WHERE verse_id=(SELECT id FROM verses WHERE book='Mat' AND chapter=25 AND "
                  "verse=21) AND position=19")
        c.commit()
        c.close()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = A.main(["forms", "--written", w, "--builder", self.db, "--report", rep])
        self.assertEqual(rc, 2)
        self.assertIn("NOT rebuilt 1", out.getvalue())

    def test_digest_and_kjv_lines(self):
        rc, out = self.run_mode("digest")
        self.assertEqual(rc, 0, out)
        for t in ("words", "abp_surface", "abp_corrections", "verses", "kjv_strongs"):
            self.assertRegex(out, rf"DIGEST {t} \d+ [0-9a-f]{{64}}")
        rc, out = self.run_mode("kjv")
        self.assertIn("kjv_strongs: 3 rows, sha256 ", out)


if __name__ == "__main__":
    unittest.main()
