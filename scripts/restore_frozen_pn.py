#!/usr/bin/env python3
"""restore_frozen_pn.py — rebuild-chain step 8b, BEFORE retire_hebrew_identity.

A fresh words rebuild + import_tipnr writes TIPNR's Hebrew numbers onto the
proper-noun slots — but import_tipnr re-breaks hand fixes (Cushi H3569 comes
back as H3570) and can fill or miss slots differently than the frozen record.
retire_hebrew_identity verifies every row against the frozen record and halts
on the first mismatch, so those drifted slots must be put back FIRST.

The oracle is pn_greek_identity.hebrew_base — proven a byte-for-byte carrier
of the frozen pn_hebrew_xref record (JP-run check 4, 2026-08-01, receipt
docs/tickets/RECLASS_catchup_declaration.md; retire_hebrew_identity re-proves
it on every --fresh-rebuild run before dropping anything).

What it does, per identity row EXCEPT class 'abp-tag' (those slots carry
their Greek number straight from the build and are never touched):
  expected = hebrew_base, or '*' where the frozen record says the slot never
  had one; any words slot not at its expected value is set to it.
  (Exception, DESIGN §9.308: the 16 abp-tag rows of the §9.96 hand restore,
  pinned in ABPTAG_FILE, are put back to the record's Greek number in their
  own guarded branch — see abptag_plan().)

Declared expectation: 6 slots (the 2Sa 18 Cushi class, H3570 -> H3569).
RE-DECLARED at the 8/1 ride from this script's own full-population dry-run
on the real fresh build: 28,961 slots checked, exactly the 6 Cushi differed.
The first declaration said 363 ("357 hand-fix-zone + 6 Cushi") — the 357 was
ported from a memory line about the G707-session census without verifying
what that census compared; it was never fresh-import drift. Evidence of
agreement everywhere else: the 1,085 still-'*' slots after import match the
frozen record's always-'*' count to the row. A different count HALTS.

SUPERSEDED 2026-08-05 (lane-② ride, reviewer-ruled): the "6" figure is itself
stale — the member derivation split it 5 clean renumbers + 3 Cushi-verse
position churn, entangled with 2,520 slots the PN-star pass legitimately
moved (attribution: scripts/cross_restore_vs_plan.py, zero unattributed).
The Cushi hand fix is now NAME-keyed (scripts/apply_cushi_namekeyed.py) and
the frozen record was re-baselined to the new geometry. The next ride's
expectation must be RE-DECLARED from its own dry-run against the NEW record.
The --expect override is REMOVED (same ruling): the one thing the 2026-08-05
HALT proved is that an override must never absorb a geometry change — a
count mismatch here always ends in a member-level attribution, never a flag.

Usage (PA, JP runs, on the rebuild copy AFTER finish_rebuild.sh):
  python3 scripts/restore_frozen_pn.py ~/bible-db/bible_test.db           # dry-run
  python3 scripts/restore_frozen_pn.py ~/bible-db/bible_test.db --apply
"""
import os
import sqlite3
import sys

DB = next((a for a in sys.argv[1:] if not a.startswith("--")),
          os.path.expanduser("~/bible-db/bible_test.db"))
APPLY = "--apply" in sys.argv

# RE-DECLARED 2026-10-25 (rebuild-trap G4 test, CHARTER_rebuild_trap_fix.md; JP ruling): 8.
# A fresh rebuild copy of live (same code as live's 8/5 ride; repair chain log identical)
# HALTED here at 8 vs the stale 6. Receipt, JP-run PA reads 2026-10-25: all 8 members are
# Cushi H3570 -> H3569 at 2Sa 18:21@4/@13, 18:22@19, 18:23@23, 18:31@3/@8, 18:32@6/@16 —
# (a) live has exactly 8 'Cushi' slots in 2Sa 18, at those 8 positions; (b) the independent
# name-keyed fix (apply_cushi_namekeyed.py, dry run on the same copy) lists the same 8 slots
# and refuses only Jer 36 / Zep 1 (H3570 by design). Why it was 6 was not re-traced (the note
# above ties it to the 8/5 name moves); 8 is the full 2Sa 18 Cushi set, attributed member for member.
# RE-DECLARED 2026-11-06 (edition upgrade, DESIGN §9.94 (a), ruling chat): 178 = 8 CUSHI + 168 OTHER
# + 2 re-keyed (Est 5:9@12 '*'->'H2001', Jos 5:15@27 'H3091'->'*'); MOVED 0 after the §9.94 (b) re-key
# of 6 identity records (tests/fixtures/edition_upgrade/pn_greek_identity_key_moves_20261106.tsv).
# Receipt: the 8B1 dry run on bible_edupg_test_built_20261102.db (~/edition_upgrade_runs/xref8b1_20261106.log,
# 182 = 8 / 6 / 168, every member listed). The 168 are the edition build's English (brackets, joined cells,
# blank name cells, spellings, step-7 correction order) against live's frozen record; restore-all keeps
# live's identity on the same Greek word (census: 0 Strong's changes outside the 10 reorder verses).
EXPECT = 178
# TEST FIXTURES ONLY (the sanctioned --expect-split pattern): the harness sets
# the declared figure for synthetic dbs via env, never via a runtime flag.
if os.environ.get("RESTORE_EXPECT_FIXTURE"):
    EXPECT = int(os.environ["RESTORE_EXPECT_FIXTURE"])
