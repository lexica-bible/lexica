#!/usr/bin/env python3
"""
restore_surface_fill.py — rebuild-trap fix, parts (a) second half + (b) + G1
(CHARTER_rebuild_trap_fix.md §2): re-apply the frozen 2026-10-25 abp_surface fill AFTER
/rebuild-words step 9 (builder + both backfills + translit), re-keyed onto the rebuilt words.

COPIES ONLY, BY DESIGN. It refuses the live database and any file named bible.db. Under the
2026-10-25 wiring (charter §9, Path A) step 9 and this restore (step 9a) run on the rebuilt COPY,
BEFORE the swap — step 9 reads nothing that exists only on live — so live is never served without
the fill and never needs this script. The refusal stays.

Without --apply it is a DRY RUN: every database is opened read-only and the only file written is
the --report TSV. With --apply it writes ONLY abp_surface, in one transaction, and only if every
gate passes — otherwise nothing at all is written (all or nothing; never a partial fill).

Inputs: <db> (the rebuilt copy, step 9 done) · --snapshot (snapshot_surface_fill.py's TSV; its
.sha256 must match) · --lexicon (abp_helps/analytical_lexicon.tsv) · --report (per-slot TSV) ·
--prefill (optional: the pre-fill copy; on a same-code rebuild the builder output must equal it).

Per slot (JP rulings 2026-10-25; THE key rules are dryrun_rekey_fill.key2_at / key1_at / decide):
  key 2 (primary)  verse_id + full strongs + the snapshot's ordinal k
  key 1 (check)    verse_id + full strongs + the snapshot's old English (exact bytes)
  placed = key 2 one slot, key 1 confirms: agree-strong (key 1 = that slot) or agree-weak (key 1
  several, key 2's among them) — agree-weak rows are LISTED, never silently picked.
  Then, at the new slot:
    update  the builder's form there must equal the recorded old form   (else reason 3)
    insert  the slot must be empty                                       (else reason 4)
    Lexicon-backed class: number + form agree (apply's own rule)         (else reason 5)
Reasons (closed list, charter §2b): 1 no slot · 2 ambiguous · 3 update precondition · 4 insert
target filled · 5 number + form disagree · 6 key 1 none / several without key 2's slot · 7 key
conflict. Placed + unplaced = 3,778 (the pinned snapshot since 2026-11-29; was 3,952, 4,418, before that 4,411).

Gates (STOP before any write):
  S    snapshot = 3,778 rows (3,236 insert + 541 update + 1 remove; was 3,952 = 3,412 + 539 + 1), distinct
       slots, checksum matches
  V    every snapshot verse_id names the same book/chapter/verse in <db>
  G1a  the builder chain's table = --base rows exactly (default 391,147 since 2026-11-29, was 391,142, 391,141, before that 391,130;
       the base the fill is laid on)
  G1b  (--prefill given) builder table = the pre-fill copy row for row (same-code rebuild only)
  G2   every slot placed (unplaced = 0) — or, with the declared lists (DESIGN 9.120), every slot
       placed, key-2-listed (a reason-6 or reason-7 slot placed at exactly its listed key-2 slot,
       through the same preconditions + Lexicon check; reason 7 since DESIGN 9.124) or
       leave-listed (unplaced with exactly its listed reason); any slot that does not resolve
       as listed, or a listed slot not in the snapshot, STOPs
  G1   after the writes, before COMMIT: abp_surface = base + the inserts written - the removes written
       (394,382 with the defaults since 2026-11-29; was 394,553, 395,018, 395,014, before that 395,003); the written rows (placed + key-2-listed; never leave-listed) = snapshot
       form + romanize(form, lemma of the NEW slot); every other row unchanged; new rows =
       exactly the insert slots; rows gone = exactly the remove slots (DESIGN 9.269)
  T    after COMMIT: build_abp_translit.py's rule would change 0 rows; quick_check ok
A table already at that after-count with every written slot holding its form reads ALREADY
RESTORED (no write, exit 0); any other table count is a G1a STOP; a mix of restored and
not-restored slots fails.

  PYTHONIOENCODING=utf-8 python3 scripts/restore_surface_fill.py ~/rekey/built3.db \\
      --snapshot tests/fixtures/rebuild_trap/abp_surface_fill_20261129.tsv \\
      --lexicon abp_helps/analytical_lexicon.tsv --prefill <the pre-fill copy, rebuild-words 9a> \\
      --report ~/rekey/restore_dry.tsv            # add --apply to write (copies only)
"""
import argparse
import os
import sqlite3
import sys
from collections import Counter
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import dryrun_rekey_fill as dr                     # noqa: E402  the key rules + the live gate
import snapshot_surface_fill as snap               # noqa: E402  the file format

