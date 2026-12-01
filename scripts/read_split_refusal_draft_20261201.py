#!/usr/bin/env python3
"""Read-only: lane B's rows file, drawn from live and from the build exactly as a words rebuild runs it (DESIGN
9.302 (4)-(6), 9.303 (7)-(9)).

For each verse with a refused move in the lane-A proof (its refused.tsv, sha-pinned), the build is re-run with the
split refusal OFF (as it wrote live) and ON (lane A) - app step on AND BibleHub on (bh_scrape.db, read-only; it
sets italic_words / smcap_words / greek_pos, and through them english_head and italic). Every position whose
final row differs OFF vs ON is a CHANGED ROW.

Checks (CHECK, exit 2):
  D1 live figures as last read; the changed rows = the proof's 360 in 177 verses
  D2 live = the OFF build on every changed row and all 11 build columns, except (a) the finish step's dash fold
     ('--' written '—', finish_rebuild step 5) and (b) a cell an active correction sets (its corrected_value)
  D3 every Greek word on a changed row is followed to its new position: within each verse's changed rows the ON
     rows are the OFF rows' Greek words (strongs, strongs_base, morph, lemma) moved, one to one
Then the rows file, one line per cell that changes:
  words cells - after = the ON build (dash-folded); strongs / strongs_base / morph / lemma / is_pn and the
    printed form go with their Greek word (is_pn and the form read from live at the word's old position);
    how = 'build-equal': a words rebuild with lane A writes the same, no correction row
  Job 22:8 - its active correction EU-Job22:8 (english / english_head at @3) moves with the phrase: the two rows
    at @3 go to 'superseded', two new rows at the phrase's new position carry the same cure ('discriminated'
    dropped) on the cells the build now writes there; how = 'correction re-keyed'
  abp_surface - each form (+ translit) moves with its Greek word; how = 'form moves with its word'

  python3 -u scripts/read_split_refusal_draft_20261201.py --out DIR --refused FILE --bh FILE [--db PATH]

Opens bible.db and bh_scrape.db read-only. Writes only rows_split_refusal.tsv and summary.tsv in --out.
Exit 0 = every check passed; 2 = a check failed; 1 = stopped.
"""
import argparse
import csv
import hashlib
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
WORDS_N, VERSES_N, SURFACE_N, ACTIVE_N = 626309, 31237, 394382, 1826          # DESIGN 9.297-9.303
REFUSED_SHA = "5b9d8d9d213fc9e831eb9d06bb18690c19895a2b4bc79e6b9ecbc1a128126fe2"  # the lane-A proof (9.303)
PROOF_VERSES, PROOF_ROWS = 177, 360
COLS = ("english", "english_head", "strongs", "strongs_base", "greek_pos", "bracket_id", "italic", "italic_words",
        "smcap_words", "morph", "lemma")
IDX = {"english": 1, "english_head": 2, "strongs": 3, "strongs_base": 4, "greek_pos": 5, "bracket_id": 6,
       "italic": 7, "italic_words": 8, "smcap_words": 9, "morph": 10, "lemma": 11}
GREEK = ("strongs", "strongs_base", "morph", "lemma")
REKEY = {"verse": ("Job", 22, 8), "ledger": "EU-Job22:8"}                       # DESIGN 9.303 (7)
REKEY_REASON = ("re-keyed with the phrase, DESIGN 9.303 (7): lane A keeps 'the faces of some ...' whole on τις; "
                "the app-edition slip 'discriminated' dropped as EU-Job22:8 did at @3")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def fold(v):
    """finish_rebuild step 5 (fix_emdash): '--' -> '—' in words.english."""
    return v.replace("--", "—") if isinstance(v, str) else v


def cell(col, v):
    if col == "strongs_base" and v and v != "*" and not str(v).startswith(("G", "H")):
        v = "G" + str(v)
    return None if v == "" else v


def norm(v):
    return None if v == "" else v


def fmt(x):
    return "\\N" if x is None else str(x).replace("\t", " ").replace("\n", " ")


