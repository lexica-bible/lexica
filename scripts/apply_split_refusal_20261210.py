#!/usr/bin/env python3
"""apply_split_refusal_20261210.py - lane B of the split refusal (the Mat 25:21 find, DESIGN 9.300-9.309): write
the redrawn after-state onto live. On the 198's path: a copy of apply_split_doubles_20261128.py's shape
(check / apply / after / undo), with the proof reads the copy-proof block needs.

The rows are docs/handoffs/drafts/SPLIT_DOUBLES/rows_split_refusal_redraw.tsv (sha-pinned; drawn by
scripts/read_split_refusal_redraw_20261203.py from the whole rebuild chain on a copy of live, run 12/10 03:55Z;
ACCEPTED for the copy proof by DESIGN 9.309 (3); B's visible after-state APPROVED by 9.309 (4)). Its 2,751 lines:
  words           2,420 cells on 360 rows in 177 verses (english 360, strongs 359, strongs_base 359, lemma 335,
                  morph 329, english_head 312, english_head_norm 312, italic_words 34, italic 20): each cell
                  goes from its before-value to its after-value (the chain's own value; 'chain-equal');
  abp_surface     327 form lines in 161 verses: each printed form (+ its Latin spelling) follows its Greek word -
                  167 slots where one form replaces another, 80 where a form leaves, 80 where a form lands;
  abp_corrections 4 lines, Job 22:8's EU-Job22:8 re-keyed (9.303 (7), 9.304 (2)): ids 324 / 325 (english /
                  english_head at @3) go to 'superseded'; two new active rows at @2 carry the same cure.
Every value is the file's, never re-derived here. Nothing else is written: not words.id, greek_pos, bracket_id,
smcap_words, is_pn (equal to live on all 360 rows), not verses, not kjv_strongs (its own table, keyed to
kjv_words; 9.309 (6)).

  python3 scripts/apply_split_refusal_20261210.py check    READ-ONLY: every before-value + every gate
  python3 scripts/apply_split_refusal_20261210.py apply    the write: one all-or-nothing step
  python3 scripts/apply_split_refusal_20261210.py after    READ-ONLY: every after-value + every gate
  python3 scripts/apply_split_refusal_20261210.py undo     the way back, from the before-values
  add --db <copy> to run any of them on a copy; live is the default. --notes <notes.db> (default ~/bible-db/notes.db).
Proof reads for the copy-proof block (read-only; the last two refuse live):
  digest --db X                         one line per table: rows + sha256 (words, abp_surface, abp_corrections,
                                        verses, kjv_strongs), so two states can be compared byte for byte
  kjv --db X                            kjv_strongs: rows + sha256 (9.309 (6))
  chaincompare --db WRITTEN --built B --outside OUTSIDE_TSV
                                        the chain re-run on the written copy (scripts/chain_on_copy.py) against
                                        the written copy, every words and verses column: inside the 177 verses
                                        no difference; outside exactly the 19 cells of the redraw (9.309 (7))
  forms --written SAVED --builder C --report R
                                        each of the 327 form lines: does rebuild-words step 9 (+ the 9a restore
                                        the dry-run report places) give back the written form? (9.309 (3))

apply and undo each: refuse 12:30-14:30 UTC; take the write hold; re-read every starting value; write; read every
result back; count the changes; check that no other words row, abp_surface row, correction row, verses row or
kjv_strongs row moved; save only if all of that held.

What check prints for the ruling chat (9.304 (10), (13), (14); 9.309 (5), (6)): the after-figures (words 626,309 /
verses 31,237 / abp_surface 394,382 / active corrections 1,826 - none of the four moves; the health floor 394,382
does not move); SPLIT-DOUBLE 1,024 / SPLIT-DOUBLE-2 396 / active 1,826; the active corrections on a written row
(exactly ids 324 / 325); the notes whose span covers a written row (exactly the two of 9.309 (5)) and each note's
span text now and as it will read after the write - a change is a STOP; kjv_strongs rows + sha256.
The member-list pin moves in its own commit AFTER `after` passes (the count stays 1,826, the members change).
"""
import argparse
import csv
import hashlib
import json
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import apply_bible_text_batch_20261122 as B       # noqa: E402  (sha, _rows, _ref, Stop, check_members, phrase_gloss, active_sha)

Stop = B.Stop
ROWS = ROOT / "docs" / "handoffs" / "drafts" / "SPLIT_DOUBLES" / "rows_split_refusal_redraw.tsv"
ROWS_SHA = "9f0ac741e1ca98f8b5201b3ec250b2247ad10f55a2b09b6a9278c30e8c8d1d5e"      # DESIGN 9.309 (3)
OUTSIDE_SHA = "077cf6e126426b4460ecb16c4530d3f89680df2d6f3f79df175e870ccc63d5c4"   # the redraw's outside.tsv, 19 cells
FIX = ROOT / "tests" / "fixtures" / "corrections"
ACTIVE_OLD = FIX / "abp_corrections_active_live_20261128.txt"
ACTIVE_OLD_SHA = "9d0183a613b93e40ac9f5320f555e5931089fb4b8608a9fca7d4e2307da92111"   # the 1,826 on live since 11/29
ACTIVE_NEW = FIX / "abp_corrections_active_live_20261210.txt"
ACTIVE_NEW_SHA = "24e7aaabc85edce6f2d6a4b8e7d4a6bcf12ba90cc43157639e092e2db82b5f0a"   # the 1,826 after (member_lines)
PUNCT, PUNCT_N = B.PUNCT_NEW, B.PUNCT_AFTER                                            # 601, frozen 11/22
NOTES = ROOT / "notes.db"

ACTIVE = 1826                          # before = after: 2 rows superseded, 2 new
LEDGER_N = {"SPLIT-DOUBLE": 1024, "SPLIT-DOUBLE-2": 396}
SURFACE = 394382                       # before = after: 80 leave, 80 land
WORDS_N, VERSES_N = 626309, 31237
LINES_N = 2751
CELLS = {"english": 360, "strongs": 359, "strongs_base": 359, "lemma": 335, "morph": 329, "english_head": 312,
         "english_head_norm": 312, "italic_words": 34, "italic": 20}                 # 2,420 (9.309 (6) answer)