ROWS_BASE, ROWS_AFTER = 391147, 394382       # defaults: --base, and base + every insert written - every remove
N_ROWS, N_INSERT, N_UPDATE = 3778, 3236, 541
N_REMOVE = 1                                 # DESIGN 9.269: a snapshot row may be a `remove` (Zec 3:5 @0)
# DESIGN 9.295-9.297: the fill-amendment file the pinned freeze was laid over (snapshot_surface_fill.py
# --amend): tests/fixtures/surface_amend/abp_surface_amend_split_20261129.tsv (+ .sha256), 2 rows (Exo 8:2 @0,
# Amo 3:4 @9); once set, every --check must name it. None = the pinned snapshot needs none.
# Was (DESIGN 9.284-9.286) abp_surface_amend_split_20261127.tsv 98bfb350…7b41, 2 rows (1Ki 22:45 @16, Luk 11:11 @22),
# now inside the 11/27 and 11/29 frozen files; before that (DESIGN 9.269 / 9.272) abp_surface_amend_20261126.tsv
# acf93423…a7cd8, 10 rows.
AMEND_SHA256 = "529014683dc7391c32fd8552f6fce0d14013b857e8c457e7dcf32ffd19e87858"
# RE-PINNED 2026-11-29 (the not-detected split words, DESIGN 9.292-9.297) to the re-freeze proven on a whole-file
# copy written by apply_split_doubles_20261128.py: tests/fixtures/rebuild_trap/abp_surface_fill_20261129.tsv — 3,778
# rows (3,236 insert + 541 update + 1 remove), 390,488 bytes; made by block_nd_refreeze.sh
# (~/edition_upgrade_runs/nd_refreeze_20261129, 11/29 16:13Z) with --prefill the copy's new builder table (the
# standing pre-fill table ~/abp_surface_prefill_20261129.db, 391,147 rows) --from-restore the copy-proof's dry-run
# report --amend the 2-row file. On that copy it restored with 0 unplaced and gave back the written table at every
# slot (DESIGN 9.296-9.297); live was written 11/29 17:25Z. 391,147 + 3,236 - 1 = 394,382.
# Was (2026-11-28, the split double rows lane, DESIGN 9.280-9.289) abp_surface_fill_20261127.tsv
# a0777ea9a85fe0b6b5b28a40edd012af1cbe753d650c869899cb9283baf142f0, base 391,142, after 394,553: the re-freeze proven on a whole-file copy
# written by apply_split_doubles_20261126.py: tests/fixtures/rebuild_trap/abp_surface_fill_20261127.tsv — 3,952 rows
# (3,412 insert + 539 update + 1 remove), 408,875 bytes; made by block_split_refreeze.sh
# (~/edition_upgrade_runs/split_refreeze_20261127, 11/26 20:58Z) with --prefill the copy's new builder table (the
# standing pre-fill table ~/abp_surface_prefill_20261127.db, 391,142 rows) --from-restore the copy-proof's dry-run
# report --amend the 2-row file. On that copy it restored with 0 unplaced and gave back the written table at every
# slot (DESIGN 9.286); live was written 11/28 00:40Z (DESIGN 9.289). 391,142 + 3,412 - 1 = 394,553.
# Was (2026-11-26, the form-cell lane, DESIGN 9.269-9.272) abp_surface_fill_20261126.tsv
# 3cc35e7d9fcfdc5c7d47da25ba1ba3785cdde504868e3e64cfde8aab4308fe28, base 391,141, after 395,018:
# the re-freeze from a fresh copy of live after
# the 10-cell write: tests/fixtures/rebuild_trap/abp_surface_fill_20261126.tsv — 4,418 rows (3,878 insert +
# 539 update + 1 remove), 456,514 bytes; made by block_formcells.sh (~/edition_upgrade_runs/formcells_20261126,
# 11/26 02:41Z) with --from-restore the 11/15 report --amend the amendment file. 391,141 + 3,878 - 1 = 395,018.
# Was (2026-11-15, edition upgrade step 9c, DESIGN 9.133 declaration) to the re-freeze from the
# upgraded copy after 9a: tests/fixtures/rebuild_trap/abp_surface_fill_20261115.tsv — 4,411 rows
# (3,873 insert + 538 update), 455,953 bytes; made by STEP9C-FREEZE (~/edition_upgrade_runs/
# step9c_freeze_20261115.log, 11/15 15:15Z) with --from-restore the 9a apply report. Default base
# 391,141 = the upgraded builder chain (DESIGN 9.122); 391,141 + 3,873 = 395,014 (DESIGN 9.128).
# Before that (2026-10-25, the first PA snapshot of live, receipt CHARTER_rebuild_trap_fix.md §8):
# abp_surface_fill_20261025.tsv d9435bdea8f3ec768053dbefb8c19a920905ed616bdfcb3b2a5f55cf9b4a295b,
# base 391,130, after 395,003 — kept on PA + locally until the new freeze passes --check against
# the swapped live (charter §7).
# The 11/15 pin was abp_surface_fill_20261115.tsv d025cc086cd7f325bafe3c89655c778f8cdc57f67ba127061a3edfd2192472ff;
# that file stays until the 11/26 step-1a check is ruled (DESIGN 9.272 (5)).
SNAPSHOT_SHA256 = "9a890abb13e90effe69e9d1f361c5bca55821b08407b166ec979d8016b927ace"
# R1 (DESIGN 9.121 / 9.133): the restore report the new freeze was made from — the third pinned
# input of `snapshot_surface_fill.py --check --from-restore` (beside the snapshot pin above and the
# pre-fill table). Since 2026-11-29 (DESIGN 9.294-9.297): the not-detected copy-proof's dry-run report
# (~/edition_upgrade_runs/nd_proof_20261129/restore_dry.tsv), kept beside the snapshot as
# restore_report_20261129.tsv (+ .sha256), 3,953 lines. Was restore_report_20261127.tsv a15bd77e…2d2f (4,419 lines),
# before that restore_report_20261115.tsv e154d8d4…748a (4,412 lines).
REPORT_SHA256 = "2bc1737019d77de172946a5932106be2bee80d506c22944542ae394ecd2ecf34"

