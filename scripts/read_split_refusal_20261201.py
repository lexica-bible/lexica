#!/usr/bin/env python3
"""Read-only: the proof for lane A (DESIGN 9.302 (1)-(3)) - the build with the split helper-word refusal against
the build without it, every verse, side by side, and both against live.

The build is re-run per verse exactly as read_split_moves_20261130.py does it (iter_verses, Rahlfs/TAGNT pronoun
corrections, attestation map, names, live's lexicon, the app step on the pinned feed, BibleHub off), TWICE: with
_split_compounds(refuse_helpers=False) - the build as it wrote live - and with the default (True) - the build as
changed. _split_compounds is wrapped the same way (an index tag in the morph cell, restored after the call), so
each run's moves are recorded. For every verse the FINAL rows of the two runs (what the build would insert:
the composed rows on a composed verse, else the old rows) are compared cell by cell.

What must hold (else CHECK, exit 2):
  M1  the moves of the changed build = the moves of the old build minus exactly the refused set, where the
      refused set is predicted from the old build's moves by the build's own rule (split_move_refused and not
      _backwards_pair_fires) - every kept move identical (verse, positions, numbers, words)
  M2  the old build's moves reproduce the 12/1 read: 17,462 moves, of them 184 by split_move_refused, the same
      (verse, receiver position, receiver number, received words) as its moves_bad.tsv (sha-pinned)
  M3  the 21 positives are refused; the 8 negatives are not
  R1  every verse whose final rows differ is a verse with a refused move, and every verse with a refused
      move differs (or is listed as not differing, with why)
Printed for the ruling chat: the refused moves; the exempt ones (the later backwards-pairing swap repairs them)
with their rows; the 6 rows the 12/1 read found different on live, end to end (old build, changed build,
live, active corrections at those positions); every changed row with live's row at that position, the
printed form and active corrections there - the input lane B's rows file is drawn from.

  python3 -u scripts/read_split_refusal_20261201.py --out DIR --prior FILE [--db PATH]
  (--prior = the 12/1 read's moves_bad.tsv)

Opens the database read-only (mode=ro). Writes only refused.tsv, changed_rows.tsv, counts.tsv in --out.
Exit 0 = every check passed; 2 = a check failed, do not trust the read; 1 = stopped.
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
WORDS_N, VERSES_N, SURFACE_N, ACTIVE_N = 626309, 31237, 394382, 1826          # DESIGN 9.297-9.302
PRIOR_SHA = "6efaaf77f93a332818e38fb38fdf0f2e8da893e3704f56a80b005132f03f1feb"  # 12/1 moves_bad.tsv (9.302)
PRIOR_MOVES, PRIOR_BAD = 17462, 184
POSITIVES = {("Exo 2:10", "337"), ("1Ch 28:2", "1096"), ("Job 29:22", "2980"), ("Psa 25:5", "5278"),
             ("Psa 119:35", "2309"), ("Eze 16:15", "1096"), ("Dan 10:13", "2641"), ("1Co 14:6", "2980"),
             ("2Co 12:16", "2983"), ("Act 24:16", "778"), ("Act 25:10", "1163"), ("Gal 2:11", "436"),
             ("Joh 10:16", "1163"), ("Joh 18:39", "630"), ("Joh 21:22", "2309"), ("Joh 21:23", "2309"),
             ("Luk 12:22", "3004"), ("Mar 14:31", "1163"), ("Mat 25:21", "2525"), ("Mat 25:23", "2525"),
             ("1Ki 21:29", "1863")}
NEG_PHRASE = {("Mar 11:25", "you have anything"), ("Mar 11:28", "you should do these things?"),
              ("Act 12:5", "Then indeed"), ("Act 23:18", "Then indeed"), ("Joh 19:24", "Then indeed"),
              ("Joh 5:4", "The one then")}
NEG_NUM = {("Hag 1:4", "1510"), ("1Co 10:22", "1510")}
LIVE_DIFFERS = ("Job 22:8", "Zec 8:13", "1Pe 5:12", "2Co 8:10", "Eph 3:3", "Mat 26:44")   # 12/1 read


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def base(st):
    return (st or "").split(".")[0]


class Trace:
    """Wraps BW._split_compounds: runs the real pass with refuse_helpers = self.refuse; records moves."""

    def __init__(self):
        self.real = BW._split_compounds
        self.refuse = True
        self.calls = []             # one list of moves per call, in call order
        self.rcalls = []            # the build's own refusal log per call, same order

    def __call__(self, rows, lex, carry=False, ren=None, refuse_helpers=True, refusals=None):
        self.moves = []
        self.calls.append(self.moves)
        before = list(rows)
        for k, r in enumerate(rows):
            rows[k] = r[:11] + (("__T", k, r[11]),) + r[12:]
        mine = []
        self.real(rows, lex, carry, ren=ren, refuse_helpers=self.refuse and refuse_helpers, refusals=mine)
        if refusals is not None:
            refusals.extend(mine)
        bypos = {r[0]: r for r in before}
        self.rcalls.append([dict(hold_base=bypos[hp][4] or "", hold_before=bypos[hp][1], recv_base=bypos[rp][4] or "",
                                 recv_eng=w.replace(" (kept with the phrase)", ""), cascade=w.endswith("(kept with the phrase)"),
                                 hold_pos=hp, recv_pos=rp)
                            for hp, rp, w in mine])
        after = {}
        for n, r in enumerate(rows):
            tag = r[11]
            if not (isinstance(tag, tuple) and len(tag) == 3 and tag[0] == "__T"):
                raise RuntimeError("a row lost its trace tag")
            after[tag[1]] = r
            rows[n] = r[:11] + (tag[2],) + r[12:]
        if sorted(after) != list(range(len(before))):
            raise RuntimeError("rows added or lost inside _split_compounds")
        for k, b in enumerate(before):
            a = after[k]
            if (b[1] or "").strip() or not (a[1] or "").strip():
                continue
            h = max((x for x in range(k) if (before[x][1] or "").strip()), default=None)
            if h is None:
                raise RuntimeError("a receiver with no holder before it")
            self.moves.append(dict(recv_pos=a[0], recv_num=a[3] or "", recv_base=b[4] or "", recv_eng=a[1],
                                   hold_pos=after[h][0], hold_num=after[h][3] or "", hold_base=before[h][4] or "",
                                   hold_before=before[h][1], hold_after=after[h][1] or ""))


def mkey(m):
    """One move: verse, holder (number + its English before the pass), receiver number, words received.
    Positions and the holder's English after are left out: when a holder gives two words and one is
    refused, the kept move is the same move, but the holder keeps one word more and fewer rows swap."""
    return (m["verse"], m["hold_base"], tuple(BW.split_words(m["hold_before"])), m["recv_base"],
            tuple(BW.split_words(m["recv_eng"])))


def fmt(x):
    return "\\N" if x is None else str(x).replace("\t", " ").replace("\n", " ")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(DB))
    ap.add_argument("--out", required=True)
    ap.add_argument("--prior", required=True)
    args = ap.parse_args(argv)
    bad = 0
    if sha(args.prior) != PRIOR_SHA:
        print(f"SPLIT REFUSAL READ: STOP - {args.prior} is not the 12/1 moves_bad.tsv ({sha(args.prior)})")
        return 1
    with open(args.prior, encoding="utf-8", newline="") as f:
        prior = list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))
    prior_keys = {(r["verse"], int(r["receiver_pos"]), r["receiver_num"], tuple(BW.split_words(r["received"])))
                  for r in prior}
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
        live = defaultdict(dict)
        for i, p, eng, head, st, sb, gp, bid in conn.execute(
                "SELECT verse_id, position, english, english_head, strongs, strongs_base, greek_pos, bracket_id FROM words"):
            live[i][p] = (eng, head, st or "", sb or "", gp, bid)
        surf = {(i, p): f for i, p, f in conn.execute("SELECT verse_id, position, form FROM abp_surface")}
        corr = defaultdict(list)
        for b, c, vs, p, fld, led, cv in conn.execute(
                "SELECT book, chapter, verse, position, field, ledger_ref, corrected_value FROM abp_corrections"
                " WHERE status='active'"):
            corr[(b, int(c), int(vs), int(p))].append(f"{led}:{fld}={cv!r}")
        lex = BW.load_lexicon(conn)
    finally:
        conn.close()
    os.makedirs(args.out, exist_ok=True)

    rahlfs, tagnt = BW._pronoun_sources()
    ren, names = BW.build_attestation_map(), BW.load_name_roster()
    app = BW.AppTransplant(BW.abp_source_texts())
    tr = Trace()
    BW._split_compounds = tr
    moves = {False: [], True: []}
    final = {}                                    # verse -> {False: rows, True: rows}
    verdict_diff = []
    skipped_verses = []                           # DESIGN 9.302: composed with the refusal OFF
    build_refusals = []                           # the changed build's own refusal log, inserted builds only
    try:
        for ab, c, vs, raw in BW.iter_verses(*BW._abp_sources()):
            key = (ab, c, vs)
            name = f"{ab} {c}:{vs}"
            got, vd = {}, {}
            for refuse in (False, True):
                tr.refuse = refuse
                tr.calls = []
                tr.rcalls = []
                wds, corrs = BW._pronoun_corrections(ab, c, vs, raw, rahlfs, tagnt, [])
                old_refused = []
                old_rows = BW.build_verse_words(wds, [], lex, ren=ren, article_refusals=[], names=names,
                                                pn_star_refusals=[], split_refusals=old_refused)
                rows = app.apply(key, raw, corrs, old_rows, [], lex, ren=ren, names=names, old_refused=old_refused)
                composed = app.verdict.get(key) == ""
                skipped = refuse and key in app.split_skipped
                vd[refuse] = app.verdict.get(key)
                # the call whose rows were inserted: old ON = 0; feed ON = 1; on a skipped verse feed OFF = 3
                ci = (3 if skipped else 1) if composed else 0
                calls = tr.calls[ci] if tr.calls else []
                for m in calls:
                    m.update(verse=name, key=key, build=("feed" if composed else "old") + (" (OFF)" if skipped else ""))
                    moves[refuse].append(m)
                if refuse and tr.rcalls and not skipped:
                    for x in tr.rcalls[ci]:
                        x.update(verse=name, key=key)
                        build_refusals.append(x)
                got[refuse] = rows
                if skipped:
                    skipped_verses.append(name)
            if vd[False] != vd[True]:
                verdict_diff.append((name, vd[False], vd[True]))
            final[name] = (key, got[False], got[True])
    finally:
        BW._split_compounds = tr.real
    print(f"the build re-run twice per verse ({len(final):,} verses): refusal OFF (the build as it wrote live) and ON "
          f"(as changed); Rahlfs {'on' if rahlfs else 'OFF'}, TAGNT {'on' if tagnt else 'OFF'}, attestation map + "
          f"names, live lexicon, app step on, BibleHub off; app-step verdict differs OFF vs ON: {len(verdict_diff)}")
    for x in verdict_diff[:20]:
        print(f"  verdict {x}")
    bad += bool(verdict_diff)
    print(f"verses the app step composed with the refusal OFF (the two sets did not line up; the verse stays as it "
          f"was): {len(skipped_verses)} {skipped_verses[:40]}")

    # --- M2: the OFF build = the 12/1 read ---
    pred = [m for m in moves[False] if BW.split_move_refused(m["hold_base"], m["hold_after"], m["recv_base"],
                                                              m["recv_eng"], lex, ren)]
    exempt = [m for m in pred if BW._backwards_pair_fires(m["hold_base"], m["hold_after"], m["recv_base"],
                                                           m["recv_eng"], lex)]
    skip_set = set(skipped_verses)
    kept_skip = [m for m in pred if m not in exempt and m["verse"] in skip_set]     # stays: sets did not line up
    refused = [m for m in pred if m not in exempt and m["verse"] not in skip_set]
    pk = {(m["verse"], m["recv_pos"], m["recv_num"], tuple(BW.split_words(m["recv_eng"]))) for m in pred}
    m2 = len(moves[False]) == PRIOR_MOVES and len(pred) == PRIOR_BAD and pk == prior_keys
    print(f"M2 the OFF build = the 12/1 read: moves {len(moves[False]):,} (12/1: {PRIOR_MOVES:,}); by the rule "
          f"{len(pred)} (12/1: {PRIOR_BAD}); same moves as its moves_bad.tsv: "
          f"{'yes' if pk == prior_keys else f'NO - only here {sorted(pk - prior_keys)[:5]}, only 12/1 {sorted(prior_keys - pk)[:5]}'}"
          f" - {'PASS' if m2 else 'FAILED'}")
    bad += not m2

    # --- M1: ON moves = OFF moves minus what the changed build refused (its own log) ---
    # The build logs each refused move, and each move it keeps with its phrase because a refused word before it went
    # back to the holder (else fronting it would put the phrase out of order: Act 24:23, Psa 81:14).
    off_keys = Counter(mkey(m) for m in moves[False])
    on_keys = Counter(mkey(m) for m in moves[True])
    rule_log = [x for x in build_refusals if not x["cascade"]]
    cascade = [x for x in build_refusals if x["cascade"]]
    want = off_keys - Counter(mkey(x) for x in build_refusals)
    m1 = on_keys == want and Counter(mkey(x) for x in rule_log) == Counter(mkey(m) for m in refused)
    print(f"M1 moves ON = moves OFF minus the refused: OFF {len(moves[False]):,}; refused by the rule {len(rule_log)} "
          f"(predicted from the OFF moves {len(refused)}: {'the same moves' if Counter(mkey(x) for x in rule_log) == Counter(mkey(m) for m in refused) else 'NOT the same'}); "
          f"kept with their phrase {len(cascade)}; exempt (the later backwards swap repairs them) {len(exempt)}; kept as "
          f"they are because the verse's two sets did not line up {len(kept_skip)}; ON {len(moves[True]):,}; every "
          f"other move identical: {'yes' if on_keys == want else 'NO'} - {'PASS' if m1 else 'FAILED'}")
    for x in cascade:
        print(f"  kept with its phrase: {x['verse']} holder @{x['hold_pos']} G{x['hold_base']} {x['hold_before']!r}, the "
              f"word {x['recv_eng']!r} for @{x['recv_pos']} G{x['recv_base']}")
    if not m1:
        for k in list((want - on_keys).elements())[:10]:
            print(f"  expected, not made ON: {k}")
        for k in list((on_keys - want).elements())[:10]:
            print(f"  made ON, not expected: {k}")
    bad += not m1

    # --- M3: controls ---
    rk = {(m["verse"], base(m["recv_num"])) for m in refused}
    miss = sorted(POSITIVES - rk)
    hit = sorted({v for v, ph in NEG_PHRASE for m in refused if m["verse"] == v
                  and BW.split_words(m["hold_before"]) == BW.split_words(ph)}
                 | {v for v, n in NEG_NUM for m in refused if m["verse"] == v and n in (base(m["recv_num"]), base(m["hold_num"]))})
    print(f"M3 the 21 positives refused: {'PASS' if not miss else 'FAILED, not refused ' + str(miss)}; "
          f"the 8 negatives not refused: {'PASS' if not hit else 'FAILED: ' + str(hit)}")
    bad += bool(miss) + bool(hit)

    # --- R1 + the changed rows ---
    ref_verses = {m["verse"] for m in refused}
    changed, rows_out = set(), []
    for name, (key, off, on) in final.items():
        if off == on:
            continue
        changed.add(name)
        lv = live.get(vid.get(key), {})
        offp = {r[0]: r for r in off}
        onp = {r[0]: r for r in on}
        for p in sorted(set(offp) | set(onp)):
            ro, rn = offp.get(p), onp.get(p)
            if ro == rn:
                continue
            l = lv.get(p)
            rows_out.append((name, p, ro, rn, l, surf.get((vid.get(key), p)), corr.get((*key, p), [])))
    r1 = changed == ref_verses
    print(f"R1 verses whose final rows differ OFF vs ON: {len(changed)}; verses with a refused move: {len(ref_verses)}; "
          f"the same verses: {'yes' if r1 else 'NO'} - {'PASS' if r1 else 'FAILED'}")
    if not r1:
        print(f"  differ, no refused move: {sorted(changed - ref_verses)[:20]}")
        print(f"  refused move, no difference: {sorted(ref_verses - changed)[:20]}")
    bad += not r1

    def cell(r):
        return "-" if r is None else f"{r[1]!r} G{r[3]}"

    def lcell(r):
        return "-" if r is None else f"{r[0]!r} G{r[2]}"

    # changed rows vs live
    live_eq_off = sum(1 for x in rows_out if x[4] is not None and x[2] is not None and (x[4][0] or None) == (x[2][1] or None)
                      and x[4][2] == (x[2][3] or ""))
    print(f"changed rows: {len(rows_out):,} in {len(changed)} verses; live's row there = the OFF build's English and "
          f"number: {live_eq_off:,}; differs: {len(rows_out) - live_eq_off:,} (listed in changed_rows.tsv)")
    with open(os.path.join(args.out, "changed_rows.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("verse\tposition\toff_english\toff_strongs\toff_greek_pos\toff_bracket\ton_english\ton_head\ton_strongs\t"
                "on_greek_pos\ton_bracket\tlive_english\tlive_strongs\tlive_greek_pos\tlive_bracket\tlive_form\t"
                "active_corrections\n")
        for name, p, ro, rn, l, fm, cs in rows_out:
            f.write("\t".join(fmt(x) for x in (
                name, p, ro and ro[1], ro and ro[3], ro and ro[5], ro and ro[6], rn and rn[1], rn and rn[2],
                rn and rn[3], rn and rn[5], rn and rn[6], l and l[0], l and l[2], l and l[4], l and l[5], fm,
                " ; ".join(cs))) + "\n")
    with open(os.path.join(args.out, "refused.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("verse\tbuild\tkind\tholder_pos\tholder_num\tholder_before\tholder_after_old\treceiver_pos\t"
                "receiver_num\treceived_old\n")
        ck = {mkey(x) for x in cascade}
        cascade_moves = [m for m in moves[False] if mkey(m) in ck]
        for kind, ms in (("refused", refused), ("kept with its phrase", cascade_moves), ("exempt", exempt),
                         ("kept: sets did not line up", kept_skip)):
            for m in ms:
                f.write("\t".join(fmt(x) for x in (m["verse"], m["build"], kind, m["hold_pos"], m["hold_num"],
                                                     m["hold_before"], m["hold_after"], m["recv_pos"], m["recv_num"],
                                                     m["recv_eng"])) + "\n")
    with open(os.path.join(args.out, "counts.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("item\tn\n")
        for k, n in (("moves_off", len(moves[False])), ("moves_on", len(moves[True])), ("by_rule", len(pred)),
                     ("refused", len(refused)), ("exempt", len(exempt)), ("kept_not_lined_up", len(kept_skip)),
                     ("verses_composed_off", len(skipped_verses)), ("verses_changed", len(changed)),
                     ("rows_changed", len(rows_out)), ("rows_live_eq_off", live_eq_off)):
            f.write(f"{k}\t{n}\n")

    print("=== the exempt moves (left as they are: the later backwards-pairing swap puts each number under its word) ===")
    for m in exempt:
        print(f"  {m['verse']} @{m['hold_pos']} G{m['hold_num']} {m['hold_after']!r} -> @{m['recv_pos']} G{m['recv_num']} "
              f"{m['recv_eng']!r}")
    print("=== the 6 rows the 12/1 read found different on live, end to end ===")
    for name in LIVE_DIFFERS:
        key, off, on = final[name]
        ms = [m for m in moves[False] if m["verse"] == name and (m in pred)]
        pos = sorted({m["hold_pos"] for m in ms} | {m["recv_pos"] for m in ms})
        kind = "exempt" if any(m in exempt for m in ms) else "refused" if any(m in refused for m in ms) else "?"
        lv = live.get(vid.get(key), {})
        offp, onp = {r[0]: r for r in off}, {r[0]: r for r in on}
        print(f"  {name} ({kind}): " + " | ".join(
            f"@{p} OFF {cell(offp.get(p))} ON {cell(onp.get(p))} LIVE {lcell(lv.get(p))} corr {corr.get((*key, p), [])}"
            for p in pos))
    print("=== every refused move (verse [build] holder: old -> as changed | receiver: old -> as changed | live) ===")
    for m in refused:
        key, off, on = final[m["verse"]]
        onp = {r[0]: r for r in on}
        lv = live.get(vid.get(key), {})
        print(f"  {m['verse']} [{m['build']}] @{m['hold_pos']} G{m['hold_num']} {m['hold_after']!r} | "
              f"@{m['recv_pos']} G{m['recv_num']} {m['recv_eng']!r} || ON: "
              + " ; ".join(f"@{p} {cell(onp.get(p))}" for p in sorted({m['hold_pos'], m['recv_pos']}))
              + " || LIVE: " + " ; ".join(f"@{p} {lcell(lv.get(p))}" for p in sorted({m['hold_pos'], m['recv_pos']})))
    for nm in ("refused.tsv", "changed_rows.tsv", "counts.tsv"):
        p = os.path.join(args.out, nm)
        with open(p, encoding="utf-8") as fh:
            n = sum(1 for _ in fh) - 1
        print(f"file: {p} ({n} lines + header) sha256 {sha(p)}")
    print(f"SPLIT REFUSAL READ CHECKS: {'PASS' if not bad else 'FAILED - do not trust the read'}")
    return 2 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
