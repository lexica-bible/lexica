#!/usr/bin/env python3
"""Locks DESIGN sec 9.308 (3): restore_frozen_pn.py's ABPTAG branch (the sec 9.96 hand restore,
folded into 8b.1). Synthetic dbs only; no live data.

  A1  the pinned file is the one in code (sha), 16 rows, the sec 9.96 keys, and its
      before -> record pairs are the 11/6 block's.
  A2  fresh build: the pinned rows at their before value are restored to the record
      (dry run writes nothing); retire_hebrew_identity's abp-tag check then passes.
  A3  already at the record: no-op, exit 0 (live's state).
  A4  RED - english, strongs, an unexpected strongs_base, a missing words row, or an
      identity row that is not abp-tag/record each HALT and write nothing (the
      non-abp-tag restore included).
  A5  an abp-tag row NOT in the pinned file is never touched (8b.2 still halts on it).

Run:  python tests/test_restore_abptag.py
"""
import csv
import hashlib
import os
import sqlite3
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
RESTORE = os.path.join(HERE, "..", "scripts", "restore_frozen_pn.py")
PINNED = os.path.join(HERE, "fixtures", "edition_upgrade", "abptag_restore_20261106.tsv")
HEAD = ("verse_id", "position", "ref", "english", "strongs", "before", "record")
# sec 9.96's 16 keys, as the 11/6 block named them
ABPTAG16 = ((21270, 1), (23928, 2), (24148, 16), (24461, 2), (24627, 9), (25170, 6), (25225, 0),
            (25374, 19), (25553, 12), (26424, 2), (27237, 1), (28665, 6), (29083, 13), (29141, 13),
            (29142, 0), (31003, 4))

# synthetic: (vid, pos, ref, english, strongs, before, record)
PIN = [(1, 1, "X 1:1", "Silvanus,", "*", "G4610", "G4609"),
       (1, 3, "X 1:1", "Justus,)", "*", "*", "G2459")]


def write_pin(path, rows=PIN):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\t".join(HEAD) + "\n")
        for r in rows:
            f.write("\t".join(str(x) for x in r) + "\n")


def make_db(path, words=None, ident=None):
    """words: (vid, pos, english, strongs, strongs_base); ident: (vid, pos, greek, source, heb)."""
    if words is None:
        words = [(1, 1, "Silvanus,", "*", "G4610"), (1, 2, "Saul", "*", "H9999"),
                 (1, 3, "Justus,)", "*", "*"), (1, 4, "Paul", "*", "G9")]
    if ident is None:
        ident = [(1, 1, "G4609", "abp-tag", None), (1, 2, "G4549", "tipnr", "H7586"),
                 (1, 3, "G2459", "abp-tag", None), (1, 4, "G3972", "abp-tag", None)]
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE words (verse_id INT, position INT, english TEXT, english_head TEXT, "
              "strongs TEXT, strongs_base TEXT)")
    c.execute("CREATE TABLE pn_greek_identity (verse_id INT, position INT, greek_strongs TEXT, "
              "greek_lemma TEXT, source TEXT, hebrew_base TEXT, PRIMARY KEY (verse_id, position))")
    c.executemany("INSERT INTO words VALUES (?,?,?,?,?,?)",
                  [(v, p, e, e, s, b) for v, p, e, s, b in words])
    c.executemany("INSERT INTO pn_greek_identity VALUES (?,?,?,?,?,?)",
                  [(v, p, g, None, s, h) for v, p, g, s, h in ident])
    c.commit()
    c.close()


def bases(path):
    c = sqlite3.connect(path)
    d = {(v, p): b for v, p, b in c.execute("SELECT verse_id, position, strongs_base FROM words")}
    c.close()
    return d


def run(db, pin, *flags, expect=1):
    env = dict(os.environ, RESTORE_ABPTAG_FIXTURE=pin, RESTORE_EXPECT_FIXTURE=str(expect),
               PYTHONIOENCODING="utf-8")
    return subprocess.run([sys.executable, RESTORE, db, *flags], capture_output=True,
                          text=True, encoding="utf-8", env=env)


def a1_pinned_file():
    src = open(RESTORE, encoding="utf-8").read()
    sha = hashlib.sha256(open(PINNED, "rb").read()).hexdigest()
    assert f'ABPTAG_SHA = "{sha}"' in src, "the code's pin is not the file's sha"
    assert "ABPTAG_ROWS = 16" in src
    rows = list(csv.DictReader(open(PINNED, encoding="utf-8", newline=""), delimiter="\t"))
    assert tuple(rows[0].keys()) == HEAD
    assert tuple((int(r["verse_id"]), int(r["position"])) for r in rows) == ABPTAG16
    pairs = [(r["ref"], r["before"], r["record"]) for r in rows]
    assert pairs[:4] == [("Eze 27:13", "H3120", "G1673"), ("1Th 1:1", "G4610", "G4609"),
                         ("2Co 1:19", "G4610", "G4609"), ("2Th 1:1", "G4610", "G4609")]
    assert all(b == "*" and rec.startswith("G") for _, b, rec in pairs[4:])
    assert all(r["strongs"] == "*" for r in rows)
    print("A1 pinned file = sec 9.96's 16 rows, sha pinned in code: PASS")


