#!/usr/bin/env python3
"""Read-only: lane B's inputs (DESIGN 9.302 (4)-(6), 9.303 (7)-(9)) - everything on and around the rows lane A's
build changes, so B's rows file is drawn from read values, never from a guess.

For each verse with a refused move in the lane-A proof (its refused.tsv, sha-pinned), the build is re-run with
the split refusal OFF (as it wrote live) and ON (lane A), app step included, the way read_split_refusal_20261201.py
does it; every position whose final row differs OFF vs ON is a CHANGED ROW. For each changed row it reads, from
live: every words column, the printed form (abp_surface), every active correction (any ledger), every
pn_slot_binding row and every lane-3 op on that (verse, position); and it lays the live row against the OFF build
column by column (english, english_head, strongs, strongs_base, greek_pos, bracket_id, italic, italic_words,
smcap_words, morph, lemma) - a live cell that is not the OFF build's is listed, with the dash fold ("--" written
"—" by the finish step) counted apart. It also counts saved notes in notes.db anchored in these verses
(word-spot anchors and whole-verse ones; counts only - no note content is read out).

Checks (CHECK, exit 2, if any fails): live figures as last read; the verses = the proof's 177; changed rows = the
proof's 360; on every verse every row outside the changed rows is the same OFF and ON.

  python3 -u scripts/read_split_refusal_inputs_20261201.py --out DIR --refused FILE [--db PATH] [--notes PATH]

Opens bible.db and notes.db read-only (mode=ro). Writes only rows.tsv, live_vs_off.tsv, verses.tsv in --out.
Exit 0 = every check passed; 2 = a check failed; 1 = stopped.
"""
import argparse
import contextlib
import csv
import hashlib
import io
import json
import os
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import build_words_from_abp as BW  # noqa: E402

DB = ROOT / "bible.db"
NOTES = ROOT / "notes.db"
WORDS_N, VERSES_N, SURFACE_N, ACTIVE_N = 626309, 31237, 394382, 1826          # DESIGN 9.297-9.303
REFUSED_SHA = "5b9d8d9d213fc9e831eb9d06bb18690c19895a2b4bc79e6b9ecbc1a128126fe2"  # the lane-A proof (9.303)
PROOF_VERSES, PROOF_ROWS = 177, 360
COLS = ("english", "english_head", "strongs", "strongs_base", "greek_pos", "bracket_id", "italic", "italic_words",
        "smcap_words", "morph", "lemma")
# build row tuple index for each column (strongs_base is bare in the build, G-prefixed on live)
IDX = {"english": 1, "english_head": 2, "strongs": 3, "strongs_base": 4, "greek_pos": 5, "bracket_id": 6,
       "italic": 7, "italic_words": 8, "smcap_words": 9, "morph": 10, "lemma": 11}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def norm_build(col, v):
    """A build cell as live stores it: strongs_base G-prefixed (as _prefix_base at insert); '' and None alike."""
    if col == "strongs_base" and v and v != "*" and not str(v).startswith(("G", "H")):
        return "G" + str(v)
    return None if v == "" else v


def norm_live(v):
    return None if v == "" else v


def dash_only(a, b):
    """True when a and b differ only by the finish step's dash fold ('--' -> '—')."""
    return isinstance(a, str) and isinstance(b, str) and a.replace(" --", " —").replace("--", "—") == b


def fmt(x):
    return "\\N" if x is None else str(x).replace("\t", " ").replace("\n", " ")