REASONS = {1: "no slot (key 2 found none)", 2: "ambiguous",
           3: "update precondition (builder form != recorded old form)",
           4: "insert target not empty", 5: "number + form disagree at the new slot",
           6: "key 1 none / several without key 2's slot", 7: "key conflict"}

Stop, say, real = dr.Stop, dr.say, dr.real


def check(ok, msg):
    say(f"   {'PASS' if ok else 'FAIL'}  {msg}")
    if not ok:
        raise Stop(msg)


def after_count(base, res):
    """G1's expected table after the write (DESIGN 9.120, F1): the base + the inserts - the removes
    (DESIGN 9.269) among the slots that are written (placed, incl. key-2-listed). Never the leave-listed ones."""
    step = {"insert": 1, "remove": -1}
    return base + sum(step.get(x["row"]["action"], 0) for x in res if not x["reason"])


def holds(r, cur):
    """Does the table's row `cur` at the slot already carry what snapshot row `r` leaves there?
    A remove leaves no row; insert / update leave the row's form."""
    if r["action"] == "remove":
        return cur is None
    return bool(cur) and cur[0] == r["form"]


# ── the declared slot lists (DESIGN 9.112 / 9.120 / 9.124, charter 4.9 reason 6) ───────────────
# Both are TSVs made from the 9a DRY RUN's own --report after the ruling chat rules on its member
# list; slots are named by the snapshot's own (book, chapter, verse, old position).
KEY2_HEADER = ["book", "chapter", "verse", "old_position", "new_position"]
LEAVE_HEADER = ["book", "chapter", "verse", "old_position", "reason"]


def load_slot_list(path, header):
    """-> {(book, chapter, verse, old_position): int (new position | reason)}; any malformed or
    repeated line stops the run before the database is opened."""
    out = {}
    with open(real(path), encoding="utf-8") as f:
        lines = [ln.rstrip("\n") for ln in f if ln.strip() and not ln.startswith("#")]
    if not lines or lines[0].split("\t") != header:
        raise Stop(f"{path}: header must be {header}")
    for n, ln in enumerate(lines[1:], 2):
        c = ln.split("\t")
        if len(c) != len(header) or not all(x.isdigit() for x in c[1:]):
            raise Stop(f"{path}: line {n} is not {header}: {ln!r}")
        k = (c[0], int(c[1]), int(c[2]), int(c[3]))
        if k in out:
            raise Stop(f"{path}: {k} listed twice")
        out[k] = int(c[4])
    return out


def slot_key(r):
    return (r["book"], r["chapter"], r["verse"], r["position"])