ROWS_N, VERSES_IN, FORM_VERSES = 360, 177, 161
FORMS = {"replaced": 167, "leaves": 80, "lands": 80}                                  # 327 (9.309 (1))
COLTYPE = {"italic": "integer"}                                                       # every other written column: text
HOW = {"words": {"chain-equal", "chain-equal (moves with its Greek word)", "chain-equal + the re-keyed correction"},
       "abp_surface": {"form moves with its word"}, "abp_corrections": {"correction re-keyed"}}
REKEY = {"key3": ("Job", 22, 8), "ledger": "EU-Job22:8", "old_pos": 3, "new_pos": 2, "ids": {324: "english",
                                                                                              325: "english_head"}}
CREATED = "2026-12-10"
REASON = ("re-keyed from id {old} (Job 22:8 @3) by the split refusal's write, DESIGN 9.303 (7) / 9.309 (3): the "
          "phrase now stands whole at @2; the same cure ('discriminated' dropped)")
NOTE_IDS = {"95689a29-f505-4a98-8dda-311382c54ab7": [(("Mat", 8, 2), 11), (("Mat", 8, 2), 12)],
            "f9b814cc-894d-41cc-ab88-7725f2fac5e3": [(("Rom", 9, 20), 17), (("Rom", 9, 20), 18)]}   # 9.309 (5)


# ── the plan ────────────────────────────────────────────────────────────────────
def _key3(v):
    return B._ref(v)


def _val(s, col):
    """A rows-file value back to the typed database value: \\N = no value; italic is a whole number."""
    if s == "\\N":
        return None
    return int(s) if COLTYPE.get(col) == "integer" else s


def _typeof(x):
    return "null" if x is None else "integer" if isinstance(x, int) else "real" if isinstance(x, float) else \
        "blob" if isinstance(x, bytes) else "text"


def _form(s):
    """'form|translit' -> (form, translit); \\N -> None (no row)."""
    if s == "\\N":
        return None
    parts = s.split("|")
    if len(parts) != 2 or not parts[0] or parts[0] == "\\N":
        raise Stop(f"cannot read the form value {s!r}")
    return parts[0], (None if parts[1] == "\\N" else parts[1])


def load_plan(rows_path=ROWS, rows_sha=ROWS_SHA):
    """-> {words: {(key3, pos): {col: (before, after)}}, forms: {(key3, pos): (before, after)},
           supersede: {id: field}, new: {field: (pos, source, corrected)}, keys3: [...]}"""
    got = B.sha(rows_path)
    if rows_sha and got != rows_sha:
        raise Stop(f"{Path(rows_path).name}: sha {got}, pinned {rows_sha}")
    rows = B._rows(rows_path)
    if rows and list(rows[0].keys()) != ["table", "verse", "position", "column", "before", "after", "type", "how"]:
        raise Stop(f"unexpected header {list(rows[0].keys())}")
    words, forms, sup, new = defaultdict(dict), {}, {}, {}
    cells, kinds = Counter(), Counter()
    for r in rows:
        t, key3, pos, col = r["table"], _key3(r["verse"]), int(r["position"]), r["column"]
        if r["how"] not in HOW.get(t, ()):
            raise Stop(f"{r['verse']} @{pos} {t}.{col}: unknown how {r['how']!r}")
        if t == "words":
            if col not in CELLS:
                raise Stop(f"{r['verse']} @{pos}: column {col!r} is not one this write may change")
            want_t = "null" if r["after"] == "\\N" else COLTYPE.get(col, "text")
            if r["type"] != want_t:
                raise Stop(f"{r['verse']} @{pos} {col}: type {r['type']!r}, expected {want_t!r}")
            b, a = _val(r["before"], col), _val(r["after"], col)
            if b == a and type(b) is type(a):
                raise Stop(f"{r['verse']} @{pos} {col}: before = after")
            if col in words[(key3, pos)]:
                raise Stop(f"{r['verse']} @{pos} {col}: two lines")
            words[(key3, pos)][col] = (b, a)
            cells[col] += 1
        elif t == "abp_surface":
            if col != "form+translit" or (key3, pos) in forms:
                raise Stop(f"{r['verse']} @{pos}: a second or unknown form line")
            b, a = _form(r["before"]), _form(r["after"])
            if r["type"] != ("null" if a is None else "text") or b == a or (b is None and a is None):
                raise Stop(f"{r['verse']} @{pos}: form line {r['before']!r} -> {r['after']!r} ({r['type']})")
            forms[(key3, pos)] = (b, a)
            kinds["replaced" if b and a else "leaves" if b else "lands"] += 1
        elif t == "abp_corrections":
            if key3 != REKEY["key3"]:
                raise Stop(f"a correction line outside Job 22:8: {r['verse']}")
            m = re.fullmatch(r"id (\d+) (english|english_head)", col)
            if m:
                i = int(m.group(1))
                if (r["before"], r["after"], pos) != ("active", "superseded", REKEY["old_pos"]) \
                        or REKEY["ids"].get(i) != m.group(2) or i in sup:
                    raise Stop(f"correction line {col!r}: not as 9.304 (2) set out")
                sup[i] = m.group(2)
                continue
            m = re.fullmatch(r"new (english|english_head)", col)
            if not m or pos != REKEY["new_pos"] or m.group(1) in new or r["after"] in ("", "\\N"):
                raise Stop(f"correction line {col!r} @{pos}: not as 9.304 (2) set out")
            new[m.group(1)] = (pos, r["before"], r["after"])
        else:
            raise Stop(f"unknown table {t!r}")
    plan = {"words": dict(words), "forms": forms, "supersede": sup, "new": new}
    plan["keys3"] = sorted({k for k, _p in words})
    fverses = {k for k, _p in forms}
    if not set(fverses) <= set(plan["keys3"]) or not set(forms) <= set(words):
        raise Stop("a form line is not on a written words row")
    if rows_sha:
        got = (len(rows), dict(cells), len(words), len(plan["keys3"]), dict(kinds), len(fverses), len(sup), len(new))
        want = (LINES_N, CELLS, ROWS_N, VERSES_IN, FORMS, FORM_VERSES, 2, 2)
        if got != want:
            raise Stop(f"the plan reads {got}; pinned {want}")
    # Job 22:8 @2: the words cells are the cure (corrected values); the new rows' source = the chain's pre-cure value
    jk = (REKEY["key3"], REKEY["new_pos"])
    for fld, (_p, _s, cor) in new.items():
        if words.get(jk, {}).get(fld, (None, None))[1] != cor:
            raise Stop(f"Job 22:8 @2 {fld}: the words after-value is not the new correction's corrected value")
    return plan