def build_both(app, key, raw, bh_rows, lex, ren, names, rahlfs, tagnt):
    real = BW._split_compounds
    out = {}
    for refuse in (False, True):
        def wrapped(rows, lx, carry=False, ren=None, refuse_helpers=True, refusals=None, _r=refuse):
            return real(rows, lx, carry, ren=ren, refuse_helpers=_r and refuse_helpers, refusals=refusals)
        BW._split_compounds = wrapped
        try:
            wds, corrs = BW._pronoun_corrections(key[0], key[1], key[2], raw, rahlfs, tagnt, [])
            old_refused = []
            old = BW.build_verse_words(wds, bh_rows, lex, ren=ren, article_refusals=[], names=names,
                                       pn_star_refusals=[], split_refusals=old_refused)
            out[refuse] = app.apply(key, raw, corrs, old, bh_rows, lex, ren=ren, names=names, old_refused=old_refused)
        finally:
            BW._split_compounds = real
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(DB))
    ap.add_argument("--out", required=True)
    ap.add_argument("--refused", required=True)
    ap.add_argument("--bh", required=True)
    args = ap.parse_args(argv)
    bad = 0
    if sha(args.refused) != REFUSED_SHA:
        print(f"SPLIT REFUSAL DRAFT: STOP - {args.refused} is not the lane-A proof's refused.tsv")
        return 1
    with open(args.refused, encoding="utf-8", newline="") as f:
        want = set()
        for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            if r["kind"] == "refused":
                b, cv = r["verse"].split(" ")
                c, v = cv.split(":")
                want.add((b, int(c), int(v)))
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
        ids = sorted(vid[k] for k in want if k in vid)
        q = ",".join("?" * len(ids))
        live = defaultdict(dict)
        for row in conn.execute(f"SELECT verse_id, position, {', '.join(COLS)}, is_pn FROM words WHERE verse_id IN ({q})", ids):
            live[row[0]][row[1]] = dict(zip(COLS + ("is_pn",), row[2:]))
        surf = {(i, p): (f, t) for i, p, f, t in conn.execute(
            f"SELECT verse_id, position, form, translit FROM abp_surface WHERE verse_id IN ({q})", ids)}
        corr = defaultdict(list)
        for cid, b, c, vs, p, fld, sv, cv, led in conn.execute(
                "SELECT id, book, chapter, verse, position, field, source_value, corrected_value, ledger_ref "
                "FROM abp_corrections WHERE status='active'"):
            if (b, int(c), int(vs)) in want:
                corr[(b, int(c), int(vs), int(p), fld)].append((cid, sv, cv, led))
        lex = BW.load_lexicon(conn)
    finally:
        conn.close()
    sc = sqlite3.connect(f"file:{args.bh}?mode=ro", uri=True)
    try:
        bh_index = BW.load_bh_verse_index(sc)
    finally:
        sc.close()
    os.makedirs(args.out, exist_ok=True)
    rahlfs, tagnt = BW._pronoun_sources()
    ren, names = BW.build_attestation_map(), BW.load_name_roster()
    app = BW.AppTransplant(BW.abp_source_texts())

    changed = defaultdict(list)            # key -> [(p, off_row, on_row)]
    for ab, c, vs, raw in BW.iter_verses(*BW._abp_sources()):
        key = (ab, c, vs)
        if key not in want:
            continue
        slug = BW.ABBREV_TO_SLUG.get(ab)
        bh_rows = bh_index.get((slug, c, vs), []) if slug else []
        both = build_both(app, key, raw, bh_rows, lex, ren, names, rahlfs, tagnt)
        off, on = {r[0]: r for r in both[False]}, {r[0]: r for r in both[True]}
        for p in sorted(set(off) | set(on)):
            if off.get(p) != on.get(p):
                changed[key].append((p, off.get(p), on.get(p)))
    n_rows = sum(len(x) for x in changed.values())
    d1 = len(want) == PROOF_VERSES and len(changed) == PROOF_VERSES and n_rows == PROOF_ROWS
    print(f"the build re-run on the {len(want)} verses, refusal OFF and ON; Rahlfs {'on' if rahlfs else 'OFF'}, TAGNT "
          f"{'on' if tagnt else 'OFF'}, attestation map + names, live lexicon, app step on, BibleHub ON "
          f"({len(bh_index):,} BibleHub verses)")
    print(f"D1 changed rows {n_rows} in {len(changed)} verses (the proof: {PROOF_ROWS} in {PROOF_VERSES}) - "
          f"{'PASS' if d1 else 'FAILED'}")
    bad += not d1

    # D2: live = the OFF build (+ dash fold, + active corrections) on every changed row
    d2, folded, by_corr = [], 0, 0
    for key, rows in changed.items():
        lv = live.get(vid.get(key), {})
        for p, ro, rn in rows:
            lr = lv.get(p)
            if lr is None or ro is None:
                d2.append(f"{key} @{p}: no {'live' if lr is None else 'OFF'} row")
                continue
            for col in COLS:
                o, l = cell(col, ro[IDX[col]]), norm(lr[col])
                if o == l:
                    continue
                if col == "english" and fold(o) == l:
                    folded += 1
                    continue
                cs = corr.get((*key, p, col), [])
                if any(sv == (fold(o) if col == "english" else o) and cv == l for _cid, sv, cv, _led in cs):
                    by_corr += 1
                    continue
                d2.append(f"{key[0]} {key[1]}:{key[2]} @{p} {col}: OFF {o!r} | live {l!r}")
    print(f"D2 live = the OFF build (BibleHub on) on {n_rows} rows x {len(COLS)} columns: dash fold {folded}, set by an "
          f"active correction {by_corr}, other {len(d2)} - {'PASS' if not d2 else 'FAILED'}")
    for x in d2:
        print(f"  {x}")
    bad += bool(d2)

    # D3: each verse's ON rows are its OFF rows' Greek words moved, one to one
    def ident(r):
        return tuple(cell(c, r[IDX[c]]) for c in GREEK)
    move = {}                              # (key, new position) -> old position of that Greek word
    d3 = []
    for key, rows in changed.items():
        olds = [(p, ident(ro)) for p, ro, _ in rows if ro]
        used = set()
        for p, _ro, rn in rows:
            cands = [q for q, i in olds if rn and i == ident(rn) and q not in used]
            if not cands:
                d3.append(f"{key} @{p}: no OFF row with Greek word {ident(rn) if rn else None}")
                continue
            q = min(cands, key=lambda x: abs(x - p))      # the nearest when one word repeats (Mat 25:26 οὐ)
            used.add(q)
            move[(key, p)] = q
    print(f"D3 every Greek word on a changed row followed to its new position: {len(move)} of {n_rows} - "
          f"{'PASS' if not d3 and len(move) == n_rows else 'FAILED'}")
    for x in d3:
        print(f"  {x}")
    bad += bool(d3) or len(move) != n_rows

    # the rows file
    lines, how = [], Counter()
    rk = REKEY["verse"]
    rekeyed = []
    for key, rows in sorted(changed.items()):
        lv = live.get(vid.get(key), {})
        name = f"{key[0]} {key[1]}:{key[2]}"
        for p, ro, rn in rows:
            lr = lv.get(p) or {}
            q = move.get((key, p), p)
            src = lv.get(q) or {}
            for col in COLS + ("is_pn",):
                if col == "is_pn":
                    after = src.get("is_pn")
                elif col in GREEK:
                    after = cell(col, rn[IDX[col]])
                else:
                    after = cell(col, rn[IDX[col]])
                    if col == "english":
                        after = fold(after)
                before = norm(lr.get(col))
                kind = "build-equal (moves with its Greek word)" if col in GREEK + ("is_pn",) else "build-equal"
                if key == rk and col in ("english", "english_head") and after is not None:
                    rekeyed.append((p, col, after))
                if before != after:
                    lines.append(("words", name, p, col, before, after, kind))
                    how[kind] += 1
            fb = surf.get((vid.get(key), p), (None, None))
            fa = surf.get((vid.get(key), q), (None, None))
            if fb != fa:
                lines.append(("abp_surface", name, p, "form+translit", "|".join(map(fmt, fb)) if fb[0] else None,
                              "|".join(map(fmt, fa)) if fa[0] else None, "form moves with its word"))
                how["form moves with its word"] += 1
    # Job 22:8: the EU-Job22:8 cure re-keyed to the row that now holds the phrase
    old_rows = [(p, fld, cid, sv, cv, led) for (b, c, vs, p, fld), xs in corr.items() if (b, c, vs) == rk
                for cid, sv, cv, led in xs if led == REKEY["ledger"] and fld in ("english", "english_head")]
    for p, fld, cid, sv, cv, led in sorted(old_rows):
        lines.append(("abp_corrections", f"{rk[0]} {rk[1]}:{rk[2]}", p, f"id {cid} {fld}", "active", "superseded",
                      "correction re-keyed"))
        how["correction re-keyed"] += 1
    new_corr = []
    eng_new = next((a for p, col, a in rekeyed if col == "english" and a and "discriminated" in a), None)
    pos_new = next((p for p, col, a in rekeyed if col == "english" and a and "discriminated" in a), None)
    if eng_new and pos_new is not None:
        cured = eng_new.replace(" discriminated.;", ";")
        on_row = next(rn for p, _ro, rn in changed[rk] if p == pos_new)
        iw = (on_row[IDX["italic_words"]] or "").split(",") if on_row[IDX["italic_words"]] else None
        head_src = on_row[IDX["english_head"]]
        head_cured = BW._head_word(cured, iw)
        new_corr = [(pos_new, "english", eng_new, cured), (pos_new, "english_head", head_src, head_cured)]
        for p, fld, s_, c_ in new_corr:
            lines.append(("abp_corrections", f"{rk[0]} {rk[1]}:{rk[2]}", p, f"new {fld}", s_, c_,
                          "correction re-keyed"))
            how["correction re-keyed"] += 1
            # the words cell itself is written with the cure (as step 7 would leave it)
            for i, ln in enumerate(lines):
                if ln[0] == "words" and ln[1] == f"{rk[0]} {rk[1]}:{rk[2]}" and ln[2] == p and ln[3] == fld:
                    lines[i] = ln[:5] + (c_, "build-equal + the re-keyed correction")
    ok_rekey = len(old_rows) == 2 and len(new_corr) == 2
    print(f"Job 22:8 (9.303 (7)): EU-Job22:8 active rows at the old position {len(old_rows)} -> superseded; new rows "
          f"{len(new_corr)}: " + "; ".join(f"@{p} {f}: {s_!r} -> {c_!r}" for p, f, s_, c_ in new_corr)
          + f" - {'PASS' if ok_rekey else 'FAILED'}")
    bad += not ok_rekey

    path = os.path.join(args.out, "rows_split_refusal.tsv")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("table\tverse\tposition\tcolumn\tbefore\tafter\thow\n")
        for ln in lines:
            f.write("\t".join(fmt(x) for x in ln) + "\n")
    print("the rows file: " + ", ".join(f"{k} {n}" for k, n in how.most_common()) + f"; {len(lines)} lines")
    fb_n = sum(1 for (i, p), x in surf.items() if x[0] and any(i == vid.get(k) and p in {r[0] for r in rs}
                                                              for k, rs in changed.items()))
    print(f"printed forms on changed rows: {fb_n} (they move, none added or dropped)")
    with open(os.path.join(args.out, "summary.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("item\tn\n")
        for k, n in how.items():
            f.write(f"{k}\t{n}\n")
        f.write(f"lines\t{len(lines)}\nrows\t{n_rows}\nverses\t{len(changed)}\n")
    for nm in ("rows_split_refusal.tsv", "summary.tsv"):
        p = os.path.join(args.out, nm)
        with open(p, encoding="utf-8") as fh:
            n = sum(1 for _ in fh) - 1
        print(f"file: {p} ({n} lines + header) sha256 {sha(p)}")
    print(f"SPLIT REFUSAL DRAFT CHECKS: {'PASS' if not bad else 'FAILED - do not trust the draft'}")
    return 2 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