def a2_fresh(tmp, pin):
    db = os.path.join(tmp, "a2.db")
    make_db(db)
    before = bases(db)
    r = run(db, pin)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "2 to restore, 0 already at the record" in r.stdout, r.stdout
    assert bases(db) == before, "the dry run must write nothing"
    r = run(db, pin, "--apply")
    assert r.returncode == 0, r.stdout + r.stderr
    after = bases(db)
    assert after[(1, 1)] == "G4609" and after[(1, 3)] == "G2459", after
    assert after[(1, 2)] == "H7586", "the non-abp-tag restore still runs"
    assert "pinned rows still off the record: 0 (must be 0)" in r.stdout
    c = sqlite3.connect(db)   # retire's abp-tag check (retire_hebrew_identity.py) on the pinned rows
    bad = c.execute("SELECT count(*) FROM pn_greek_identity g JOIN words w USING (verse_id, position) "
                    "WHERE g.source='abp-tag' AND (w.verse_id, w.position) IN ((1,1),(1,3)) "
                    "AND w.strongs_base IS NOT g.greek_strongs").fetchone()[0]
    c.close()
    assert bad == 0
    print("A2 fresh build: 2 restored, dry run writes nothing: PASS")
    return db


def a3_noop(db, pin):
    before = bases(db)
    r = run(db, pin, "--apply", expect=0)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "0 to restore, 2 already at the record" in r.stdout, r.stdout
    assert bases(db) == before
    print("A3 already at the record: no-op: PASS")


def a4_red(tmp, pin):
    cases = {
        "english": dict(words=[(1, 1, "Silas,", "*", "G4610"), (1, 2, "Saul", "*", "H9999"),
                               (1, 3, "Justus,)", "*", "*"), (1, 4, "Paul", "*", "G9")]),
        "strongs": dict(words=[(1, 1, "Silvanus,", "4610", "G4610"), (1, 2, "Saul", "*", "H9999"),
                               (1, 3, "Justus,)", "*", "*"), (1, 4, "Paul", "*", "G9")]),
        "neither": dict(words=[(1, 1, "Silvanus,", "*", "G1"), (1, 2, "Saul", "*", "H9999"),
                               (1, 3, "Justus,)", "*", "*"), (1, 4, "Paul", "*", "G9")]),
        "no row": dict(words=[(1, 2, "Saul", "*", "H9999"), (1, 3, "Justus,)", "*", "*"),
                              (1, 4, "Paul", "*", "G9")]),
        "two rows": dict(words=[(1, 1, "Silvanus,", "*", "G4610"), (1, 1, "Silvanus,", "*", "G4610"),
                                (1, 2, "Saul", "*", "H9999"), (1, 3, "Justus,)", "*", "*"),
                                (1, 4, "Paul", "*", "G9")]),
        "identity record": dict(ident=[(1, 1, "G4610", "abp-tag", None), (1, 2, "G4549", "tipnr", "H7586"),
                                       (1, 3, "G2459", "abp-tag", None), (1, 4, "G3972", "abp-tag", None)]),
        "identity class": dict(ident=[(1, 1, "G4609", "tipnr", None), (1, 2, "G4549", "tipnr", "H7586"),
                                      (1, 3, "G2459", "abp-tag", None), (1, 4, "G3972", "abp-tag", None)]),
    }
    for name, kw in cases.items():
        db = os.path.join(tmp, "a4_%s.db" % name.replace(" ", "_"))
        make_db(db, **kw)
        before = bases(db)
        # "identity class" turns (1,1) into a tipnr row the old pass now restores too
        r = run(db, pin, "--apply", expect=2 if name == "identity class" else 1)
        assert r.returncode != 0, f"{name}: must HALT\n{r.stdout}"
        assert "HALT: ABPTAG" in r.stdout, f"{name}:\n{r.stdout}"
        assert bases(db) == before, f"{name}: a HALT must write nothing"
    print("A4 red: english / strongs / neither value / no row / two rows / identity: HALT, "
          "nothing written: PASS")


def a5_other_abptag_untouched(db):
    assert bases(db)[(1, 4)] == "G9", "an abp-tag row outside the pinned file must stay as it was"
    print("A5 abp-tag drift outside the 16 untouched: PASS")


def a6_real_file_refuses_fixture_db(tmp):
    # without the fixture hook the real pinned file is read; a db without its 16 rows HALTS
    db = os.path.join(tmp, "a6.db")
    make_db(db)
    env = dict(os.environ, RESTORE_EXPECT_FIXTURE="1", PYTHONIOENCODING="utf-8")
    env.pop("RESTORE_ABPTAG_FIXTURE", None)
    r = subprocess.run([sys.executable, RESTORE, db], capture_output=True, text=True,
                       encoding="utf-8", env=env)
    assert r.returncode != 0 and "HALT: ABPTAG Eze 27:13 (21270,1)" in r.stdout, r.stdout
    print("A6 real pinned file read by default: PASS")


def main():
    a1_pinned_file()
    with tempfile.TemporaryDirectory() as tmp:
        pin = os.path.join(tmp, "pin.tsv")
        write_pin(pin)
        db = a2_fresh(tmp, pin)
        a3_noop(db, pin)
        a4_red(tmp, pin)
        a5_other_abptag_untouched(db)
        a6_real_file_refuses_fixture_db(tmp)
    print("\nall ABPTAG fold locks PASS (6/6)")


if __name__ == "__main__":
    main()