def new_rows(plan):
    """The two new abp_corrections rows (book, chapter, verse, position, field, source, corrected, reason)."""
    old_of = {f: i for i, f in plan["supersede"].items()}
    return [(*REKEY["key3"], p, f, s, c, REASON.format(old=old_of[f])) for f, (p, s, c) in sorted(plan["new"].items())]


def member_lines(conn_rows, plan):
    """The active member list text (B.active_sha's format) after the write: the two @3 rows out, the two @2 in."""
    gone = {(*REKEY["key3"], REKEY["old_pos"], f, REKEY["ledger"]) for f in plan["supersede"].values()}
    rows = [tuple(r) for r in conn_rows]
    keyed = [(r[0], int(r[1]), int(r[2]), int(r[3]), r[4], r[5]) for r in rows]
    if not gone <= set(keyed):
        raise Stop("the member list does not carry the two rows to supersede")
    rows = [r for r, k in zip(rows, keyed) if k not in gone]
    rows += [(b, c, v, p, f, REKEY["ledger"]) for b, c, v, p, f, _s, _c, _r in new_rows(plan)]
    rows = sorted(rows, key=lambda x: (x[0], int(x[1]), int(x[2]), int(x[3]), x[4]))
    return "".join("\t".join(str(c) for c in r) + "\n" for r in rows)


def changes(plan):
    """sqlite total_changes for the step: one per words row, per form slot, per correction row."""
    return len(plan["words"]) + len(plan["forms"]) + len(plan["supersede"]) + len(plan["new"])


# ── reads ───────────────────────────────────────────────────────────────────────
def verse_ids(conn, plan):
    want = set(plan["keys3"])
    got = {}
    for vid, b, c, v in conn.execute("SELECT id, book, chapter, verse FROM verses"):
        if (b, c, v) in want:
            if (b, c, v) in got:
                raise Stop(f"verse {(b, c, v)}: two rows")
            got[(b, c, v)] = vid
    miss = want - set(got)
    if miss:
        raise Stop(f"{len(miss)} verse(s) not found, e.g. {sorted(miss)[:3]}")
    return got


def _in(ids):
    return ",".join(str(int(i)) for i in sorted(ids))


def word_cells(conn, vids):
    """(verse_id, position) -> {column: value} for the written columns, the plan's verses."""
    cols = list(CELLS)
    out = {}
    for r in conn.execute(f"SELECT verse_id, position, {', '.join(cols)} FROM words WHERE verse_id IN ({_in(vids)})"):
        if (r[0], r[1]) in out:
            raise Stop(f"words ({r[0]}, {r[1]}): two rows")
        out[(r[0], r[1])] = dict(zip(cols, r[2:]))
    return out


def surface_cells(conn, vids):
    out = {}
    for vid, pos, f, t in conn.execute(
            f"SELECT verse_id, position, form, translit FROM abp_surface WHERE verse_id IN ({_in(vids)})"):
        if (vid, pos) in out:
            raise Stop(f"abp_surface ({vid}, {pos}): two rows")
        out[(vid, pos)] = (f, t)
    return out


def _same(x, y):
    return x == y and type(x) is type(y)


def ledger_counts(conn):
    g = dict(conn.execute("SELECT ledger_ref, count(*) FROM abp_corrections WHERE ledger_ref IN "
                          "('SPLIT-DOUBLE', 'SPLIT-DOUBLE-2') GROUP BY ledger_ref"))
    a = conn.execute("SELECT count(*) FROM abp_corrections WHERE status='active' AND applied_at='ingest'").fetchone()[0]
    return g.get("SPLIT-DOUBLE", 0), g.get("SPLIT-DOUBLE-2", 0), a


def verify(conn, plan, side):
    """Every planned cell must hold its `side` value ('before' or 'after'). Returns the problem list."""
    i = 0 if side == "before" else 1
    bad = []
    try:
        vid = verse_ids(conn, plan)
        wc = word_cells(conn, set(vid.values()))
        sc = surface_cells(conn, set(vid.values()))
        for (k3, pos), cols in sorted(plan["words"].items()):
            got = wc.get((vid[k3], pos))
            if got is None:
                bad.append(f"{k3} @{pos}: no words row")
                continue
            for col, vals in cols.items():
                if not _same(got[col], vals[i]):
                    bad.append(f"{k3} @{pos} {col}: reads {got[col]!r}, expected {vals[i]!r}")
        for (k3, pos), vals in sorted(plan["forms"].items()):
            got = sc.get((vid[k3], pos))
            if got != vals[i]:
                bad.append(f"{k3} @{pos} form: reads {got!r}, expected {vals[i]!r}")
        b, c, v = REKEY["key3"]
        for cid, fld in sorted(plan["supersede"].items()):
            r = conn.execute("SELECT book, chapter, verse, position, field, ledger_ref, applied_at, status "
                             "FROM abp_corrections WHERE id=?", (cid,)).fetchone()
            want = (b, c, v, REKEY["old_pos"], fld, REKEY["ledger"], "ingest", "active" if side == "before" else "superseded")
            if r is None or (r[0], int(r[1]), int(r[2]), int(r[3])) + tuple(r[4:]) != want:
                bad.append(f"correction id {cid}: reads {r!r}, expected {want!r}")
        have = conn.execute("SELECT book, chapter, verse, position, field, source_value, corrected_value, reason, "
                            "ledger_ref, applied_at, status, created FROM abp_corrections WHERE book=? AND chapter=? "
                            "AND verse=? AND position=? AND field IN ('english', 'english_head')",
                            (b, c, v, REKEY["new_pos"])).fetchall()
        want_new = sorted((*x, REKEY["ledger"], "ingest", "active", CREATED) for x in new_rows(plan)) \
            if side == "after" else []
        if sorted((r[0], int(r[1]), int(r[2]), int(r[3])) + tuple(r[4:]) for r in have) != want_new:
            bad.append(f"correction rows at Job 22:8 @{REKEY['new_pos']}: {have!r}, expected {want_new!r}")
        sd, sd2, act = ledger_counts(conn)
        if (sd, sd2, act) != (LEDGER_N["SPLIT-DOUBLE"], LEDGER_N["SPLIT-DOUBLE-2"], ACTIVE):
            bad.append(f"ledger rows SPLIT-DOUBLE {sd} / SPLIT-DOUBLE-2 {sd2} / active {act}, expected 1024 / 396 / 1826")
        n = conn.execute("SELECT count(*) FROM abp_surface").fetchone()[0]
        if n != SURFACE:
            bad.append(f"abp_surface {n:,} rows, expected {SURFACE:,}")
    except Stop as e:
        bad.append(str(e))
    return bad