def check_paths(a, live):
    if dr.is_live(a.db, live):
        raise Stop(f"{a.db} is the live database (or a file named bible.db) — refused. "
                   "The restore runs on COPIES only: the rebuilt copy, before the swap "
                   "(/rebuild-words step 9a).")
    if not os.path.isfile(real(a.db)):
        raise Stop(f"{a.db}: no such file")
    if a.prefill:
        if dr.is_live(a.prefill, live) or not os.path.isfile(real(a.prefill)):
            raise Stop(f"--prefill {a.prefill}: missing, or the live database")
        if real(a.prefill) == real(a.db):
            raise Stop("--prefill and <db> must be two different files")
    if not os.path.isfile(real(a.lexicon)):
        raise Stop(f"--lexicon {a.lexicon}: no such file")
    rep = real(a.report)
    if rep.endswith(".db") or rep in {real(a.db), real(a.snapshot), real(a.lexicon)} \
            or (a.prefill and rep == real(a.prefill)) or dr.is_live(a.report, live):
        raise Stop(f"--report {a.report} must be a new report file, not a database or an input")


def load_snapshot(path):
    say("S   the frozen snapshot")
    rows, hexd = snap.read_snapshot(path)
    say(f"    sha256 {hexd}")
    if SNAPSHOT_SHA256 is not None:
        check(hexd == SNAPSHOT_SHA256, f"checksum = the pinned {SNAPSHOT_SHA256[:16]}…")
    keys = {(r["verse_id"], r["position"]) for r in rows}
    acts = Counter(r["action"] for r in rows)
    check(len(rows) == N_ROWS and len(keys) == N_ROWS,
          f"{len(rows):,} rows, {len(keys):,} distinct slots (expect {N_ROWS:,})")
    check((acts["insert"], acts["update"], acts["remove"]) == (N_INSERT, N_UPDATE, N_REMOVE)
          and set(acts) <= {"insert", "update", "remove"},
          f"insert {acts['insert']:,} / update {acts['update']:,} / remove {acts['remove']:,} "
          f"(expect {N_INSERT:,} / {N_UPDATE:,} / {N_REMOVE:,})")
    bad = [r for r in rows if bool(r["form"]) == (r["action"] == "remove")
           or (r["action"] in ("update", "remove")) != (r["old_form"] is not None)]
    check(not bad, f"a form on every insert / update and none on a remove; old form present exactly on "
                   f"updates and removes ({len(bad)} bad)")
    return rows, hexd


def lemmas(con, keys):
    """(verse_id, position) -> the lemma build_abp_translit.py romanizes with (one query)."""
    want = set(keys)
    out = {}
    for v, p, lem in con.execute(
            "SELECT w.verse_id, w.position, COALESCE(l.lemma,'') FROM words w "
            "LEFT JOIN lexicon l ON l.strongs_g = w.strongs_base"):
        if (v, p) in want:
            out[(v, p)] = lem
    return out


def translit_would_change(con):
    """Rows whose stored translit != what build_abp_translit.py would write — same SQL as
    build_abp_translit.py:85-91 (and apply_abp_surface_fill.translit_stale_outside)."""
    from build_abp_translit import romanize
    return [(v, p) for v, p, f, t, lem in con.execute(
        "SELECT s.verse_id, s.position, s.form, s.translit, COALESCE(l.lemma,'') FROM abp_surface s "
        "JOIN words w ON w.verse_id=s.verse_id AND w.position=s.position "
        "LEFT JOIN lexicon l ON l.strongs_g = w.strongs_base WHERE s.form IS NOT NULL AND s.form <> ''")
        if romanize(f, lem) != (t or "")]


