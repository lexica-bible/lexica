"""The proof entry point scripts/chain_on_copy.py and its live guard scripts/live_guard/sitecustomize.py
(DESIGN 9.305 (5)). Proves, on throwaway files only:
  * the finish list equals finish_rebuild.sh's run lines, in order (a changed file stops the entry point);
  * every chain step is a script in scripts/ and is handed the copy's path as its first argument;
  * the guard refuses the "live" file by plain path, file: URI (read-only included), another spelling and a hard
    link, and lets any other file open;
  * the canary fires: with the guard in the child it passes; with the guard left out of the child it STOPS
    (a known positive - the canary is not a pass-through);
  * main() refuses a --src named bible.db and a --src that is the live file, before anything runs;
  * the trail records, per step, exactly the words and verses keys that step changed, as the step left them.
Run:  python tests/test_chain_on_copy.py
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
import chain_on_copy as CC                     # noqa: E402

REAL_CONNECT = sqlite3.connect


@contextlib.contextmanager
def guard_installed(live):
    g = CC.load_guard()
    try:
        g.install(str(live))
        yield g
    finally:
        sqlite3.connect = REAL_CONNECT
        sqlite3.dbapi2.connect = REAL_CONNECT


def make_db(path):
    c = REAL_CONNECT(str(path))
    c.executescript("""CREATE TABLE words (id INTEGER PRIMARY KEY, verse_id INTEGER, position INTEGER,
                                          english TEXT, strongs TEXT);
                       CREATE TABLE verses (id INTEGER PRIMARY KEY, book TEXT, chapter INTEGER, verse INTEGER,
                                            text TEXT);
                       INSERT INTO verses VALUES (1,'Mat',25,21,'old'), (2,'Gen',1,1,'In');
                       INSERT INTO words (verse_id, position, english, strongs) VALUES
                         (1,1,'I','2525'), (1,2,'will place you;','4771'), (2,1,'In','1722');""")
    c.commit()
    c.close()


class FinishList(unittest.TestCase):
    def test_list_equals_the_file(self):
        self.assertEqual(CC.finish_steps_in_file(), CC.FINISH_STEPS)
        self.assertEqual(len(CC.FINISH_STEPS), 15)

    def test_a_changed_file_stops(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "finish_rebuild.sh"
            p.write_text('run python3 scripts/import_tipnr.py "${DB}"\nrun python3 scripts/x.py bible.db\n',
                         encoding="utf-8")
            with self.assertRaises(CC.Stop):
                CC.finish_steps_in_file(p)
            p.write_text('run python3 scripts/import_tipnr.py "${DB}"\n', encoding="utf-8")
            self.assertNotEqual(CC.finish_steps_in_file(p), CC.FINISH_STEPS)

    def test_every_step_is_a_script_given_the_copy(self):
        out = Path("/x/run")
        steps = CC.chain(out, Path("/x/bh_scrape.db"), "py3", "venv")
        labels = [s[0] for s in steps]
        for want in ("8b.0 dry", "8b.0", "8b.1 dry", "8b.1", "8b.2 dry", "8b.2", "8b.2a", "8b.3 identity",
                     "8b.3 binding", "11"):
            self.assertIn(want, labels)
        for label, py, script, args, kind in steps:
            self.assertTrue((ROOT / "scripts" / script).is_file(), script)
            self.assertNotIn("bible.db", " ".join(args), label)
            self.assertIn(kind, ("go", "stop", "lane3"))
        with tempfile.TemporaryDirectory() as d, mock.patch.object(CC.subprocess, "run") as run:
            run.return_value = mock.Mock(returncode=0)
            (Path(d) / "steps").mkdir()
            CC.run_step(5, "3.01 import_tipnr.py", "py3", "import_tipnr.py", [], Path(d) / "built.db", Path(d), {})
            cmd = run.call_args[0][0]
            self.assertEqual(cmd[2], str(Path(d) / "built.db"))     # the copy, first argument


class Guard(unittest.TestCase):
    def test_refuses_live_in_every_spelling(self):
        with tempfile.TemporaryDirectory() as d:
            live = Path(d) / "live.db"
            other = Path(d) / "other.db"
            make_db(live)
            make_db(other)
            hard = Path(d) / "hard.db"
            os.link(live, hard)
            with guard_installed(live) as g:
                for form, uri in ((str(live), False), (f"file:{live}?mode=ro", True), (f"file:{live}", True),
                                  (os.path.join(d, ".", "live.db"), False), (str(hard), False)):
                    with self.assertRaises(sqlite3.OperationalError) as e:
                        sqlite3.connect(form, uri=uri)
                    self.assertIn(g.MARK, str(e.exception))
                c = sqlite3.connect(str(other))
                self.assertEqual(c.execute("SELECT count(*) FROM words").fetchone()[0], 3)
                c.close()
                sqlite3.connect(":memory:").close()

    def test_canary_passes_with_the_guard_and_stops_without(self):
        with tempfile.TemporaryDirectory() as d:
            live = Path(d) / "live.db"
            make_db(live)
            g = CC.load_guard()
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    CC.fire_guard(g, live, [sys.executable])
                real_env = CC.child_env

                def no_guard(lv):
                    e = real_env(lv)
                    e.pop("LEXICA_LIVE_GUARD")
                    return e
                with mock.patch.object(CC, "child_env", no_guard):
                    with self.assertRaises(CC.Stop) as e:
                        CC.fire_guard(g, live, [sys.executable])
                self.assertIn("OPENED", str(e.exception))
            finally:
                sqlite3.connect = REAL_CONNECT
                sqlite3.dbapi2.connect = REAL_CONNECT


class Refusals(unittest.TestCase):
    def run_main(self, src, live, d):
        bh = Path(d) / "bh_scrape.db"
        bh.write_bytes(b"")
        keep = Path(d) / "keep.tsv"
        keep.write_text("verse\nMat 25:21\n", encoding="utf-8")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = CC.main(["--src", str(src), "--bh", str(bh), "--out", str(Path(d) / "run"), "--live", str(live),
                          "--venv-py", sys.executable, "--keep-verses", str(keep)])
        return rc, buf.getvalue()

    def test_src_named_bible_db_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            live = Path(d) / "live.db"
            make_db(live)
            (Path(d) / "sub").mkdir()
            src = Path(d) / "sub" / "bible.db"
            make_db(src)
            rc, out = self.run_main(src, live, d)
            self.assertEqual(rc, 1)
            self.assertIn("Nothing ran", out)
            self.assertFalse((Path(d) / "run").exists())

    def test_src_that_is_live_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            live = Path(d) / "live.db"
            make_db(live)
            rc, out = self.run_main(live, live, d)
            self.assertEqual(rc, 1)
            self.assertIn("Nothing ran", out)


class TrailRecords(unittest.TestCase):
    def test_each_step_records_what_it_changed(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "built.db"
            make_db(db)
            t = CC.Trail(Path(d) / "trail.db")
            c = REAL_CONNECT(str(db))
            t.baseline(c)
            c.execute("UPDATE words SET english=NULL WHERE verse_id=1 AND position=1")
            c.execute("UPDATE words SET english='I will place you;' WHERE verse_id=1 AND position=2")
            c.commit()
            ch = t.record(2, "2 build", 0, c, "x")
            self.assertEqual(ch, {"words": 2, "verses": 0})
            c.execute("UPDATE verses SET text='new' WHERE id=1")
            c.execute("DELETE FROM words WHERE verse_id=2")
            c.commit()
            ch = t.record(3, "3.09 fix_idios_own.py", 0, c, "y")
            self.assertEqual(ch, {"words": 1, "verses": 1})
            c.close()
            rows = t.db.execute("SELECT n, kind, vid, pos, rows FROM trail ORDER BY n, kind, vid, pos").fetchall()
            t.db.close()
            self.assertEqual([(r[0], r[1], r[2], r[3]) for r in rows],
                             [(2, "words", 1, 1), (2, "words", 1, 2), (3, "verses", 1, None), (3, "words", 2, 1)])
            self.assertEqual(CC.unpack(rows[1][4]), [[1, 2, "I will place you;", "4771"]])
            self.assertIsNone(rows[3][4])                              # gone
            self.assertEqual(CC.unpack(rows[2][4]), [["Mat", 25, 21, "new"]])

    def test_compaction_drops_only_round_trips_outside(self):
        """A column emptied by one step and refilled by a later one (english_head_norm's shape) is no difference:
        dropped outside the kept verses, kept inside them; a real difference is kept everywhere."""
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "built.db"
            make_db(db)
            c = REAL_CONNECT(str(db))
            c.execute("INSERT INTO verses VALUES (3,'Joh',1,11,'o')")
            c.execute("INSERT INTO words (verse_id, position, english, strongs) VALUES (3,1,'his own','2398')")
            c.commit()
            self.assertEqual(CC.keep_verse_ids(c, self.keep(d, "Mat 25:21")), {1})
            with self.assertRaises(CC.Stop):
                CC.keep_verse_ids(c, self.keep(d, "Rev 99:1"))
            t = CC.Trail(Path(d) / "trail.db")
            t.baseline(c)
            c.execute("UPDATE words SET english=NULL")
            c.commit()
            t.record(2, "2 build", 0, c, "x")
            c.execute("UPDATE words SET english='his own' WHERE verse_id=3")
            c.execute("UPDATE words SET english='I' WHERE verse_id=1 AND position=1")
            c.execute("UPDATE words SET english='will place you;' WHERE verse_id=1 AND position=2")
            c.execute("UPDATE words SET english='in' WHERE verse_id=2")
            c.commit()
            t.record(3, "11", 0, c, "y")
            c.close()
            dk, kk, rb, ra = t.compact({1})
            keys = sorted(set(t.db.execute("SELECT vid, pos FROM trail").fetchall()))
            t.db.close()
            self.assertEqual((dk, kk, rb, ra), (1, 3, 8, 6))
            self.assertEqual(keys, [(1, 1), (1, 2), (2, 1)])           # Joh 1:11 round trip dropped

    def keep(self, d, verse):
        p = Path(d) / "keep.tsv"
        p.write_text(f"verse\tkind\n{verse}\trefused\n", encoding="utf-8")
        return p

    def test_a_column_change_stops(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "built.db"
            make_db(db)
            t = CC.Trail(Path(d) / "trail.db")
            c = REAL_CONNECT(str(db))
            t.baseline(c)
            c.execute("ALTER TABLE words ADD COLUMN extra TEXT")
            c.commit()
            with self.assertRaises(CC.Stop):
                t.record(2, "2 build", 0, c, "x")
            c.close()
            t.db.close()


if __name__ == "__main__":
    unittest.main(verbosity=1)