# FOLDED 2026-12-08 (DESIGN §9.308 (3)): the §9.96 ABPTAG-RESTORE (a one-time block on the
# edition's built copy, 11/6, between 8b.1 and 8b.2) put 16 abp-tag rows' strongs_base back to
# the frozen record's greek_strongs. It was never folded into the chain, so a fresh build stands
# at the 11/6 built values and 8b.2 halts on (23928,2) (the 12/8 redraw re-run). Its own branch
# here: the 16 rows are pinned in ABPTAG_FILE (from the 11/6 block's ROWS); each is guarded on
# its exact english, strongs and before value; already at the record = no-op; anything else
# HALTS before any write. Drift on any OTHER abp-tag row is not touched: 8b.2 still halts on it.
ABPTAG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests", "fixtures",
                           "edition_upgrade", "abptag_restore_20261106.tsv")
ABPTAG_SHA = "e0c7f15d2ff3b14206eaab925a2eb9a84a8eb095b0655fba2c49a22de405c306"
ABPTAG_ROWS = 16
# TEST FIXTURES ONLY (same pattern as RESTORE_EXPECT_FIXTURE): a synthetic file for synthetic dbs.
if os.environ.get("RESTORE_ABPTAG_FIXTURE"):
    ABPTAG_FILE, ABPTAG_SHA, ABPTAG_ROWS = os.environ["RESTORE_ABPTAG_FIXTURE"], None, None
if "--expect" in sys.argv:
    print("HALT: --expect was removed (reviewer ruling 2026-08-05) — a count "
          "mismatch is attributed by member (cross_restore_vs_plan.py) and the "
          "declared figure re-declared in code, never overridden at run time.")
    sys.exit(1)


def fail(msg):
    print(f"\nHALT: {msg}")
    sys.exit(1)


def abptag_plan(conn):
    """§9.308 (3): the 16 pinned abp-tag rows -> (fixes, already-at-record). HALTS on anything else."""
    import csv
    import hashlib
    with open(ABPTAG_FILE, "rb") as f:
        raw = f.read()
    if ABPTAG_SHA is not None and hashlib.sha256(raw).hexdigest() != ABPTAG_SHA:
        fail(f"{ABPTAG_FILE} is not the pinned file (sha256 {hashlib.sha256(raw).hexdigest()}).")
    pinned = list(csv.DictReader(raw.decode("utf-8").splitlines(), delimiter="\t"))
    if ABPTAG_ROWS is not None and len(pinned) != ABPTAG_ROWS:
        fail(f"{ABPTAG_FILE} holds {len(pinned)} rows, not {ABPTAG_ROWS}.")
    fixes, done = [], []
    for p in pinned:
        vid, pos, ref = int(p["verse_id"]), int(p["position"]), p["ref"]
        g = conn.execute("SELECT source, greek_strongs FROM pn_greek_identity "
                         "WHERE verse_id=? AND position=?", (vid, pos)).fetchall()
        if len(g) != 1 or g[0]["source"] != "abp-tag" or g[0]["greek_strongs"] != p["record"]:
            fail(f"ABPTAG {ref} ({vid},{pos}): the identity row is "
                 f"{[tuple(x) for x in g]!r}, not one abp-tag row with {p['record']!r}.")
        w = conn.execute("SELECT rowid AS wrow, english, strongs, strongs_base FROM words "
                         "WHERE verse_id=? AND position=?", (vid, pos)).fetchall()
        if len(w) != 1:
            fail(f"ABPTAG {ref} ({vid},{pos}): {len(w)} words rows, not 1.")
        w = w[0]
        if (w["english"], w["strongs"]) != (p["english"], p["strongs"]):
            fail(f"ABPTAG {ref} ({vid},{pos}): words carries english {w['english']!r} / strongs "
                 f"{w['strongs']!r}, pinned {p['english']!r} / {p['strongs']!r}.")
        if w["strongs_base"] == p["record"]:
            done.append((vid, pos, ref, p["record"]))
        elif w["strongs_base"] == p["before"]:
            fixes.append((p["record"], w["wrow"], vid, pos, ref, p["before"]))
        else:
            fail(f"ABPTAG {ref} ({vid},{pos}): strongs_base {w['strongs_base']!r} is neither the "
                 f"pinned before {p['before']!r} nor the record {p['record']!r}.")
    return pinned, fixes, done