def check_structure(conn):
    trig = [r[0] for r in conn.execute("""SELECT name FROM sqlite_master WHERE type='trigger'
                                          AND tbl_name IN ('words','abp_surface','abp_corrections')""")]
    if trig:
        raise Stop(f"triggers on the written tables: {trig}")
    mode = (conn.execute("PRAGMA journal_mode").fetchone()[0] or "").lower()
    if mode != "delete":
        raise Stop(f"journal_mode is {mode!r}, must be delete")
    w, v = (conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("words", "verses"))
    if (w, v) != (WORDS_N, VERSES_N):
        raise Stop(f"words {w:,} / verses {v:,}, expected {WORDS_N:,} / {VERSES_N:,}")
    print(f"structure: no triggers on words / abp_surface / abp_corrections; journal delete; "
          f"words {w:,}; verses {v:,}")


def check_overlap(conn, plan, side):
    """9.303 (8): the active corrections keyed to a written (verse, position) - exactly ids 324 / 325 before,
    exactly the two new rows after. Lane-3 ops on a written row: information (the chain's 8b ran them)."""
    written = {(*k3, p) for k3, p in plan["words"]} | {(*k3, p) for k3, p in plan["forms"]}
    act = [(b, int(c), int(v), int(p), f, led, cid) for cid, b, c, v, p, f, led in conn.execute(
        "SELECT id, book, chapter, verse, position, field, ledger_ref FROM abp_corrections "
        "WHERE status='active' AND applied_at='ingest'")]
    hits = sorted(r[:6] for r in act if r[:4] in written)
    ids = sorted(r[6] for r in act if r[:4] in written)
    pos = REKEY["old_pos"] if side == "before" else REKEY["new_pos"]
    want = sorted((*REKEY["key3"], pos, f, REKEY["ledger"]) for f in plan["new"])
    print(f"active corrections on a written (verse, position): {len(hits)} (ids {ids}) {hits}")
    if side == "before" and ids != sorted(plan["supersede"]):
        raise Stop(f"the active corrections on written rows are not ids {sorted(plan['supersede'])}")
    if hits != want:
        raise Stop(f"the active corrections on written rows are not {want}")
    try:
        import contextlib
        import io
        from lane3_spent import Lane3Ops
        with contextlib.redirect_stdout(io.StringIO()):
            ops = Lane3Ops().ops
        lane3 = sorted(k for k in ops if k in written)
        print(f"lane-3 ops on a written (verse, position) (information; 8b ran them in the redraw's chain): "
              f"{len(lane3)} {lane3[:10]}")
    except Exception as e:      # information only
        print(f"lane-3 ops: not read ({type(e).__name__}: {e})")


# ── notes (9.304 (14), 9.309 (5)) ──────────────────────────────────────────────
def load_notes(path):
    p = Path(path).expanduser()
    if not p.is_file():
        raise Stop(f"no notes database at {p}")
    c = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
    try:
        out = []
        for nid, js in c.execute("SELECT id, json FROM notes WHERE deleted=0"):
            try:
                out.append((nid, json.loads(js)))
            except ValueError:
                continue
        return out
    finally:
        c.close()


def _span(n):
    st, en = n.get("start") or {}, n.get("end") or {}
    if not st or st.get("pos") is None:
        return None
    v0, p0 = st.get("verse"), st.get("pos")
    v1, p1 = en.get("verse", v0) or v0, en.get("pos", p0)
    return str(n.get("book")), n.get("chapter"), v0, p0, v1, p1


def _book_is(bk, b):
    return bk == b or bk.lower()[:3] == b.lower()[:3]


def notes_on_rows(notes, plan):
    """{note id: [(key3, pos), ...]} for every live note whose word span covers a written words row (the same
    span reading as the redraw read's condition-14 listing)."""
    out = {}
    for nid, n in notes:
        s = _span(n)
        if not s or s[2] is None:
            continue
        bk, ch, v0, p0, v1, p1 = s
        hit = []
        for (k3, pos) in sorted(plan["words"]):
            b, c, vs = k3
            if not _book_is(bk, b) or ch != c or not (v0 <= vs <= v1):
                continue
            lo = p0 if vs == v0 else 0
            hi = p1 if vs == v1 else 10 ** 6
            if lo <= pos <= (hi if hi is not None else 10 ** 6):
                hit.append((k3, pos))
        if hit:
            out[nid] = hit
    return out


def span_text(conn, n, subst=None):
    """The English the reader shows across a note's span: each words row's english, in order, joined by one
    space; `subst` {(key3, pos): english} stands in planned values (the other side of the write)."""
    bk, ch, v0, p0, v1, p1 = _span(n)
    ids = {}
    for i, b, v in conn.execute("SELECT id, book, verse FROM verses WHERE chapter=?", (ch,)):
        if _book_is(bk, b) and v0 <= v <= v1:
            if v in ids:
                raise Stop(f"note span {bk} {ch}:{v}: two books match")
            ids[v] = (i, b)
    parts = []
    for v in sorted(ids):
        lo = p0 if v == v0 else 0
        hi = p1 if v == v1 else 10 ** 6
        for pos, e in conn.execute("SELECT position, english FROM words WHERE verse_id=? AND position BETWEEN ? AND ? "
                                   "ORDER BY position", (ids[v][0], lo, hi)):
            k = ((ids[v][1], ch, v), pos)
            if subst is not None and k in subst:
                e = subst[k]
            if e and e.strip():
                parts.append(e.strip())
    return " ".join(parts)