# ── the re-key (read-only) ───────────────────────────────────────────────────
def evaluate(con, rows, lex, restoring, key2=None, leave=None):
    """One pass over the snapshot -> list of result dicts. `restoring` = the table is at the
    builder base (preconditions 3/4 apply); else the ALREADY check (each placed slot must
    already hold its form). key2 / leave = the declared lists (DESIGN 9.120): a key-2-listed
    slot must be reason 6 or 7 (7 since DESIGN 9.124) with exactly the listed key-2 slot (never
    key 1's), and is then placed there and runs
    the SAME preconditions and Lexicon check as any placed slot; a leave-listed slot must end
    unplaced with exactly its listed reason. Any other outcome sets list_err (G2 STOPs)."""
    from apply_abp_surface_fill import LEXICON_CLASSES        # the ONE class list
    from census_abp_surface_glued import agree                # the ONE number + form rule
    key2, leave = key2 or {}, leave or {}
    vids = {r["verse_id"] for r in rows}
    new_w = dr.words_for(con, vids)
    surface = dr.surface(con)
    out = []
    for r in rows:
        vid = r["verse_id"]
        new_rows = new_w.get(vid, [])
        k2 = dr.key2_at(r["strongs"], r["k2_ordinal"], new_rows)
        k1 = dr.key1_at(r["strongs"], r["english"], new_rows)
        reason, detail = dr.decide(k2, k1)
        sk, listed, list_err = slot_key(r), "", ""
        if sk in key2:
            listed = "key2"
            if reason in (6, 7) and k2[0] == "one" and k2[1] == key2[sk]:
                reason, detail = 0, "key-2 alone (listed)"
            elif reason in (6, 7):
                list_err = f"on the key-2 list at new position {key2[sk]}, key 2 now finds {k2[1]}"
            else:
                list_err = f"on the key-2 list but {'places normally' if not reason else f'reason {reason}'}"
        np = k2[1] if reason == 0 else None
        state, lexres = "", "uncovered"
        if reason == 0:
            cur = surface.get((vid, np))
            if not restoring and leave.get(sk) in (3, 4):
                # a slot left unwritten at the restore for a precondition (3/4) cannot re-run that
                # precondition once the rest of the fill is in; it must simply not hold the fill form
                if holds(r, cur):
                    list_err = f"on the leave list (reason {leave[sk]}) but its slot holds the fill form"
                else:
                    reason, detail = leave[sk], "left unwritten at the restore (leave list)"
            elif not restoring:
                state = "already" if holds(r, cur) else "missing"
            elif r["action"] in ("update", "remove") and (cur is None or cur[0] != r["old_form"]):
                reason, detail = 3, f"builder form {cur[0] if cur else None!r} != old {r['old_form']!r}"
            elif r["action"] == "insert" and cur is not None:
                reason, detail = 4, f"slot holds {cur[0]!r}"
        want = LEXICON_CLASSES.get(r["cls"]) if r["action"] != "remove" else None
        if reason == 0 and want:
            s = next(x[1] for x in new_rows if x[0] == np)
            ag = agree(lex, s, r["form"])
            lexres = "pass" if ag in want else "fail"
            if lexres == "fail":
                reason, detail = 5, f"agree() -> {ag}"
        if listed == "key2" and reason and not list_err:
            list_err = f"on the key-2 list but fails at its key-2 slot: reason {reason} {detail}"
        if sk in leave:
            listed = "leave"
            if reason != leave[sk] and not list_err:
                list_err = (f"on the leave list (reason {leave[sk]}) but "
                            + ("now places" if not reason else f"now reason {reason}"))
        if listed:
            detail = f"{detail} [{listed}-listed]"
        out.append(dict(row=r, k2=k2, k1=k1, reason=reason, detail=detail, lex=lexres,
                        new_pos=np if reason == 0 else None, state=state, listed=listed,
                        list_err=list_err))
    return out


def write_report(path, res):
    with open(real(path), "w", encoding="utf-8", newline="\n") as f:
        f.write("book\tchapter\tverse\told_position\tnew_position\taction\tcls\tis_pn\tform\t"
                "key2\tkey1\tresult\treason\tdetail\tlexicon\n")
        for x in res:
            r = x["row"]
            f.write("\t".join(str(v) for v in (
                r["book"], r["chapter"], r["verse"], r["position"],
                "" if x["new_pos"] is None else x["new_pos"], r["action"], r["cls"], r["is_pn"],
                r["form"] or "", f"{x['k2'][0]}:{x['k2'][1]}", f"{x['k1'][0]}:{x['k1'][1]}",
                "placed" if not x["reason"] else "unplaced", x["reason"] or "", x["detail"],
                x["lex"])) + "\n")


def table_diff(con, other):
    """(rows only in <db>, rows only in other) for abp_surface, whole rows."""
    con.execute(f"ATTACH DATABASE '{Path(real(other)).as_uri()}?mode=ro' AS pf")
    try:
        a = con.execute("SELECT count(*) FROM (SELECT * FROM main.abp_surface EXCEPT "
                        "SELECT * FROM pf.abp_surface)").fetchone()[0]
        b = con.execute("SELECT count(*) FROM (SELECT * FROM pf.abp_surface EXCEPT "
                        "SELECT * FROM main.abp_surface)").fetchone()[0]
    finally:
        con.execute("DETACH DATABASE pf")
    return a, b