def main():
    print(f"{'[APPLY] ' if APPLY else '[DRY-RUN] '}restore_frozen_pn -> {DB}\n")
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=DELETE")
    conn.execute("PRAGMA busy_timeout=10000")

    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                        "AND name='pn_greek_identity'").fetchone():
        fail("pn_greek_identity absent — the frozen record is not on this copy.")

    rows = conn.execute("""
        SELECT g.verse_id, g.position, g.hebrew_base, g.source,
               w.rowid AS wrow, w.strongs_base AS cur, w.english_head
        FROM pn_greek_identity g
        LEFT JOIN words w ON w.verse_id = g.verse_id AND w.position = g.position
        WHERE g.source != 'abp-tag'
    """).fetchall()

    fixes = []
    for r in rows:
        if r["wrow"] is None:
            fail(f"identity row ({r['verse_id']},{r['position']}) has no words "
                 "row — position drift; stop before restoring anything.")
        expected = r["hebrew_base"] if r["hebrew_base"] is not None else "*"
        if r["cur"] != expected:
            fixes.append((expected, r["wrow"], r["verse_id"], r["position"],
                          r["cur"], r["english_head"]))

    print(f"checked {len(rows):,} frozen-record slots (abp-tag excluded); "
          f"{len(fixes)} differ from the frozen record (declared {EXPECT}):")
    for exp, _, vid, pos, cur, head in fixes:
        print(f"  ({vid},{pos}) {head or '?'}: {cur!r} -> {exp!r}")
    if len(fixes) != EXPECT:
        fail(f"restore count {len(fixes)} != declared {EXPECT} — the drift "
             "set moved since the census; attribute the member list above "
             "(scripts/cross_restore_vs_plan.py) and re-declare in code — "
             "there is no runtime override.")

    pinned, tag_fixes, tag_done = abptag_plan(conn)
    print(f"\nABPTAG (§9.96 fold, §9.308): {len(pinned)} pinned abp-tag rows; "
          f"{len(tag_fixes)} to restore, {len(tag_done)} already at the record:")
    for rec, _, vid, pos, ref, before in tag_fixes:
        print(f"  ({vid},{pos}) {ref}: {before!r} -> {rec!r}")

    if not APPLY:
        print("\n[DRY RUN] No changes written. Re-run with --apply.")
        conn.close()
        return

    conn.executemany("UPDATE words SET strongs_base=? WHERE rowid=?",
                     [(exp, wrow) for exp, wrow, *_ in fixes])
    conn.executemany("UPDATE words SET strongs_base=? WHERE rowid=?",
                     [(rec, wrow) for rec, wrow, *_ in tag_fixes])
    conn.commit()
    tag_off = sum(conn.execute("SELECT count(*) FROM words WHERE verse_id=? AND position=? "
                               "AND strongs_base IS NOT ?",
                               (int(p["verse_id"]), int(p["position"]), p["record"])).fetchone()[0]
                  for p in pinned)
    print(f"\nABPTAG: restored {len(tag_fixes)}; pinned rows still off the record: {tag_off} (must be 0)")
    if tag_off:
        conn.close()
        fail("ABPTAG rows still disagree with the record after restore — do NOT continue the chain.")

    remaining = conn.execute("""
        SELECT count(*) FROM pn_greek_identity g
        JOIN words w ON w.verse_id = g.verse_id AND w.position = g.position
        WHERE g.source != 'abp-tag'
          AND w.strongs_base != COALESCE(g.hebrew_base, '*')
    """).fetchone()[0]
    print(f"\nrestored {len(fixes)} slot(s); slots still off the frozen "
          f"record: {remaining} (must be 0)")
    conn.close()
    if remaining:
        fail("slots still disagree with the frozen record after restore — "
             "do NOT continue the chain.")
    print("Done — retire_hebrew_identity may now run (--fresh-rebuild).")


if __name__ == "__main__":
    main()
