#!/usr/bin/env python3
"""Read-only: lane B redrawn from the WHOLE rebuild chain (DESIGN 9.305 (4)-(8)).

Inputs: the untouched whole-file copy of live (--src) and the same copy after scripts/chain_on_copy.py ran the
build + finish_rebuild.sh's steps + 8b + step 11 on it (--built), with that run's trail.db (which step changed
which row). Live itself is never opened; both copies are opened read-only.

It reports (9.305 (6)):
  - every difference, words (every column) and verses (every column), by verse and by the step that made it;
  - every difference OUTSIDE the 177 verses, in full (outside.tsv) - not folded into B, its own item;
  - inside the 177: the cells where a finish step, 8b or step 11 changed what the build function gave, each with
    its step (chain_changed.tsv) - the ἴδιος moves among them;
  - the proof's 360 changed rows (changed_rows.tsv of the 12/2 re-proof) against the redraw's rows;
  - the active corrections on the redrawn rows and every correction the chain's step 7 / 4b skipped (condition 8);
  - the word-spot notes in these verses, each with whether its span touches a redrawn row (condition 14; no note
    content is read out).
And B's redrawn rows file, rows_split_refusal_redraw.tsv (table, verse, position, column, before, after, type, how):
  words - every differing cell in the 177 verses, after = the chain's value on the copy ("chain-equal"); the
    Greek-word columns are followed one to one to their new position (D3);
  abp_surface - each printed form (+ translit) follows its Greek word, from the copy of live;
  abp_corrections - EU-Job22:8 re-keyed as 9.303 (7) / 9.304 (2): its rows the chain skips go to superseded, two
    new rows carry the same cure on the cells the chain now writes; drafted only when the chain's skips inside the
    177 are exactly those two rows - any other skip there is a CHECK.

  python3 -u scripts/read_split_refusal_redraw_20261203.py --src COPY --built BUILT --trail TRAIL --out DIR \
      --refused REFUSED_TSV --proof-rows CHANGED_ROWS_TSV [--notes ~/bible-db/notes.db]

Exit 0 = every check passed (outside differences are reported, not a failure); 2 = a check failed; 1 = stopped.
"""
import argparse
import csv
import hashlib
import json
import os
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import chain_on_copy as CC                     # noqa: E402  (digests, fetch, columns)

NOTES = ROOT / "notes.db"
REFUSED_SHA = "8723e78de7bb68a1a9f21d74d735e707ccc43ae75d644fca154d91d907570d58"   # the 12/2 re-proof (9.304 (1))
PROOF_ROWS_SHA = "fb6836fe4c2b1e535f34776fa1628c1ddec527d5434fe7989a08a09a5b6ca359"
VERSES_N = 177
GREEK = ("strongs", "strongs_base", "morph", "lemma")
REKEY = {"verse": ("Job", 22, 8), "ledger": "EU-Job22:8", "old_pos": 3, "fields": ("english", "english_head")}
SKIP_RE = re.compile(r"!! SKIP (\S+) (\d+):(\d+) (?:pos (\d+) (\S+?)|\[verses\.text\]):")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def fmt(x):
    return "\\N" if x is None else str(x).replace("\t", " ").replace("\n", " ")


def typeof(x):
    return "null" if x is None else "integer" if isinstance(x, int) else "real" if isinstance(x, float) else \
        "blob" if isinstance(x, bytes) else "text"


_OPEN = []


def ro(path):
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    _OPEN.append(c)
    return c