# ── the write (copies only) ──────────────────────────────────────────────────
def apply(db, res, base, expected):
    """Writes ONLY the placed slots (key-2-listed ones included); leave-listed slots are never
    written (DESIGN 9.120, F2b). base / expected = G1a's table and G1's after-count."""
    from build_abp_translit import romanize
    from census_abp_surface_glued import NB
    say("W   APPLY — one transaction, abp_surface only")
    res = [x for x in res if not x["reason"] and x["listed"] != "leave"]     # never a leave-listed slot
    con = sqlite3.connect(f"file:{real(db)}", uri=True, isolation_level=None)
    con.execute("PRAGMA busy_timeout=60000")
    try:
        jm = con.execute("PRAGMA journal_mode").fetchone()[0].lower()
        check(jm == "delete", f"journal mode {jm!r} (must be 'delete'; never WAL on PA)")
        con.execute("BEGIN IMMEDIATE")
        try:
            before = dr.surface(con)
            check(len(before) == base, f"table still {len(before):,} rows under the write lock")
            todo = [(x["row"], (x["row"]["verse_id"], x["new_pos"])) for x in res]
            lem = lemmas(con, [k for _, k in todo])
            tl = {}
            for r, k in todo:
                if k not in lem:
                    raise Stop(f"no word row at new slot {k}")
                if r["action"] != "remove":
                    tl[k] = romanize(r["form"], lem[k])
            for r, (v, p) in todo:
                if r["action"] == "update":
                    cur = con.execute("UPDATE abp_surface SET form=?, translit=? WHERE verse_id=? "
                                      "AND position=? AND form=?", (r["form"], tl[(v, p)], v, p,
                                                                     r["old_form"]))
                    if cur.rowcount != 1:
                        raise Stop(f"update {r['book']} {r['chapter']}:{r['verse']} pos {p}: "
                                   "old form not as recorded")
                elif r["action"] == "remove":               # DESIGN 9.269: only the recorded builder row
                    cur = con.execute("DELETE FROM abp_surface WHERE verse_id=? AND position=? AND form=?",
                                      (v, p, r["old_form"]))
                    if cur.rowcount != 1:
                        raise Stop(f"remove {r['book']} {r['chapter']}:{r['verse']} pos {p}: "
                                   "old form not as recorded")
                else:                                       # a filled slot raises: no overwrite
                    con.execute("INSERT INTO abp_surface (verse_id, position, form, translit) "
                                "VALUES (?,?,?,?)", (v, p, r["form"], tl[(v, p)]))
            say("   post-write checks (before COMMIT):")
            n = con.execute("SELECT count(*) FROM abp_surface").fetchone()[0]
            check(n == expected, f"G1 abp_surface = {n:,} rows (expect {expected:,} exactly)")
            after = dr.surface(con)
            wk = {k for _, k in todo}
            bad = [k for r, k in todo if after.get(k) != (None if r["action"] == "remove" else (r["form"], tl[k]))]
            check(not bad, f"the {len(todo):,} written rows = snapshot form + new-slot translit, "
                           f"a remove slot empty ({len(bad)} differ)")
            other = [k for k in set(after) | set(before) if k not in wk and after.get(k) != before.get(k)]
            check(not other, f"every other row unchanged ({len(other)} differ)")
            ins = {k for r, k in todo if r["action"] == "insert"}
            rem = {k for r, k in todo if r["action"] == "remove"}
            check(set(after) - set(before) == ins, "new rows = exactly the insert slots")
            check(set(before) - set(after) == rem, "rows gone = exactly the remove slots")
            g6 = [k for r, k in todo if r["form"] and (NB in r["form"] or "ἡ" in r["form"])]
            check(not g6, f"written forms carry no NBSP and no ἡ ({len(g6)} fail)")
            con.execute("COMMIT")
            say("   COMMITTED")
        except BaseException:
            if con.in_transaction:
                con.execute("ROLLBACK")
                say("   ROLLED BACK — the copy is exactly as it was before this step")
            raise
        say("T   after the write")
        stale = translit_would_change(con)
        check(not stale, f"build_abp_translit.py's rule would change {len(stale)} row(s) (expect 0)")
        qc = con.execute("PRAGMA quick_check").fetchall()
        check(qc == [("ok",)], f"quick_check {qc[:3]}")
        return n
    finally:
        con.close()