def check_notes(conn, plan, side, notes_path):
    """Exactly the two notes of 9.309 (5) cover written rows; each one's span text is printed as it reads now and
    as it reads on the other side of the write; any difference is a STOP (it goes to the ruling chat)."""
    notes = load_notes(notes_path)
    on = notes_on_rows(notes, plan)
    want = NOTE_IDS
    print(f"notes: {len(notes)} live notes; on a written row {len(on)}: "
          + "; ".join(f"{nid[:8]} {[f'{k[0]} {k[1]}:{k[2]} @{p}' for k, p in v]}" for nid, v in sorted(on.items())))
    if on != want:
        raise Stop(f"the notes on written rows are not the two of 9.309 (5): {on}")
    other = 1 if side == "before" else 0
    subst = {k: cols["english"][other] for k, cols in plan["words"].items() if "english" in cols}
    by_id = dict(notes)
    for nid in sorted(NOTE_IDS):
        n = by_id[nid]
        now, then = span_text(conn, n), span_text(conn, n, subst)
        s = _span(n)
        lab = ("before", "after") if side == "before" else ("after", "before")
        print(f"note {nid[:8]} ({n.get('translation') or n.get('corpus') or '?'}; {s[0]} {s[1]}:{s[2]}@{s[3]} to "
              f"{s[1]}:{s[4]}@{s[5]}) span text:")
        print(f"  {lab[0]:6} sha256 {hashlib.sha256(now.encode('utf-8')).hexdigest()[:16]}: {now}")
        print(f"  {lab[1]:6} sha256 {hashlib.sha256(then.encode('utf-8')).hexdigest()[:16]}: {then}")
        if now != then:
            raise Stop(f"note {nid}: the text it covers changes with the write (9.309 (5): to the ruling chat)")
        print(f"  the text this note covers: unchanged")


# ── digests (proof reads and the nothing-else-moved check) ────────────────────
def _cols(conn, table):
    return [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]


ORDER = {"words": "rowid", "abp_surface": "verse_id, position, form, translit", "abp_corrections": "id",
         "verses": "id", "kjv_strongs": None}


def table_digest(conn, table):
    """(rows, sha256) over every row in a fixed order (words with its rowid)."""
    cols = _cols(conn, table)
    order = ORDER.get(table) or ", ".join(cols)
    sel = ("rowid, " if table == "words" else "") + ", ".join(cols)
    h, n = hashlib.sha256(), 0
    for r in conn.execute(f"SELECT {sel} FROM {table} ORDER BY {order}"):
        h.update(repr(r).encode("utf-8"))
        h.update(b"\n")
        n += 1
    return n, h.hexdigest()


def do_digest(db, tables=("words", "abp_surface", "abp_corrections", "verses", "kjv_strongs")):
    conn = B._ro(db)
    try:
        for t in tables:
            n, h = table_digest(conn, t)
            print(f"DIGEST {t} {n} {h}")
    finally:
        conn.close()


def kjv_line(conn):
    n, h = table_digest(conn, "kjv_strongs")
    return f"kjv_strongs: {n:,} rows, sha256 {h} (columns {', '.join(_cols(conn, 'kjv_strongs'))})"


def _row_hashes(conn, table, key):
    """key -> a hash of the whole row with its rowid (type-aware: 1, 1.0 and '1' differ); a doubled key sums."""
    out = {}
    for r in conn.execute(f"SELECT {', '.join(key)}, rowid, * FROM {table}"):
        k = r[:len(key)]
        out[k] = out.get(k, 0) + hash(tuple((x.__class__, x) for x in r[len(key):]))
    return out


# ── gates ───────────────────────────────────────────────────────────────────────
def _gates(db):
    B.check_members(db, PUNCT, [], PUNCT_N)
    B.phrase_gloss(db)


def run_cert(db):
    import cert_invariants as C
    if C.PINS["abp_corrections_active"] != ACTIVE:
        raise Stop(f"cert_invariants pins {C.PINS['abp_corrections_active']} active corrections, not {ACTIVE}")
    if C.run_suite(str(db)):
        raise Stop("cert_invariants did not read all green")


def _pins(after=False):
    for p, want in ((PUNCT, B.PUNCT_NEW_SHA), (ACTIVE_OLD, ACTIVE_OLD_SHA)) + (((ACTIVE_NEW, ACTIVE_NEW_SHA),) if after else ()):
        if not Path(p).is_file() or B.sha(p) != want:
            raise Stop(f"{Path(p).name} is not the pinned file")