def load_refused(path):
    keys = set()
    with open(path, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            if r["kind"] == "refused":
                b, cv = r["verse"].split(" ")
                c, v = cv.split(":")
                keys.add((b, int(c), int(v)))
    return keys


def load_proof_rows(path):
    out = set()
    with open(path, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            b, cv = r["verse"].split(" ")
            c, v = cv.split(":")
            out.add(((b, int(c), int(v)), int(r["position"])))
    return out


def timeline(trail, kind, key, steps):
    """[(step n, label, rows)] for the steps that changed this key, in order (rows None = gone)."""
    q = "SELECT n, rows FROM trail WHERE kind=? AND vid=? AND pos IS ? ORDER BY n"
    return [(n, steps[n], CC.unpack(r)) for n, r in trail.execute(q, (kind, key[0], key[1]))]


def cell_story(src_rows, tl, ci, build_n):
    """For one column: (made_by label, build_gave value, labels of later steps that changed it)."""
    cur = src_rows[0][ci] if src_rows and len(src_rows) == 1 else None
    made, after_build, later = None, cur, []
    for n, label, rows in tl:
        v = rows[0][ci] if rows and len(rows) == 1 else None
        if v != cur:
            made = label
            if n > build_n:
                later.append(label)
        cur = v
        if n == build_n:
            after_build = cur
    return made, after_build, later


def main(argv=None):
    try:
        return _main(argv)
    finally:
        while _OPEN:
            _OPEN.pop().close()


def _main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--built", required=True)
    ap.add_argument("--trail", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--refused", required=True)
    ap.add_argument("--proof-rows", required=True)
    ap.add_argument("--notes", default=str(NOTES))
    ap.add_argument("--live", default=str(CC.LIVE))
    a = ap.parse_args(argv)
    from dryrun_rekey_fill import is_live
    for p in (a.src, a.built):
        if not Path(p).is_file() or is_live(p, live=a.live):
            print(f"REDRAW READ: STOP - {p} is missing or is the live database")
            return 1
    for p, want in ((a.refused, REFUSED_SHA), (a.proof_rows, PROOF_ROWS_SHA)):
        if sha(p) != want:
            print(f"REDRAW READ: STOP - {p} is not the pinned file ({sha(p)})")
            return 1
    want_keys = load_refused(a.refused)
    proof_rows = load_proof_rows(a.proof_rows)
    os.makedirs(a.out, exist_ok=True)
    bad = []

    trail = ro(a.trail)
    steps = dict(trail.execute("SELECT n, label FROM steps"))
    outs = dict(trail.execute("SELECT n, out FROM steps"))
    build_n = next(n for n, lb in steps.items() if lb == "2 build")
    cols_w = json.loads(trail.execute("SELECT v FROM meta WHERE k='cols_words'").fetchone()[0])
    cols_v = json.loads(trail.execute("SELECT v FROM meta WHERE k='cols_verses'").fetchone()[0])
    cv_nokey = [c for c in cols_v if c != "id"]
    S, B = ro(a.src), ro(a.built)
    vref = {i: (b, c, v) for i, b, c, v in S.execute("SELECT id, book, chapter, verse FROM verses")}
    vid_of = {k: i for i, k in vref.items()}
    inside_ids = {vid_of[k] for k in want_keys if k in vid_of}
    ok = len(want_keys) == VERSES_N and len(inside_ids) == VERSES_N
    print(f"the 177 verses (the re-proof's refused moves): {len(want_keys)} keys, {len(inside_ids)} found in the copy "
          f"- {'PASS' if ok else 'FAILED'}")
    bad += [] if ok else ["the 177 verses"]
    print(f"trail: {len(steps)} steps recorded: " + " | ".join(steps[n] for n in sorted(steps)))

    def name(vid):
        b, c, v = vref.get(vid, ("?", 0, 0))
        return f"{b} {c}:{v}"

    # ── every difference, words + verses ─────────────────────────────────────────
    out_rows, by_verse, by_step = [], defaultdict(Counter), Counter()
    chain_changed, key_trouble = [], []
    built_rows, src_rows_all = {}, {}
    for kind, cols in (("words", cols_w), ("verses", cols_v)):
        ccols = cols if kind == "words" else cv_nokey
        _c1, ds = CC.digests(S, kind)
        _c2, db = CC.digests(B, kind)
        if _c1 != cols or _c2 != cols:
            print(f"REDRAW READ: STOP - {kind} columns differ from the trail's")
            return 1
        diff = sorted([k for k in set(ds) | set(db) if ds.get(k) != db.get(k)], key=lambda k: (k[0], k[1] or 0))
        sr, br = CC.fetch(S, kind, cols, diff), CC.fetch(B, kind, cols, diff)
        print(f"{kind}: keys in the copy {len(ds):,}, after the chain {len(db):,}; keys that differ {len(diff):,}")
        for k in diff:
            s_, b_ = sr.get(k, []), br.get(k, [])
            vid = k[0]
            inside = vid in inside_ids
            tl = timeline(trail, kind, k, steps)
            if len(s_) != 1 or len(b_) != 1:
                key_trouble.append((kind, vid, k[1], len(s_), len(b_), inside))
                out_rows.append((kind, name(vid), k[1], "(row count)", len(s_), len(b_), "", "",
                                 ",".join(lb for _n, lb, _r in tl), inside))
                by_verse[(name(vid), inside)]["(row count)"] += 1
                continue
            for ci, col in enumerate(ccols):
                sv, bv = s_[0][ci], b_[0][ci]
                if sv == bv and type(sv) is type(bv):
                    continue
                made, gave, later = cell_story(s_, tl, ci, build_n)
                out_rows.append((kind, name(vid), k[1], col, sv, bv, made or "?", gave,
                                 ",".join(lb for _n, lb, _r in tl), inside))
                by_verse[(name(vid), inside)][made or "?"] += 1
                by_step[(made or "?", inside)] += 1
            if kind == "words":
                built_rows[k], src_rows_all[k] = b_[0], s_[0]

    hdr = "table\tverse\tposition\tcolumn\tcopy_of_live\tafter_chain\tmade_by\tbuild_gave\tsteps_touched\tinside\n"
    for fn, sel in (("differences.tsv", lambda r: True), ("outside.tsv", lambda r: not r[9])):
        with open(os.path.join(a.out, fn), "w", encoding="utf-8", newline="\n") as f:
            f.write(hdr)
            for r in out_rows:
                if sel(r):
                    f.write("\t".join(fmt(x) for x in r[:9]) + f"\t{'yes' if r[9] else 'no'}\n")
    outside = [r for r in out_rows if not r[9]]
    inside_cells = [r for r in out_rows if r[9]]
    ov = {r[1] for r in outside}
    print(f"\nINSIDE the 177: {len(inside_cells):,} cells in {len({r[1] for r in inside_cells})} verses; "
          f"by step: " + ", ".join(f"{s} {n}" for (s, i), n in by_step.most_common() if i))
    print(f"OUTSIDE the 177: {len(outside):,} cells in {len(ov)} verses (every one in outside.tsv; not folded into B, "
          f"its own item); by step: " + (", ".join(f"{s} {n}" for (s, i), n in by_step.most_common() if not i) or "none"))
    for r in outside[:400]:
        print(f"  {r[0]} {r[1]} @{r[2]} {r[3]}: copy {r[4]!r} | chain {r[5]!r} | made by {r[6]}")
    if len(outside) > 400:
        print(f"  ... {len(outside) - 400} more in outside.tsv")
    with open(os.path.join(a.out, "by_verse.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("verse\tinside\tmade_by\tcells\n")
        for (v, i), cnt in sorted(by_verse.items()):
            for s, n in cnt.most_common():
                f.write(f"{v}\t{'yes' if i else 'no'}\t{s}\t{n}\n")

    # ── inside: every cell a step AFTER the build function changed (whether or not it ends equal to live) ──
    later_keys = sorted({(vid, pos) for vid, pos in trail.execute(
        "SELECT DISTINCT vid, pos FROM trail WHERE kind='words' AND n > ?", (build_n,)) if vid in inside_ids})
    sr2, br2 = CC.fetch(S, "words", cols_w, later_keys), CC.fetch(B, "words", cols_w, later_keys)
    for k in later_keys:
        s_, b_ = sr2.get(k, []), br2.get(k, [])
        tl = timeline(trail, "words", k, steps)
        for ci, col in enumerate(cols_w):
            _m, gave, later = cell_story(s_, tl, ci, build_n)
            fin = b_[0][ci] if len(b_) == 1 else None
            if later and gave != fin:
                live_v = s_[0][ci] if len(s_) == 1 else None
                chain_changed.append((name(k[0]), k[1], col, gave, fin, ",".join(later),
                                      "yes" if fin == live_v and len(s_) == 1 else "no"))
    with open(os.path.join(a.out, "chain_changed.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("verse\tposition\tcolumn\tbuild_gave\tafter_chain\tsteps_after_the_build\tafter_chain_equals_live\n")
        for r in chain_changed:
            f.write("\t".join(fmt(x) for x in r) + "\n")
    cc_steps = Counter(s for r in chain_changed for s in r[5].split(","))
    idios = {r[0] for r in chain_changed if "fix_idios_own" in r[5]}
    print(f"\ninside, cells a step AFTER the build function changed: {len(chain_changed)} in "
          f"{len({r[0] for r in chain_changed})} verses; by step: " + ", ".join(f"{s} {n}" for s, n in cc_steps.most_common()))
    print(f"  fix_idios_own among them: {len(idios)} verses: {', '.join(sorted(idios))}")
    for r in chain_changed:
        print(f"  {r[0]} @{r[1]} {r[2]}: build {r[3]!r} -> chain {r[4]!r} [{r[5]}]; ends equal to live: {r[6]}")
    inside_verses_hit = {r[1] for r in inside_cells}
    miss_v = sorted(name(i) for i in inside_ids if name(i) not in inside_verses_hit)
    print(f"inside verses with no difference at all (the chain gave back live's rows): {len(miss_v)} {miss_v}")
    vin = [r for r in inside_cells if r[0] == "verses"]
    print(f"verses rows inside the 177 that differ (B writes words rows and forms only, never verses.text): "
          f"{len(vin)}" + (" - CHECK" if vin else ""))
    for r in vin:
        print(f"  {r[1]} {r[3]}: copy {r[4]!r} | chain {r[5]!r} | made by {r[6]}")
    if vin:
        bad.append("verses.text differs inside")
    kt_in = [t for t in key_trouble if t[5]]
    print(f"keys added, removed or doubled: inside {len(kt_in)}, outside {len(key_trouble) - len(kt_in)}"
          + (f" - inside: {kt_in[:10]}" if kt_in else ""))
    if kt_in:
        bad.append("inside keys added/removed/doubled")

    # ── the re-proof's 360 rows against the redraw ─────────────────────────────
    redraw_keys ={((r[1].split(" ")[0], int(r[1].split(" ")[1].split(":")[0]), int(r[1].split(":")[1])), r[2])
                   for r in inside_cells if r[0] == "words"}
    both, ponly, ronly = proof_rows & redraw_keys, proof_rows - redraw_keys, redraw_keys - proof_rows
    print(f"\nthe re-proof's {len(proof_rows)} changed rows vs the redraw's {len(redraw_keys)} rows inside: both "
          f"{len(both)}; the re-proof's only {len(ponly)} {sorted(ponly)[:20]}; the redraw's only {len(ronly)} "
          f"{sorted(ronly)[:20]}")

    # ── D3: each Greek word on a redrawn row followed to its new position ────────
    gi = [cols_w.index(c) for c in GREEK]
    pi = cols_w.index("position")

    def ident(row):
        return tuple(row[i] for i in gi)
    move, d3 = {}, []
    per_v = defaultdict(list)
    for k in built_rows:
        if k[0] in inside_ids:
            per_v[k[0]].append(k)
    for vid, ks in per_v.items():
        olds = [(k[1], ident(src_rows_all[k])) for k in ks]
        used = set()
        for k in sorted(ks):
            cands = [q for q, i in olds if i == ident(built_rows[k]) and q not in used]
            if not cands:
                d3.append(f"{name(vid)} @{k[1]}: no row of the copy carries Greek word {ident(built_rows[k])}")
                continue
            q = min(cands, key=lambda x: abs(x - k[1]))
            used.add(q)
            move[k] = q
    n_in = sum(len(ks) for ks in per_v.values())
    print(f"D3 every Greek word on a redrawn row followed to its new position: {len(move)} of {n_in} - "
          f"{'PASS' if not d3 and len(move) == n_in else 'FAILED'}")
    for x in d3:
        print(f"  {x}")
    if d3 or len(move) != n_in:
        bad.append("D3")

    # ── corrections: active ones on the redrawn rows; what the chain skipped ───
    act = defaultdict(list)
    for cid, b, c, v, p, fld, sv, cv, led in S.execute(
            "SELECT id, book, chapter, verse, position, field, source_value, corrected_value, ledger_ref "
            "FROM abp_corrections WHERE status='active' AND applied_at='ingest'"):
        act[(b, int(c), int(v), int(p))].append((cid, fld, sv, cv, led))
    on_rows = [(k, x) for k in sorted(built_rows) if k[0] in inside_ids
               for x in act.get((*vref[k[0]], k[1]), [])]
    print(f"\nactive corrections keyed to a redrawn row (condition 8): {len(on_rows)}")
    for k, (cid, fld, sv, cv, led) in on_rows:
        print(f"  id {cid} {name(k[0])} @{k[1]} {fld} [{led}]: {sv!r} -> {cv!r}")
    skips = []
    for n, out in outs.items():
        if "apply_abp_corrections" not in steps[n]:
            continue
        for ln in Path(out).read_text(encoding="utf-8", errors="replace").splitlines():
            m = SKIP_RE.search(ln)
            if m:
                k = (m.group(1), int(m.group(2)), int(m.group(3)))
                skips.append((steps[n], k, None if m.group(4) is None else int(m.group(4)), m.group(5) or "verses.text",
                              k in want_keys, ln.strip()))
    print(f"corrections the chain's step 7 / 4b skipped: {len(skips)} (inside {sum(1 for s in skips if s[4])})")
    for s in skips:
        print(f"  [{'inside' if s[4] else 'OUTSIDE'}] {s[5]}")
    rk = REKEY["verse"]
    in_skips = sorted((s[1], s[2], s[3]) for s in skips if s[4])
    expect = sorted((rk, REKEY["old_pos"], f) for f in REKEY["fields"])
    lines, how = [], Counter()
    rekey_new = []
    if in_skips != expect:
        print(f"  the skips inside are not exactly EU-Job22:8's two rows at @{REKEY['old_pos']} - nothing re-keyed; CHECK")
        bad.append("corrections skipped inside")
    else:
        vid = vid_of[rk]
        ei, hi, ii = cols_w.index("english"), cols_w.index("english_head"), cols_w.index("italic_words")
        hits = [k for k in built_rows if k[0] == vid and "discriminated" in (built_rows[k][ei] or "")]
        olds = [x for x in act.get((*rk, REKEY["old_pos"]), []) if x[4] == REKEY["ledger"] and x[1] in REKEY["fields"]]
        if len(hits) != 1 or len(olds) != 2:
            print(f"  Job 22:8: the phrase found at {len(hits)} row(s), EU rows at @{REKEY['old_pos']} {len(olds)} - CHECK")
            bad.append("Job 22:8 re-key")
        else:
            import build_words_from_abp as BW
            from build_rendering_norm import _norm_or_none
            k = hits[0]
            row = built_rows[k]
            cured = row[ei].replace(" discriminated.;", ";")
            iw = row[ii].split(",") if row[ii] else None
            head = BW._head_word(cured, iw)
            rekey_new = [(k[1], "english", row[ei], cured), (k[1], "english_head", row[hi], head)]
            for cid, fld, sv, cv, led in sorted(olds):
                lines.append(("abp_corrections", f"{rk[0]} {rk[1]}:{rk[2]}", REKEY["old_pos"], f"id {cid} {fld}",
                              "active", "superseded", "text", "correction re-keyed"))
            for p, fld, s_, c_ in rekey_new:
                lines.append(("abp_corrections", f"{rk[0]} {rk[1]}:{rk[2]}", p, f"new {fld}", s_, c_, "text",
                              "correction re-keyed"))
            built_rows[k] = list(row)
            built_rows[k][ei], built_rows[k][hi] = cured, head
            if "english_head_norm" in cols_w:
                built_rows[k][cols_w.index("english_head_norm")] = _norm_or_none(head)
            print(f"  Job 22:8 re-key: ids {', '.join(str(x[0]) for x in sorted(olds))} at @{REKEY['old_pos']} -> "
                  f"superseded; new at @{k[1]}: english {row[ei]!r} -> {cured!r}; english_head {row[hi]!r} -> {head!r}"
                  + (f"; english_head_norm written {_norm_or_none(head)!r} (step 11's rule on the cured head)"
                     if "english_head_norm" in cols_w else ""))

    # ── B's redrawn rows file ────────────────────────────────────────────────────
    surf = {(i, p): (f, t) for i, p, f, t in S.execute(
        f"SELECT verse_id, position, form, translit FROM abp_surface WHERE verse_id IN "
        f"({','.join(str(i) for i in sorted(inside_ids))})")}
    rk_vid = vid_of.get(rk)
    for k in sorted(built_rows, key=lambda x: (name(x[0]), x[1])):
        if k[0] not in inside_ids:
            continue
        s_, b_ = src_rows_all[k], built_rows[k]
        for ci, col in enumerate(cols_w):
            if col in ("verse_id", "position") or (s_[ci] == b_[ci] and type(s_[ci]) is type(b_[ci])):
                continue
            kind = "chain-equal (moves with its Greek word)" if col in GREEK + ("is_pn",) else "chain-equal"
            if rekey_new and k[0] == rk_vid and k[1] == rekey_new[0][0] and col in ("english", "english_head",
                                                                                     "english_head_norm"):
                kind = "chain-equal + the re-keyed correction"
            lines.append(("words", name(k[0]), k[1], col, s_[ci], b_[ci], typeof(b_[ci]), kind))
        q = move.get(k, k[1])
        fb, fa = surf.get((k[0], k[1]), (None, None)), surf.get((k[0], q), (None, None))
        if fb != fa:
            lines.append(("abp_surface", name(k[0]), k[1], "form+translit",
                          "|".join(map(fmt, fb)) if fb[0] else None, "|".join(map(fmt, fa)) if fa[0] else None,
                          "text" if fa[0] else "null", "form moves with its word"))
    for ln in lines:
        how[ln[7]] += 1
    path = os.path.join(a.out, "rows_split_refusal_redraw.tsv")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("table\tverse\tposition\tcolumn\tbefore\tafter\ttype\thow\n")
        for ln in lines:
            f.write("\t".join(fmt(x) for x in ln) + "\n")
    forms = [ln for ln in lines if ln[0] == "abp_surface"]
    kinds = Counter("moves" if ln[4] != "\\N" and ln[4] and ln[5] else "leaves" if ln[4] else "lands" for ln in forms)
    print(f"\nthe redrawn rows file: " + ", ".join(f"{k} {n}" for k, n in how.most_common()) + f"; {len(lines)} lines; "
          f"words rows {len({(ln[1], ln[2]) for ln in lines if ln[0] == 'words'})} in "
          f"{len({ln[1] for ln in lines if ln[0] == 'words'})} verses; form lines: a form replaced by another "
          f"{kinds['moves']}, a form leaves (none lands) {kinds['leaves']}, a form lands (none was there) {kinds['lands']}")

    # ── notes (condition 14): spans only, never content ─────────────────────────
    changed_pos = defaultdict(set)
    for ln in lines:
        if ln[0] == "words":
            changed_pos[ln[1]].add(int(ln[2]))
    try:
        notes = ro(a.notes).execute("SELECT id, json FROM notes WHERE deleted=0").fetchall()
        hits = []
        for nid, js in notes:
            try:
                n = json.loads(js)
            except ValueError:
                continue
            st, en = n.get("start") or {}, n.get("end") or {}
            if not st or st.get("pos") is None:
                continue
            bk, ch = str(n.get("book")), n.get("chapter")
            v0, v1 = st.get("verse"), en.get("verse", st.get("verse"))
            p0, p1 = st.get("pos"), en.get("pos", st.get("pos"))
            for (b, c, vs) in sorted(want_keys):
                if (bk != b and bk.lower()[:3] != b.lower()[:3]) or ch != c or v0 is None or not (v0 <= vs <= (v1 or v0)):
                    continue
                lo = p0 if vs == v0 else 0
                hi = p1 if vs == (v1 or v0) else 10 ** 6
                touched = sorted(p for p in changed_pos.get(f"{b} {c}:{vs}", ()) if lo <= p <= hi)
                hits.append((nid, f"{b} {c}:{vs}", f"{v0}@{p0}", f"{v1}@{p1}", touched))
        print(f"\nnotes (condition 14): {len(notes)} live notes; word-spot notes in these verses {len(hits)}; on a "
              f"redrawn row {sum(1 for h in hits if h[4])}")
        for nid, v, s0, s1, t in hits:
            print(f"  note {nid}: {v} from {s0} to {s1}; redrawn rows in its span: {t if t else 'none'}")
    except sqlite3.Error as e:
        print(f"notes: not read ({e}) - CHECK")
        bad.append("notes")

    for nm in ("rows_split_refusal_redraw.tsv", "differences.tsv", "outside.tsv", "chain_changed.tsv", "by_verse.tsv"):
        p = os.path.join(a.out, nm)
        with open(p, encoding="utf-8") as fh:
            cnt = sum(1 for _ in fh) - 1
        print(f"file: {p} ({cnt} lines + header) sha256 {sha(p)}")
    print(f"REDRAW READ CHECKS: {'PASS' if not bad else 'FAILED: ' + ', '.join(bad)}; outside the 177: "
          f"{len(outside)} cell(s) in {len(ov)} verse(s) - their own item")
    return 2 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
