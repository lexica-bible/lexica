#!/usr/bin/env python3
"""The split double rows copy proof, part 1 (DESIGN 9.281 (3), 9.282): two small tools the proof block
calls on a WHOLE-FILE COPY of live. Neither ever writes the database it reads.

  save  <db> <out.db>
        Copy <db>'s abp_surface table, row for row, into a NEW file <out.db> holding only that table (the shape
        of the standing pre-fill table ~/abp_surface_prefill_20261115.db: verse_id, position, form, translit,
        keyed on (verse_id, position)). <db> is opened read-only; <out.db> must not exist. Prints the row count
        and a digest of the rows for both sides; they must be equal or it stops.

  compare <new.db> <old.db> --verses <db> --out <list.tsv>
        Compare two abp_surface tables by (verse_id, position): same / only in new / only in old / form or
        spelling differs, counted INSIDE the 485 verses the split double rows plan touches and OUTSIDE them.
        Verse ids and each differing slot's word come from --verses (the copy). Writes every slot that is not
        the same to --out (TSV). All three databases are opened read-only; --out must not exist.
        --plan 20261128 counts inside the not-detected words' plan instead (apply_split_doubles_20261128.py,
        DESIGN 9.292-9.293); --plan 20261210 the split refusal's 177 verses (apply_split_refusal_20261210.py,
        DESIGN 9.309); left out, the 506's plan, as before.

  restore --sha <sha256> --counts rows,inserts,updates,removes --base N -- <restore_surface_fill.py arguments>
        (DESIGN 9.284) Run restore_surface_fill.py's own main() on a NEW frozen file before its pins move: its
        file pin (SNAPSHOT_SHA256), its four counts and its base are set for this one run and put back after.
        Every gate of the restore runs as written, and it still refuses live.

Refuses live (~/bible-db/bible.db) and any file named bible.db, for every database argument.

  python3 scripts/split_doubles_proof_20261126.py save ~/run/proof.db ~/run/builder.db
  python3 scripts/split_doubles_proof_20261126.py compare ~/run/builder.db ~/abp_surface_prefill_20261115.db \\
      --verses ~/run/proof.db --out ~/run/builder_vs_prefill.tsv
"""
import argparse
import hashlib
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import apply_bible_text_batch_20261122 as B           # noqa: E402  LIVE
import apply_split_doubles_20261126 as A              # noqa: E402  the plan

COLS = "verse_id, position, form, translit"


class Stop(Exception):
    pass


def _not_live(p):
    p = Path(p).expanduser()
    if p.name == "bible.db" or (B.LIVE.exists() and p.exists() and p.resolve() == B.LIVE.resolve()):
        raise Stop(f"{p} is live or named bible.db; this tool runs on copies only")
    return p


def _ro(p):
    p = _not_live(p)
    if not p.is_file():
        raise Stop(f"no database at {p}")
    return sqlite3.connect(f"file:{p}?mode=ro", uri=True)


def _rows(conn):
    return conn.execute(f"SELECT {COLS} FROM abp_surface ORDER BY verse_id, position").fetchall()


def _digest(rows):
    h = hashlib.sha256()
    for r in rows:
        h.update(repr(r).encode("utf-8"))
    return h.hexdigest()


def save(src, out):
    out = _not_live(out)
    if out.exists():
        raise Stop(f"{out} already exists")
    s = _ro(src)
    rows = _rows(s)
    s.close()
    d = sqlite3.connect(out)
    d.execute("PRAGMA journal_mode=DELETE")
    d.execute("CREATE TABLE abp_surface (verse_id INTEGER, position INTEGER, form TEXT, translit TEXT, "
              "PRIMARY KEY (verse_id, position))")
    d.executemany("INSERT INTO abp_surface VALUES (?,?,?,?)", rows)
    d.commit()
    d.close()
    c = _ro(out)
    back = _rows(c)
    c.close()
    a, b = _digest(rows), _digest(back)
    print(f"saved abp_surface: {len(rows):,} rows, digest {a[:16]}; read back {len(back):,} rows, digest {b[:16]}")
    if (len(rows), a) != (len(back), b):
        raise Stop("the saved table does not read back the same")


PLANS = {"20261126": "apply_split_doubles_20261126", "20261128": "apply_split_doubles_20261128",
         "20261210": "apply_split_refusal_20261210"}     # the split refusal, lane B (DESIGN 9.309): its 177 verses