# ── modes ───────────────────────────────────────────────────────────────────────
def do_read(db, side, notes_path):
    plan = load_plan()
    _pins(after=True)
    conn = B._ro(db)
    try:
        conn.execute("PRAGMA busy_timeout=30000")
        check_structure(conn)
        bad = verify(conn, plan, side)
        if bad:
            raise Stop(f"{len(bad)} {side}-value(s) differ:\n  " + "\n  ".join(bad[:60])
                       + (f"\n  ... {len(bad) - 60} more" if len(bad) > 60 else ""))
        print(f"{side}-values: {len(plan['words'])} words rows ({sum(len(c) for c in plan['words'].values()):,} cells) "
              f"in {len(plan['keys3'])} verses, {len(plan['forms'])} form slots, Job 22:8's correction rows: all "
              f"as the rows file says")
        sd, sd2, act = ledger_counts(conn)
        print(f"ledger rows: SPLIT-DOUBLE {sd}, SPLIT-DOUBLE-2 {sd2}; active {act}")
        n, h = B.active_sha(conn)
        want = ACTIVE_OLD_SHA if side == "before" else ACTIVE_NEW_SHA
        if (n, h) != (ACTIVE, want):
            raise Stop(f"active row list {n} / {h} is not the pinned {side} list")
        print(f"active corrections: {n}, member list sha {h} (= {'ACTIVE_OLD' if side == 'before' else 'ACTIVE_NEW'})")
        check_overlap(conn, plan, side)
        if side == "before":
            for cid in sorted(plan["supersede"]):
                r = conn.execute("SELECT position, field, source_value, corrected_value, reason FROM abp_corrections "
                                 "WHERE id=?", (cid,)).fetchone()
                print(f"  id {cid} (to superseded): @{r[0]} {r[1]}: {r[2]!r} -> {r[3]!r}; reason {r[4]!r}")
            for b, c, v, p, f, s, cor, why in new_rows(plan):
                print(f"  new: {b} {c}:{v} @{p} {f}: {s!r} -> {cor!r} [{REKEY['ledger']}]")
        check_notes(conn, plan, side, notes_path)
        print(kjv_line(conn) + " - not written by this program (9.309 (6))")
        import restore_surface_fill as rs
        k = len(rs.translit_would_change(conn))
        if k:
            raise Stop(f"build_abp_translit.py's rule would change {k} row(s) (expect 0)")
        print("translit rule over the whole table: 0 rows would change")
    finally:
        conn.close()
    _gates(db)
    if side == "after":
        run_cert(db)
    else:
        print(f"after the write (9.304 (10)): words {WORDS_N:,} / verses {VERSES_N:,} / abp_surface {SURFACE:,} / "
              f"active corrections {ACTIVE:,} - none of the four moves; the health floor {SURFACE:,} does not move")
        print(f"plan: {len(plan['words'])} words rows + {len(plan['forms'])} form slots "
              f"({FORMS['replaced']} replaced / {FORMS['leaves']} leave / {FORMS['lands']} land) + 2 corrections "
              f"superseded + 2 new = {changes(plan)} changes")


def _write(conn, plan, forward):
    vid = verse_ids(conn, plan)
    src, dst = (0, 1) if forward else (1, 0)
    for (k3, pos), cols in sorted(plan["words"].items()):
        names = sorted(cols)
        sets = ", ".join(f"{c}=?" for c in names)
        conds = " AND ".join(f"{c} IS ?" for c in names)
        c = conn.execute(f"UPDATE words SET {sets} WHERE verse_id=? AND position=? AND {conds}",
                         [cols[n][dst] for n in names] + [vid[k3], pos] + [cols[n][src] for n in names])
        if c.rowcount != 1:
            raise Stop(f"{k3} @{pos}: {c.rowcount} words rows written")
    for (k3, pos), vals in sorted(plan["forms"].items()):
        a, b = vals[src], vals[dst]
        v = vid[k3]
        if a and b:
            c = conn.execute("UPDATE abp_surface SET form=?, translit=? WHERE verse_id=? AND position=? AND form=? "
                             "AND translit IS ?", (b[0], b[1], v, pos, a[0], a[1]))
        elif a:
            c = conn.execute("DELETE FROM abp_surface WHERE verse_id=? AND position=? AND form=? AND translit IS ?",
                             (v, pos, a[0], a[1]))
        else:
            c = conn.execute("INSERT INTO abp_surface (verse_id, position, form, translit) VALUES (?,?,?,?)",
                             (v, pos, b[0], b[1]))
        if c.rowcount != 1:
            raise Stop(f"{k3} @{pos} form: {c.rowcount} abp_surface rows written")
    st0, st1 = ("active", "superseded") if forward else ("superseded", "active")
    for cid, fld in sorted(plan["supersede"].items()):
        c = conn.execute("UPDATE abp_corrections SET status=? WHERE id=? AND status=? AND field=? AND ledger_ref=? "
                         "AND position=?", (st1, cid, st0, fld, REKEY["ledger"], REKEY["old_pos"]))
        if c.rowcount != 1:
            raise Stop(f"correction id {cid}: {c.rowcount} rows set {st1}")
    for b, ch, vs, pos, fld, s, cor, why in new_rows(plan):
        if forward:
            conn.execute("""INSERT INTO abp_corrections (book, chapter, verse, position, field, source_value, corrected_value,
                            reason, ledger_ref, applied_at, status, created) VALUES (?,?,?,?,?,?,?,?,?,'ingest','active',?)""",
                         (b, ch, vs, pos, fld, s, cor, why, REKEY["ledger"], CREATED))
        else:
            c = conn.execute("""DELETE FROM abp_corrections WHERE book=? AND chapter=? AND verse=? AND position=? AND field=?
                                AND source_value=? AND corrected_value=? AND reason=? AND ledger_ref=? AND created=?
                                AND status='active' AND applied_at='ingest'""",
                             (b, ch, vs, pos, fld, s, cor, why, REKEY["ledger"], CREATED))
            if c.rowcount != 1:
                raise Stop(f"new correction row {fld}: {c.rowcount} rows removed")


def _snapshot(conn):
    """Every words row (all columns + rowid), abp_surface row, correction row and verses row, hashed per key; the
    kjv_strongs digest. To prove nothing outside the plan moved."""
    return {"words": _row_hashes(conn, "words", ("verse_id", "position")),
            "abp_surface": _row_hashes(conn, "abp_surface", ("verse_id", "position")),
            "abp_corrections": _row_hashes(conn, "abp_corrections", ("id",)),
            "verses": _row_hashes(conn, "verses", ("id",)),
            "kjv_strongs": table_digest(conn, "kjv_strongs")}


def _new_ids(conn):
    return {r[0] for r in conn.execute("SELECT id FROM abp_corrections WHERE created=? AND ledger_ref=? AND position=?",
                                       (CREATED, REKEY["ledger"], REKEY["new_pos"]))}


def _outside(plan, vid, s0, s1, conn, rows0, ids0):
    """Keys that changed and are not the plan's; and, on the plan's words rows, any column the plan does not
    write that changed. ids0 = the new correction rows' ids before the step (undo removes them)."""
    mine = {"words": {(vid[k3], p) for k3, p in plan["words"]},
            "abp_surface": {(vid[k3], p) for k3, p in plan["forms"]},
            "abp_corrections": {(i,) for i in set(plan["supersede"]) | ids0 | _new_ids(conn)}}
    out = {}
    for t in ("words", "abp_surface", "abp_corrections", "verses"):
        a, b = s0[t], s1[t]
        out[t] = [k for k in set(a) | set(b) if k not in mine.get(t, set()) and a.get(k) != b.get(k)]
    out["kjv_strongs"] = [] if s0["kjv_strongs"] == s1["kjv_strongs"] else ["digest"]
    cols = _cols(conn, "words")
    for (v, p), r0 in rows0.items():
        r1 = conn.execute(f"SELECT rowid, {', '.join(cols)} FROM words WHERE verse_id=? AND position=?", (v, p)).fetchone()
        k3 = next(k for k, i in vid.items() if i == v)
        planned = set(plan["words"][(k3, p)])
        for i, c in enumerate(["rowid"] + cols):
            if c not in planned and not _same(r0[i], r1[i]):
                out["words"].append((v, p, c))
    return out