def build_both(app, key, raw, lex, ren, names, rahlfs, tagnt):
    """-> {False: rows, True: rows} (refusal OFF / ON), the build's final rows for the verse."""
    real = BW._split_compounds
    out = {}
    for refuse in (False, True):
        def wrapped(rows, lx, carry=False, ren=None, refuse_helpers=True, refusals=None, _r=refuse):
            return real(rows, lx, carry, ren=ren, refuse_helpers=_r and refuse_helpers, refusals=refusals)
        BW._split_compounds = wrapped
        try:
            wds, corrs = BW._pronoun_corrections(key[0], key[1], key[2], raw, rahlfs, tagnt, [])
            old_refused = []
            old = BW.build_verse_words(wds, [], lex, ren=ren, article_refusals=[], names=names, pn_star_refusals=[],
                                       split_refusals=old_refused)
            out[refuse] = app.apply(key, raw, corrs, old, [], lex, ren=ren, names=names, old_refused=old_refused)
        finally:
            BW._split_compounds = real
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(DB))
    ap.add_argument("--notes", default=str(NOTES))
    ap.add_argument("--out", required=True)
    ap.add_argument("--refused", required=True)
    args = ap.parse_args(argv)
    bad = 0
    if sha(args.refused) != REFUSED_SHA:
        print(f"SPLIT REFUSAL INPUTS: STOP - {args.refused} is not the lane-A proof's refused.tsv")
        return 1
    with open(args.refused, encoding="utf-8", newline="") as f:
        ref = [r for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE) if r["kind"] == "refused"]
    want = {}
    for r in ref:
        b, cv = r["verse"].split(" ")
        c, v = cv.split(":")
        want[r["verse"]] = (b, int(c), int(v))
    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    try:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        w, v, s = (conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("words", "verses", "abp_surface"))
        a = conn.execute("SELECT count(*) FROM abp_corrections WHERE status='active' AND applied_at='ingest'").fetchone()[0]
        ok = (w, v, s, a) == (WORDS_N, VERSES_N, SURFACE_N, ACTIVE_N)
        bad += not ok
        print(f"live (opened read-only): journal {mode}; words {w:,}; verses {v:,}; abp_surface {s:,}; active corrections "
              f"{a:,} - {'as last read' if ok else 'NOT as last read (626,309 / 31,237 / 394,382 / 1,826)'}")
        vid = {(b, c, vs): i for i, b, c, vs in conn.execute("SELECT id, book, chapter, verse FROM verses")}
        ids = {vid[k] for k in want.values() if k in vid}
        q = ",".join("?" * len(ids))
        live = defaultdict(dict)
        for row in conn.execute(f"SELECT verse_id, position, {', '.join(COLS)}, is_pn FROM words WHERE verse_id IN ({q})",
                                sorted(ids)):
            live[row[0]][row[1]] = dict(zip(COLS + ("is_pn",), row[2:]))
        surf = {(i, p): (f, t) for i, p, f, t in conn.execute(
            f"SELECT verse_id, position, form, translit FROM abp_surface WHERE verse_id IN ({q})", sorted(ids))}
        corr = defaultdict(list)
        for b, c, vs, p, fld, sv, cv, led, st, at in conn.execute(
                "SELECT book, chapter, verse, position, field, source_value, corrected_value, ledger_ref, status, applied_at"
                " FROM abp_corrections"):
            if (b, int(c), int(vs)) in set(want.values()):
                corr[(b, int(c), int(vs), int(p))].append((fld, sv, cv, led, st, at))
        slot = defaultdict(list)
        try:
            for b, c, vs, p, nm, ent in conn.execute(
                    "SELECT book, chapter, verse, position, name, entity_uniq FROM pn_slot_binding"):
                slot[(int(c), int(vs), int(p))].append((b, nm, ent))
        except sqlite3.OperationalError as e:
            print(f"pn_slot_binding: not read ({e})")
        lex = BW.load_lexicon(conn)
    finally:
        conn.close()
    from lane3_spent import Lane3Ops
    with contextlib.redirect_stdout(io.StringIO()):
        lane3 = set(Lane3Ops().ops)
    os.makedirs(args.out, exist_ok=True)

    rahlfs, tagnt = BW._pronoun_sources()
    ren, names = BW.build_attestation_map(), BW.load_name_roster()
    app = BW.AppTransplant(BW.abp_source_texts())
    keys = set(want.values())
    changed, outside_bad = [], []
    for ab, c, vs, raw in BW.iter_verses(*BW._abp_sources()):
        key = (ab, c, vs)
        if key not in keys:
            continue
        both = build_both(app, key, raw, lex, ren, names, rahlfs, tagnt)
        off, on = {r[0]: r for r in both[False]}, {r[0]: r for r in both[True]}
        lv = live.get(vid.get(key), {})
        for p in sorted(set(off) | set(on)):
            if off.get(p) == on.get(p):
                continue
            changed.append((key, p, off.get(p), on.get(p), lv.get(p)))
    vset = {k for k, *_ in changed}
    print(f"the build re-run on the {len(keys)} verses of the proof's refused moves, refusal OFF and ON; Rahlfs "
          f"{'on' if rahlfs else 'OFF'}, TAGNT {'on' if tagnt else 'OFF'}, attestation map + names, live lexicon, "
          f"app step on, BibleHub off")
    c1 = len(keys) == PROOF_VERSES and len(vset) == PROOF_VERSES and len(changed) == PROOF_ROWS
    print(f"changed rows {len(changed)} in {len(vset)} verses (the proof: {PROOF_ROWS} in {PROOF_VERSES}) - "
          f"{'PASS' if c1 else 'FAILED'}")
    bad += not c1

    # live vs the OFF build, every column of every changed row
    diff, dash = [], 0
    for key, p, ro, rn, lr in changed:
        if lr is None or ro is None:
            diff.append((key, p, "row", lr is None and "no live row" or "no OFF row", ""))
            continue
        for col in COLS:
            o, l = norm_build(col, ro[IDX[col]]), norm_live(lr[col])
            if o == l:
                continue
            if col == "english" and dash_only(o, l):
                dash += 1
                continue
            diff.append((key, p, col, o, l))
    print(f"live vs the OFF build over {len(changed)} rows x {len(COLS)} columns: dash-fold only {dash}; other "
          f"differences {len(diff)} (all listed, live_vs_off.tsv)")
    for key, p, col, o, l in diff:
        print(f"  {key[0]} {key[1]}:{key[2]} @{p} {col}: OFF {o!r} | live {l!r}")
    with open(os.path.join(args.out, "live_vs_off.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("verse\tposition\tcolumn\toff\tlive\n")
        for key, p, col, o, l in diff:
            f.write("\t".join(fmt(x) for x in (f"{key[0]} {key[1]}:{key[2]}", p, col, o, l)) + "\n")

    # what sits on the changed rows
    n_form = n_corr = n_slot = n_lane3 = 0
    corr_lines, slot_lines = [], []
    with open(os.path.join(args.out, "rows.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("verse\tposition\t" + "\t".join(f"off_{c}" for c in COLS) + "\t" + "\t".join(f"on_{c}" for c in COLS)
                + "\t" + "\t".join(f"live_{c}" for c in COLS) + "\tlive_is_pn\tlive_form\tlive_translit\t"
                "corrections\tpn_slot_binding\tlane3\n")
        for key, p, ro, rn, lr in changed:
            fm = surf.get((vid.get(key), p), (None, None))
            cs = corr.get((*key, p), [])
            sl = slot.get((key[1], key[2], p), [])
            l3 = (*key, p) in lane3
            n_form += fm[0] is not None
            n_corr += len(cs)
            n_slot += len(sl)
            n_lane3 += l3
            corr_lines += [f"  {key[0]} {key[1]}:{key[2]} @{p} {c}" for c in cs]
            slot_lines += [f"  {key[0]} {key[1]}:{key[2]} @{p} {x}" for x in sl]
            f.write("\t".join(fmt(x) for x in (
                f"{key[0]} {key[1]}:{key[2]}", p,
                *[norm_build(c, ro[IDX[c]]) if ro else None for c in COLS],
                *[norm_build(c, rn[IDX[c]]) if rn else None for c in COLS],
                *[lr[c] if lr else None for c in COLS], lr and lr["is_pn"], fm[0], fm[1],
                " ; ".join(repr(c) for c in cs), " ; ".join(repr(x) for x in sl), "yes" if l3 else "")) + "\n")
    print(f"on the {len(changed)} changed rows: printed forms {n_form}; corrections (every ledger and status) {n_corr}; "
          f"pn_slot_binding rows (by chapter:verse:position) {n_slot}; lane-3 ops {n_lane3}")
    for x in corr_lines:
        print(f"  correction{x}")
    for x in slot_lines:
        print(f"  pn_slot_binding{x}")
    active_on_changed = sum(1 for key, p, *_ in changed for c in corr.get((*key, p), []) if c[4] == "active")
    print(f"active corrections keyed to a changed row: {active_on_changed} (DESIGN 9.303 (8))")
    allc = sum(len(x) for x in corr.values())
    print(f"all corrections rows in these {len(keys)} verses (any position, any status): {allc}; by ledger: "
          + ", ".join(f"{k} {n}" for k, n in Counter(c[3] for x in corr.values() for c in x).most_common()))

    # 9.303 (9): verses with more than two changed rows
    per = Counter(k for k, *_ in changed)
    print("verses with other than 2 changed rows: " + ", ".join(f"{k[0]} {k[1]}:{k[2]} {n}" for k, n in sorted(per.items())
                                                              if n != 2))
    with open(os.path.join(args.out, "verses.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("verse\tchanged_rows\n")
        for k, n in sorted(per.items()):
            f.write(f"{k[0]} {k[1]}:{k[2]}\t{n}\n")

    # saved notes anchored in these verses (counts only)
    try:
        nc = sqlite3.connect(f"file:{args.notes}?mode=ro", uri=True)
        try:
            notes = nc.execute("SELECT json FROM notes WHERE deleted=0").fetchall()
        finally:
            nc.close()
        hit_word = hit_verse = shapes = 0
        for (js,) in notes:
            try:
                n = json.loads(js)
            except ValueError:
                continue
            st = n.get("start") or {}
            if not st:
                continue
            bk, ch = n.get("book"), n.get("chapter")
            v0 = st.get("verse")
            v1 = (n.get("end") or {}).get("verse", v0)
            for (b, c, vs) in keys:
                if str(bk) not in (b,) and str(bk).lower()[:3] != b.lower()[:3]:
                    continue
                if ch != c or v0 is None or not (v0 <= vs <= (v1 or v0)):
                    continue
                if st.get("pos") is not None:
                    hit_word += 1
                else:
                    hit_verse += 1
                break
            shapes += 1
        print(f"notes.db: {len(notes)} live notes, {shapes} with a verse anchor; anchored in these verses: word-spot "
              f"{hit_word}, whole-verse {hit_verse} (book matched on its stored name or first three letters)")
    except sqlite3.Error as e:
        print(f"notes.db: not read ({e})")

    for nm in ("rows.tsv", "live_vs_off.tsv", "verses.tsv"):
        p = os.path.join(args.out, nm)
        with open(p, encoding="utf-8") as fh:
            n = sum(1 for _ in fh) - 1
        print(f"file: {p} ({n} lines + header) sha256 {sha(p)}")
    print(f"SPLIT REFUSAL INPUTS CHECKS: {'PASS' if not bad else 'FAILED - do not trust the read'}")
    return 2 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