def compare(new, old, verses, out, plan_name="20261126"):
    out = _not_live(out)
    if out.exists():
        raise Stop(f"{out} already exists")
    import importlib
    prog = importlib.import_module(PLANS[plan_name])
    plan = prog.load_plan()
    v = _ro(verses)
    vid = prog.verse_ids(v, plan)
    inside = set(vid.values())
    ref = {i: f"{b} {c}:{s}" for i, b, c, s in v.execute("SELECT id, book, chapter, verse FROM verses")}
    n, o = _ro(new), _ro(old)
    a = {(r[0], r[1]): r[2:] for r in _rows(n)}
    b = {(r[0], r[1]): r[2:] for r in _rows(o)}
    n.close()
    o.close()
    count = {(w, k): 0 for w in ("inside", "outside") for k in ("same", "only new", "only old", "differs")}
    listed = []
    for key in sorted(set(a) | set(b)):
        x, y = a.get(key), b.get(key)
        k = "same" if x == y else "only new" if y is None else "only old" if x is None else "differs"
        w = "inside" if key[0] in inside else "outside"
        count[(w, k)] += 1
        if k != "same":
            listed.append((w, k, key, x, y))
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write("where\tkind\tverse\tposition\tenglish\tstrongs\tnew_form\tnew_translit\told_form\told_translit\n")
        for w, k, (vi, pos), x, y in listed:
            word = v.execute("SELECT english, strongs FROM words WHERE verse_id=? AND position=?", (vi, pos)).fetchone()
            cells = [w, k, ref.get(vi, f"verse_id {vi}"), str(pos), *(word or ("(no word row)", ""))]
            cells += [*(x or ("", "")), *(y or ("", ""))]
            f.write("\t".join("" if c is None else str(c) for c in cells) + "\n")
    v.close()
    print(f"new {len(a):,} rows / old {len(b):,} rows; the plan's verses ({PLANS[plan_name]}): {len(inside):,}")
    for w in ("inside", "outside"):
        print(f"  {w:7} the plan's verses: " + " / ".join(f"{k} {count[(w, k)]:,}" for k in
                                                         ("same", "only new", "only old", "differs")))
    print(f"every slot not the same listed in {out} ({len(listed):,} rows)")


RESTORE_PINS = ("SNAPSHOT_SHA256", "N_ROWS", "N_INSERT", "N_UPDATE", "N_REMOVE", "ROWS_BASE")


def restore_new(rest, sha, counts, base):
    """restore_surface_fill.py's own main() on a NEW frozen file (DESIGN 9.284), with its file pin, counts and
    base set for this one run and put back after. Every gate of the restore runs as written; it still refuses
    live and any file named bible.db."""
    import restore_surface_fill as rs
    if len(sha) != 64 or any(ch not in "0123456789abcdef" for ch in sha):
        raise Stop(f"--sha {sha!r} is not a sha256")
    n_rows, n_ins, n_upd, n_rem = counts
    if n_rows != n_ins + n_upd + n_rem:
        raise Stop(f"--counts: {n_rows} != {n_ins} + {n_upd} + {n_rem}")
    if "--base" in rest:
        raise Stop("give the base as this tool's --base, not inside the restore's arguments")
    old = {k: getattr(rs, k) for k in RESTORE_PINS}
    new = dict(zip(RESTORE_PINS, (sha, n_rows, n_ins, n_upd, n_rem, base)))
    print("restore pins for this run only: " + ", ".join(f"{k} {old[k]} -> {new[k]}" for k in RESTORE_PINS))
    try:
        for k, v in new.items():
            setattr(rs, k, v)
        rc = rs.main(rest)
    finally:
        for k, v in old.items():
            setattr(rs, k, v)
    return rc


def main(argv=None):
    ap = argparse.ArgumentParser(description="Split double rows copy proof tools (DESIGN 9.281, 9.284).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("save")
    s.add_argument("db")
    s.add_argument("out")
    c = sub.add_parser("compare")
    c.add_argument("new")
    c.add_argument("old")
    c.add_argument("--verses", required=True)
    c.add_argument("--out", required=True)
    c.add_argument("--plan", choices=sorted(PLANS), default="20261126", help="whose plan's verses count as inside")
    r = sub.add_parser("restore")
    r.add_argument("--sha", required=True, help="the new frozen file's sha256")
    r.add_argument("--counts", required=True, help="rows,inserts,updates,removes of the new frozen file")
    r.add_argument("--base", required=True, type=int, help="the builder table's row count")
    r.add_argument("rest", nargs=argparse.REMAINDER, help="-- then restore_surface_fill.py's own arguments")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "restore":
            rest = a.rest[1:] if a.rest[:1] == ["--"] else a.rest
            try:
                counts = tuple(int(x) for x in a.counts.split(","))
            except ValueError:
                counts = ()
            if len(counts) != 4:
                raise Stop(f"--counts {a.counts!r}: give four numbers, rows,inserts,updates,removes")
            rc = restore_new(rest, a.sha, counts, a.base)
            print(f"PROOF RESTORE RESULT: {'DONE' if rc == 0 else 'STOP'} (restore_surface_fill.py exit {rc})")
            return rc
        if a.cmd == "save":
            save(a.db, a.out)
        else:
            compare(a.new, a.old, a.verses, a.out, a.plan)
    except (Stop, A.Stop) as e:
        print(f"PROOF {a.cmd.upper()} RESULT: STOP - {e}")
        return 1
    print(f"PROOF {a.cmd.upper()} RESULT: DONE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