def in_window(now=None):
    now = now or datetime.now(timezone.utc)
    return (12, 30) <= (now.hour, now.minute) < (14, 30)


def do_write(db, forward):
    if in_window():
        raise Stop("12:30-14:30 UTC: not started (the nightly health check and backup)")
    plan = load_plan()
    _pins(after=True)
    src, dst = ("before", "after") if forward else ("after", "before")
    conn = sqlite3.connect(str(db), isolation_level=None)
    try:
        conn.execute("PRAGMA busy_timeout=30000")
        check_structure(conn)
        conn.execute("BEGIN IMMEDIATE")
        try:
            bad = verify(conn, plan, src)
            if bad:
                raise Stop(f"{len(bad)} starting value(s) differ:\n  " + "\n  ".join(bad[:60]))
            vid = verse_ids(conn, plan)
            cols = _cols(conn, "words")
            rows0 = {(vid[k3], p): conn.execute(f"SELECT rowid, {', '.join(cols)} FROM words WHERE verse_id=? AND "
                                                 f"position=?", (vid[k3], p)).fetchone() for k3, p in plan["words"]}
            s0, ids0 = _snapshot(conn), _new_ids(conn)
            start = conn.total_changes
            _write(conn, plan, forward)
            n = conn.total_changes - start
            if n != changes(plan):
                raise Stop(f"{n} changes, expected {changes(plan)}")
            bad = verify(conn, plan, dst)
            if bad:
                raise Stop(f"{len(bad)} result(s) differ:\n  " + "\n  ".join(bad[:60]))
            s1 = _snapshot(conn)
            out = _outside(plan, vid, s0, s1, conn, rows0, ids0)
            if any(out.values()):
                raise Stop("outside the plan: " + ", ".join(f"{t} {len(v)}" for t, v in out.items())
                           + f" changed, e.g. {next(v[:3] for v in out.values() if v)}")
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()
    print(f"{'written' if forward else 'put back'}: {changes(plan)} changes ({len(plan['words'])} words rows, "
          f"{len(plan['forms'])} form slots, 2 corrections {'superseded' if forward else 'made active again'}, 2 "
          f"{'added' if forward else 'removed'}), every result read back; no other words row, form, correction, "
          f"verse or kjv_strongs row moved; abp_surface {SURFACE:,} -> {SURFACE:,}; active {ACTIVE:,} -> {ACTIVE:,}")


# ── proof reads (copies) ────────────────────────────────────────────────────────
def _not_live(p, live):
    from dryrun_rekey_fill import is_live
    p = Path(p).expanduser()
    if not p.is_file() or is_live(str(p), live=str(live)):
        raise Stop(f"{p} is missing, is named bible.db, or is the live database (this read runs on copies)")
    return p


def do_chaincompare(written, built, outside, live=B.LIVE):
    """The chain re-run on the WRITTEN copy (built) against the written copy, every words and verses column."""
    import chain_on_copy as CC
    written, built = _not_live(written, live), _not_live(built, live)
    if B.sha(outside) != OUTSIDE_SHA:
        raise Stop(f"{outside} is not the redraw's outside.tsv ({B.sha(outside)})")
    want_out = {tuple(r[k] for k in ("table", "verse", "position", "column", "copy_of_live", "after_chain"))
                for r in B._rows(outside)}
    plan = load_plan()
    S, Bt = B._ro(written), B._ro(built)
    try:
        inside = set(verse_ids(S, plan).values())
        ref = {i: f"{b} {c}:{v}" for i, b, c, v in S.execute("SELECT id, book, chapter, verse FROM verses")}
        fmt = lambda x: "\\N" if x is None else str(x).replace("\t", " ").replace("\n", " ")   # noqa: E731 (the read's fmt)
        got_in, got_out, trouble = [], set(), []
        for kind in ("words", "verses"):
            c1, d1 = CC.digests(S, kind)
            c2, d2 = CC.digests(Bt, kind)
            if c1 != c2:
                raise Stop(f"{kind} columns differ: {c1} / {c2}")
            diff = sorted(k for k in set(d1) | set(d2) if d1.get(k) != d2.get(k))
            r1, r2 = CC.fetch(S, kind, c1, diff), CC.fetch(Bt, kind, c1, diff)
            cc = c1 if kind == "words" else [c for c in c1 if c != "id"]
            print(f"{kind}: keys in the written copy {len(d1):,}, after the chain {len(d2):,}; keys that differ {len(diff):,}")
            for k in diff:
                a, b = r1.get(k, []), r2.get(k, [])
                if len(a) != 1 or len(b) != 1:
                    trouble.append((kind, ref.get(k[0], k[0]), k[1], len(a), len(b)))
                    continue
                for i, col in enumerate(cc):
                    if _same(a[0][i], b[0][i]):
                        continue
                    line = (kind, ref.get(k[0], str(k[0])), str(k[1]), col, fmt(a[0][i]), fmt(b[0][i]))
                    (got_in.append(line) if k[0] in inside else got_out.add(line))
        print(f"keys added, removed or doubled: {len(trouble)} {trouble[:10]}")
        print(f"INSIDE the {len(inside)} verses: cells that differ {len(got_in)} (must be 0: a rebuild gives B's rows back)")
        for x in got_in[:60]:
            print(f"  {x}")
        extra, missing = sorted(got_out - want_out), sorted(want_out - got_out)
        print(f"OUTSIDE: cells that differ {len(got_out)}; the redraw's {len(want_out)} (9.309 (7), their own item): "
              f"all present {'yes' if not missing else 'NO'}; any other {len(extra)}")
        for x in extra[:60]:
            print(f"  other: {x}")
        for x in missing[:60]:
            print(f"  missing: {x}")
        for lab, c in (("written", S), ("built", Bt)):
            print(f"{lab}: {kjv_line(c)}")
        for lab, c in (("written", S), ("built", Bt)):
            sd, sd2, act = ledger_counts(c)
            print(f"{lab}: ledger rows SPLIT-DOUBLE {sd}, SPLIT-DOUBLE-2 {sd2}; active {act}")
        ok = not trouble and not got_in and not extra and not missing
    finally:
        S.close()
        Bt.close()
    if not ok:
        raise Stop("the chain on the written copy does not give back the written rows inside, or the outside "
                   "cells are not exactly the redraw's 19")
    print("BUILD-EQUAL: the whole chain on the written copy leaves every one of B's rows as written, every column; "
          "outside exactly the redraw's 19 cells")