# ── main ─────────────────────────────────────────────────────────────────────
def run(a, live=dr.LIVE):
    check_paths(a, live)
    from census_abp_surface_glued import Lexicon
    say("=" * 78)
    say(f"restore_surface_fill — {'APPLY (copy only)' if a.apply else 'DRY RUN, read-only'}")
    say(f"  db        {real(a.db)}  ({os.path.getsize(real(a.db)):,} bytes)")
    say(f"  snapshot  {real(a.snapshot)}")
    say("=" * 78)
    rows, hexd = load_snapshot(a.snapshot)
    base = a.base
    key2 = load_slot_list(a.key2_alone, KEY2_HEADER) if a.key2_alone else {}
    leave = load_slot_list(a.leave_unplaced, LEAVE_HEADER) if a.leave_unplaced else {}
    if key2 or leave or a.key2_alone or a.leave_unplaced:
        say("L   the declared slot lists")
        snap_keys = {slot_key(r) for r in rows}
        stray = sorted(k for k in list(key2) + list(leave) if k not in snap_keys)
        both = sorted(set(key2) & set(leave))
        check(not stray, f"every listed slot is a snapshot slot ({len(stray)} not: {stray[:3]})")
        check(not both, f"no slot on both lists ({len(both)}: {both[:3]})")
        say(f"    key-2 list {len(key2):,} slot(s) · leave list {len(leave):,} slot(s)")

    con = dr.ro(a.db)
    try:
        say("V   verse ids")
        vt = dr.verses(con)
        badv = [r for r in rows if vt.get(r["verse_id"]) != (r["book"], r["chapter"], r["verse"])]
        check(not badv, f"every snapshot verse_id names the same verse in <db> ({len(badv)} differ)")
        n0 = con.execute("SELECT count(*) FROM abp_surface").fetchone()[0]
        restoring = n0 == base
        diff = None
        if a.prefill and restoring:
            say("G1b builder table vs the pre-fill copy (same-code rebuild)")
            diff = table_diff(con, a.prefill)
            say(f"   rows only in <db> {diff[0]:,} · only in the pre-fill copy {diff[1]:,} (expect 0 / 0)")
        say("    loading the Analytical Lexicon …")
        lex = Lexicon(real(a.lexicon))
        say("RE-KEY + preconditions")
        res = evaluate(con, rows, lex, restoring, key2, leave)
    finally:
        con.close()
    expected = after_count(base, res)
    say("G1a builder chain's table")
    if not restoring and n0 != expected:
        check(False, f"abp_surface = {n0:,} rows — expect {base:,} (step 9 done, fill "
                     f"not yet restored) or {expected:,} (already restored)")
    say(f"   {'PASS' if restoring else 'NOTE'}  abp_surface = {n0:,} rows "
        f"({'= the builder base' if restoring else '= the restored total: checking ALREADY'})")
    write_report(a.report, res)

    placed = [x for x in res if x["reason"] == 0]
    unplaced = [x for x in res if x["reason"]]
    list_bad = [x for x in res if x["list_err"]]
    undeclared = [x for x in unplaced if x["listed"] != "leave"]
    agreement = Counter(x["detail"] for x in placed)
    weak = [x for x in placed if x["detail"] == "agree-weak"]
    moved = [x for x in placed if x["new_pos"] != x["row"]["position"]]
    by_reason = Counter(x["reason"] for x in unplaced)
    p_ins = sum(1 for x in placed if x["row"]["action"] == "insert")
    p_rem = sum(1 for x in placed if x["row"]["action"] == "remove")
    p_upd = len(placed) - p_ins - p_rem

    if weak:
        say(f"\nAGREE-WEAK rows ({len(weak):,}): key 1 found several slots, key 2's among them "
            "(the verse repeats the same number + English) — verse · position · English · key-1 slots")
        for x in weak:
            r = x["row"]
            say(f"    {r['book']} {r['chapter']}:{r['verse']} · pos {r['position']}→{x['new_pos']} · "
                f"{r['english']!r} · {x['k1'][1]}")
    if unplaced:
        say(f"\nUNPLACED rows ({len(unplaced):,}): verse · old pos · action · reason")
        for x in unplaced:
            r = x["row"]
            say(f"    {r['book']} {r['chapter']}:{r['verse']} · pos {r['position']} · {r['action']} · "
                f"reason {x['reason']} {x['detail']}")
    if moved:
        say(f"\nPLACED rows that MOVED ({len(moved):,}): verse · old pos → new pos")
        for x in moved[:200]:
            r = x["row"]
            say(f"    {r['book']} {r['chapter']}:{r['verse']} · {r['position']} → {x['new_pos']}")
    if list_bad:
        say(f"\nLISTED slots that do not resolve as listed ({len(list_bad):,}): verse · old pos · why")
        for x in list_bad:
            r = x["row"]
            say(f"    {r['book']} {r['chapter']}:{r['verse']} · pos {r['position']} · {x['list_err']}")

    n_key2 = sum(1 for x in placed if x["listed"] == "key2")
    n_leave = sum(1 for x in unplaced if x["listed"] == "leave")
    say(f"\n  per-slot report: {real(a.report)} ({len(res):,} rows)")
    say("\nSUMMARY (expected | actual)")
    say(f"  snapshot rows             {N_ROWS:,} | {len(rows):,}   sha256 {hexd[:16]}…")
    say(f"  table before              {base:,} | {n0:,}")
    if diff is not None:
        say(f"  vs pre-fill copy          0 / 0 | {diff[0]:,} / {diff[1]:,}")
    say(f"  placed                    {N_ROWS - len(leave):,} | {len(placed):,}   (agree-strong "
        f"{agreement.get('agree-strong', 0):,} · agree-weak {agreement.get('agree-weak', 0):,}"
        + (f" · key-2 listed {n_key2:,})" if key2 or leave else ")"))
    say(f"  unplaced                  {len(leave):,} | {len(unplaced):,}   "
        + " · ".join(f"r{n} {by_reason[n]:,}" for n in sorted(by_reason))
        + (f"   (leave-listed {n_leave:,})" if leave else ""))
    if key2 or leave:
        say(f"  listed slots not as listed 0 | {len(list_bad):,}")
    say(f"  placed inserts / updates  {N_INSERT:,} / {N_UPDATE:,} | {p_ins:,} / {p_upd:,}")
    if N_REMOVE or p_rem:
        say(f"  placed removes            {N_REMOVE:,} | {p_rem:,}")
    say(f"  placed rows that moved    — | {len(moved):,}")
    say(f"  Lexicon witness (placed)  — | {dict(sorted(Counter(x['lex'] for x in placed).items()))}")
    if N_REMOVE or p_rem:
        say(f"  G1 after-count            base {base:,} + inserts written {expected - base + p_rem:,} "
            f"- removes {p_rem:,} = {expected:,}")
    else:
        say(f"  G1 after-count            base {base:,} + inserts written {expected - base:,} = {expected:,}")

    if not restoring:
        missing = [x for x in placed if x["state"] != "already"]
        ok = not undeclared and not list_bad and not missing
        say(f"  already holding its form  {len(placed):,} | {len(placed) - len(missing):,}")
        say("RESULT: " + ("ALREADY RESTORED — nothing to write" if ok else
                          "FAIL — table is at the restored total but not every slot holds its form"))
        return 0 if ok else 1

    gates_ok = not undeclared and not list_bad and (diff is None or diff == (0, 0))
    if not a.apply:
        say("RESULT: DRY RUN COMPLETE — nothing written to any database · "
            + ("every gate PASSES (an --apply would write)" if gates_ok else
               "a gate FAILS (an --apply would write NOTHING)"))
        return 0 if gates_ok else 1
    if not gates_ok:
        say("RESULT: STOPPED before any write — " +
            ("G1b builder table != pre-fill copy" if diff not in (None, (0, 0)) else
             f"G2 {len(undeclared):,} slot(s) unplaced and not leave-listed, {len(list_bad):,} "
             f"listed slot(s) not as listed") + " · nothing written")
        return 1
    n1 = apply(a.db, res, base, expected)
    say(f"  G1 table after            {expected:,} | {n1:,}")
    say("RESULT: RESTORED, ALL CHECKS PASS (on a copy)")
    return 0


def main(argv=None, live=dr.LIVE):
    ap = argparse.ArgumentParser(description="Re-apply the frozen abp_surface fill (copies only).")
    ap.add_argument("db")
    ap.add_argument("--snapshot", required=True)
    ap.add_argument("--lexicon", required=True)
    ap.add_argument("--report", required=True)
    ap.add_argument("--prefill")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--base", type=int, default=None,
                    help=f"the builder chain's table total the fill is laid on (G1a; default {ROWS_BASE:,})")
    ap.add_argument("--key2-alone", metavar="TSV",
                    help="declared reason-6 / reason-7 slots to place by key 2 alone (DESIGN 9.120, 9.124)")
    ap.add_argument("--leave-unplaced", metavar="TSV",
                    help="declared slots to leave unplaced, each with its reason (DESIGN 9.120)")
    a = ap.parse_args(argv)
    if a.base is None:
        a.base = ROWS_BASE                 # read at call time, so a test's ROWS_BASE takes effect
    try:
        return run(a, live)
    except Stop as e:
        say(f"\nSTOPPED: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