def do_forms(written, builder, report, live=B.LIVE):
    """Each of the 327 form lines after step 9 (+ the 9a restore as the dry run places it), against the written
    table: rebuilt by the builders, or by a placed fill slot, or not rebuilt (listed)."""
    written, builder = _not_live(written, live), _not_live(builder, live)
    plan = load_plan()
    from build_abp_translit import romanize
    W, Bd = B._ro(written), B._ro(builder)
    try:
        vid = verse_ids(Bd, plan)
        wt = {(v, p): (f, t) for v, p, f, t in W.execute("SELECT verse_id, position, form, translit FROM abp_surface")}
        bt = surface_cells(Bd, set(vid.values()))
        lem = {}
        for v, p, lm in Bd.execute(f"""SELECT w.verse_id, w.position, COALESCE(l.lemma, '') FROM words w
                                       LEFT JOIN lexicon l ON l.strongs_g = w.strongs_base
                                       WHERE w.verse_id IN ({_in(vid.values())})"""):
            lem[(v, p)] = lm
        placed, unplaced = {}, []
        keys3 = set(plan["keys3"])
        for r in B._rows(report):
            k3 = (r["book"], int(r["chapter"]), int(r["verse"]))
            if k3 not in keys3:
                continue
            if r["result"] == "placed":
                placed[(vid[k3], int(r["new_position"]))] = (r["action"], r["form"])
            else:
                unplaced.append(r)
        kinds = Counter()
        notre = []
        for (k3, pos), (b, a) in sorted(plan["forms"].items()):
            v = vid[k3]
            w = wt.get((v, pos))
            if w != a:
                raise Stop(f"{k3} @{pos}: the saved written table reads {w!r}, not the planned {a!r}")
            eff, by = bt.get((v, pos)), "builder"
            if (v, pos) in placed:
                act, f = placed[(v, pos)]
                eff, by = (None if act == "remove" else (f, romanize(f, lem.get((v, pos), "")))), "fill"
            if eff == w:
                kinds[by] += 1
            else:
                kinds["not rebuilt"] += 1
                notre.append(f"{k3[0]} {k3[1]}:{k3[2]} @{pos}: written {w!r}; builder {bt.get((v, pos))!r}"
                             + (f"; fill placed {placed[(v, pos)]!r}" if (v, pos) in placed else "; no fill slot placed"))
        print(f"the {len(plan['forms'])} form lines after step 9 + the 9a dry run's placements: rebuilt by the "
              f"builders {kinds['builder']}, by a placed fill slot {kinds['fill']}, NOT rebuilt {kinds['not rebuilt']}")
        for x in notre:
            print(f"  not rebuilt: {x}")
        print(f"fill slots in B's {len(keys3)} verses the dry run leaves unplaced: {len(unplaced)}")
        for r in unplaced:
            print(f"  unplaced: {r['book']} {r['chapter']}:{r['verse']} old @{r['old_position']} {r['action']} "
                  f"{r['form']!r} key2 {r['key2']} key1 {r['key1']} reason {r['reason']} {r['detail']}")
    finally:
        W.close()
        Bd.close()
    return kinds["not rebuilt"]


def main(argv=None):
    ap = argparse.ArgumentParser(description="The split refusal, lane B: the live write (DESIGN 9.300-9.309).")
    ap.add_argument("mode", choices=["check", "apply", "after", "undo", "digest", "kjv", "chaincompare", "forms"])
    ap.add_argument("--db", default=str(B.LIVE))
    ap.add_argument("--notes", default=str(NOTES))
    ap.add_argument("--built")
    ap.add_argument("--outside")
    ap.add_argument("--written")
    ap.add_argument("--builder")
    ap.add_argument("--report")
    a = ap.parse_args(argv)
    label = a.mode.upper()
    rc = 0
    try:
        if a.mode == "chaincompare":
            if not (a.built and a.outside):
                raise Stop("chaincompare needs --db (the written copy), --built and --outside")
            print(f"SPLITREFUSAL {label} {a.db} vs {a.built} at {datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}")
            do_chaincompare(a.db, a.built, a.outside)
        elif a.mode == "forms":
            if not (a.written and a.builder and a.report):
                raise Stop("forms needs --written, --builder and --report")
            print(f"SPLITREFUSAL {label} at {datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}")
            rc = 2 if do_forms(a.written, a.builder, a.report) else 0
        else:
            db = Path(a.db).expanduser()
            if not db.is_file():
                raise Stop(f"no database at {db}")
            print(f"SPLITREFUSAL {label} on {db} at {datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}")
            if a.mode == "digest":
                do_digest(db)
            elif a.mode == "kjv":
                c = B._ro(db)
                try:
                    print(kjv_line(c))
                finally:
                    c.close()
            elif a.mode in ("check", "after"):
                do_read(db, "before" if a.mode == "check" else "after", a.notes)
            else:
                do_write(db, a.mode == "apply")
    except Stop as e:
        print(f"SPLITREFUSAL {label} RESULT: STOP - {e}")
        print("Nothing was saved by this step." if a.mode in ("apply", "undo") else "This step only reads.")
        return 1
    if rc:
        print(f"SPLITREFUSAL {label} RESULT: MEASURED - some form lines are not rebuilt (listed above)")
        return rc
    print(f"SPLITREFUSAL {label} RESULT: DONE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
