#!/usr/bin/env python3
"""Read-only: the 229 cut source tags the split detector never listed (DESIGN 9.280 (b), 9.290 open item),
read on live row by row, so their rows file can be drafted on the same path as the 506.

Input: docs/handoffs/drafts/SPLIT_DOUBLES/not_detected_20261125.tsv (sha-pinned; 230 lines = 173 of the
10/25 list's outside-bracket half + 1 of its both-inside half (Amo 3:4 G2192) + 55 on no list + 2Sa 3:35
G4018.4, the word the detector caught in part, already written 11/28 and read here as the control).
Each line is one source tag the build cuts into 2+ word rows: verse, number, the source position of its
first piece, and the pieces' English as the build emits them.

For every line it re-derives the pieces from abp_texts/ (the build's own tokeniser, classify_split_pairs.tokens)
and refuses to go on if the file and the source disagree; then reads live at those positions: english,
english_head, strongs, strongs_base, greek_pos, bracket_id, italic, italic_words, the printed form and its
spelling, and every active correction row on that (verse, position). One verdict per line:
  LINES UP                  every piece's row carries the number and the piece's English
  LINES UP, ENGLISH DIFFERS every piece's row carries the number; some English is not the piece's
  ONE ROW LEFT              exactly one piece's row carries the number (already one numbered row)
  DOES NOT LINE UP          anything else; every row of the verse with the number is printed
The nine G1473 lines go through the build's pronoun retag, so a piece "carries the number" when its live
number is in the same pronoun family (classify_split_pairs.same_num); the live number is printed.

  python3 -u scripts/read_split_not_detected_20261128.py --out DIR [--db PATH]

Opens the database read-only (mode=ro). Writes only rows.tsv and entries.tsv in --out.
Exit 0 = every control passed; 2 = a control failed, do not trust the read; 1 = stopped.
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
from classify_split_pairs import cut_words, same_num, source_verses, tokens  # noqa: E402

ND = ROOT / "docs" / "handoffs" / "drafts" / "SPLIT_DOUBLES" / "not_detected_20261125.tsv"
ND_SHA = "0b7fd02e04ef8b0358fb0c0941425a49a0df4b419e3337523449ddef477dbdcb"   # DESIGN 9.280 (as read there)
ND_TALLY = {"10/25 list: outside-bracket": 173, "10/25 list: both-inside-bracket": 1, "no list": 55,
            "detector, in part (first piece missed)": 1}
DB = ROOT / "bible.db"
# Live as last read (DESIGN 9.290 (3)); a difference is printed and fails the controls.
WORDS_N, VERSES_N, SURFACE_N, ACTIVE_N = 626309, 31237, 394553, 1430
# The control: 2Sa 3:35 G4018.4, written 11/28 00:40Z (rows file c95b2722..., word 63): the number and the
# form on @6 only; @5 and @7 without either, each with a SPLIT-DOUBLE row on strongs and strongs_base.
CONTROL = ("2Sa 3:35", "4018.4")
CONTROL_KEEP, CONTROL_FORM, CONTROL_STRIP = 6, "περιδειπνήσαι", (5, 7)


PRONOUN = {"1473", "4771", "846", "2249", "5210", "1438", "848", "4572", "1683"}   # = classify_split_pairs


class Stop(Exception):
    pass


def carries(st, sb, number):
    """A live row carries the line's number: the full dotted number exactly (the dotted-number rule), or for
    a G1473 line any number of the pronoun family (the build's retag); strongs_base must match strongs."""
    if not st or st == "*" or sb != "G" + st.split(".")[0]:
        return False
    if number.split(".")[0] in PRONOUN:
        return same_num(st.split(".")[0], number.split(".")[0])
    return st == number


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def ref3(v):
    book, cv = v.split(" ")
    ch, vs = cv.split(":")
    return book, int(ch), int(vs)


def load_entries():
    got = sha(ND)
    if got != ND_SHA:
        raise Stop(f"{ND.name}: sha {got}, pinned {ND_SHA}")
    with open(ND, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))
    tally = Counter(r["listed"] for r in rows)
    if dict(tally) != ND_TALLY:
        raise Stop(f"{ND.name}: lines by list {dict(tally)}, expected {ND_TALLY}")
    out = []
    for n, r in enumerate(rows, 1):
        out.append({"n": n, "verse": r["verse"], "key3": ref3(r["verse"]), "number": r["strongs"],
                    "pos": int(r["source_position"]), "shape": r["shape"], "listed": r["listed"],
                    "pieces": r["pieces"].split(" | ")})
    keys = [(e["verse"], e["pos"]) for e in out]
    if len(keys) != len(set(keys)):
        raise Stop("two lines start at the same (verse, position)")
    return out


def check_source(entries):
    """The file's pieces must be what the build's tokeniser emits today, from ONE tag with the number."""
    src = source_verses()
    bad = []
    for e in entries:
        text = src.get(e["verse"])
        if text is None:
            bad.append(f"{e['verse']}: not in abp_texts")
            continue
        toks = tokens(text)
        k = len(e["pieces"])
        got = toks[e["pos"]:e["pos"] + k]
        if (len(got) != k or [t[0] for t in got] != e["pieces"] or len({t[2] for t in got}) != 1
                or any(not same_num(t[1], e["number"]) for t in got)):
            bad.append(f"{e['verse']} @{e['pos']}: file {e['pieces']} vs source {[(t[0], t[1], t[2]) for t in got]}")
            continue
        cut, tags = cut_words(text, e["number"])
        e["src_tag"] = got[0][3]
        e["src_tags_in_verse"], e["src_cut_in_verse"] = tags, cut
    if bad:
        raise Stop(f"{len(bad)} line(s) differ from abp_texts:\n  " + "\n  ".join(bad[:20]))
    print(f"source: all {len(entries)} lines re-derived from abp_texts, each one tag cut into "
          f"{dict(Counter(len(e['pieces']) for e in entries))} pieces (pieces: lines)")


def read_live(conn, entries):
    want = {e["key3"] for e in entries}
    vid = {}
    for i, b, c, v in conn.execute("SELECT id, book, chapter, verse FROM verses"):
        if (b, c, v) in want:
            if (b, c, v) in vid:
                raise Stop(f"verse {(b, c, v)}: two rows")
            vid[(b, c, v)] = i
    miss = want - set(vid)
    if miss:
        raise Stop(f"{len(miss)} verse(s) not on live, e.g. {sorted(miss)[:3]}")
    ids = sorted(set(vid.values()))
    q = ",".join("?" * len(ids))
    words = defaultdict(dict)
    for row in conn.execute(
            "SELECT verse_id, position, english, english_head, strongs, strongs_base, greek_pos, bracket_id, italic,"
            f" italic_words FROM words WHERE verse_id IN ({q})", ids):
        if row[1] in words[row[0]]:
            raise Stop(f"words ({row[0]}, {row[1]}): two rows")
        words[row[0]][row[1]] = row[2:]
    surf = {}
    for v, p, f, t in conn.execute(f"SELECT verse_id, position, form, translit FROM abp_surface WHERE verse_id IN ({q})",
                                   ids):
        if (v, p) in surf:
            raise Stop(f"abp_surface ({v}, {p}): two rows")
        surf[(v, p)] = (f, t)
    corr = defaultdict(list)
    for b, c, v, p, fld, led, cv in conn.execute(
            "SELECT book, chapter, verse, position, field, ledger_ref, corrected_value FROM abp_corrections"
            " WHERE status='active'"):
        corr[(b, int(c), int(v), int(p))].append(f"{led}:{fld}={cv!r}")
    return vid, words, surf, corr


def judge(e, vid, words, surf, corr):
    v = vid[e["key3"]]
    vw = words[v]
    lines, has, eng_ok = [], [], []
    for j, piece in enumerate(e["pieces"]):
        p = e["pos"] + j
        w = vw.get(p)
        f, t = surf.get((v, p), (None, None))
        c = corr.get((*e["key3"], p), [])
        if w is None:
            has.append(False)
            eng_ok.append(False)
            lines.append((j, piece, p, None, None, None, None, None, None, None, None, f, t, c))
            continue
        eng, head, st, sb, gp, bid, it, iw = w
        has.append(carries(st, sb, e["number"]))
        eng_ok.append(eng == piece)
        lines.append((j, piece, p, eng, head, st, sb, gp, bid, it, iw, f, t, c))
    k = len(e["pieces"])
    if sum(has) == k:
        verdict = "LINES UP" if all(eng_ok) else "LINES UP, ENGLISH DIFFERS"
    elif sum(has) == 1 and all(eng_ok):
        verdict = "ONE ROW LEFT"
    else:
        verdict = "DOES NOT LINE UP"
    in_verse = sorted(p for p, w in vw.items() if carries(w[2], w[3], e["number"]))
    forms = [x[11] for x in lines]
    fk = ("no form" if not any(forms) else "one form" if sum(1 for x in forms if x) == 1
          else "same form" if len({x for x in forms if x}) == 1 and all(forms) else "forms differ / some")
    return verdict, lines, in_verse, fk


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(DB))
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    try:
        entries = load_entries()
        print(f"input: {ND.name} sha {ND_SHA[:8]}... = pin; {len(entries)} lines {dict(Counter(e['listed'] for e in entries))}")
        check_source(entries)
        conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
        try:
            bad = 0
            mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
            w, v, s = (conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("words", "verses", "abp_surface"))
            a = conn.execute("SELECT count(*) FROM abp_corrections WHERE status='active' AND applied_at='ingest'").fetchone()[0]
            ok = (w, v, s, a) == (WORDS_N, VERSES_N, SURFACE_N, ACTIVE_N)
            bad += not ok
            print(f"live (opened read-only): journal {mode}; words {w:,}; verses {v:,}; abp_surface {s:,}; "
                  f"active corrections {a:,} - {'as last read' if ok else 'NOT as last read (626,309 / 31,237 / 394,553 / 1,430)'}")
            vid, words, surf, corr = read_live(conn, entries)
        finally:
            conn.close()
    except Stop as e:
        print(f"NOT-DETECTED READ: STOP - {e}")
        sys.exit(1)

    os.makedirs(args.out, exist_ok=True)
    tally, tally_forms, results = Counter(), Counter(), []
    for e in entries:
        verdict, lines, in_verse, fk = judge(e, vid, words, surf, corr)
        results.append((e, verdict, lines, in_verse, fk))
        if (e["verse"], e["number"]) != CONTROL:
            tally[(e["listed"], verdict)] += 1
            tally_forms[(verdict, fk)] += 1
    with open(os.path.join(args.out, "rows.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("line\tverse\tnumber\tpiece\tsource_english\tposition\tenglish\tenglish_head\tstrongs\tstrongs_base\t"
                "greek_pos\tbracket_id\titalic\titalic_words\tform\ttranslit\tactive_corrections\n")
        for e, _v, lines, _iv, _fk in results:
            for (j, piece, p, eng, head, st, sb, gp, bid, it, iw, fm, tr, c) in lines:
                f.write("\t".join("\\N" if x is None else str(x).replace("\t", " ") for x in
                                  (e["n"], e["verse"], e["number"], j, piece, p, eng, head, st, sb, gp, bid, it, iw,
                                   fm, tr, " ; ".join(c))) + "\n")
    with open(os.path.join(args.out, "entries.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("line\tverse\tnumber\tsource_position\tshape\tlisted\tpieces\tverdict\tforms\t"
                "rows_with_number_in_verse\tsource_tags_in_verse\tsource_cut_tags_in_verse\tsource_tag\n")
        for e, verdict, _l, in_verse, fk in results:
            f.write("\t".join(str(x).replace("\t", " ") for x in (
                e["n"], e["verse"], e["number"], e["pos"], e["shape"], e["listed"], " | ".join(e["pieces"]), verdict,
                fk, ",".join(map(str, in_verse)), e["src_tags_in_verse"], e["src_cut_in_verse"], e["src_tag"])) + "\n")

    # control: 2Sa 3:35 G4018.4 as written 11/28
    ce = [r for r in results if (r[0]["verse"], r[0]["number"]) == CONTROL]
    cok = False
    if len(ce) == 1:
        e, verdict, lines, in_verse, _fk = ce[0]
        by = {x[2]: x for x in lines}
        cok = (verdict == "ONE ROW LEFT" and in_verse == [CONTROL_KEEP] and by[CONTROL_KEEP][11] == CONTROL_FORM
               and all(by[p][5] == "" and by[p][6] == "" and by[p][11] is None
                       and sorted(x.split("=")[0] for x in by[p][13]) == ["SPLIT-DOUBLE:strongs", "SPLIT-DOUBLE:strongs_base"]
                       for p in CONTROL_STRIP))
        print(f"control, 2Sa 3:35 G4018.4 (written 11/28): {verdict}; number on {in_verse}; "
              + "; ".join(f"@{x[2]} {x[3]!r} {x[5]!r}/{x[6]!r} form {x[11]!r} corr {x[13]}" for x in lines)
              + f" - {'PASS' if cok else 'FAILED'}")
    else:
        print(f"control, 2Sa 3:35 G4018.4: {len(ce)} lines - FAILED")
    bad += not cok

    n = len(entries) - 1
    print(f"=== the {n} lines (the control left out) ===")
    for k in sorted(tally):
        print(f"  {k[0]:40} {k[1]:27} {tally[k]}")
    print("by verdict and printed forms on the pieces:")
    for k in sorted(tally_forms):
        print(f"  {k[0]:27} {k[1]:22} {tally_forms[k]}")
    hits = [(e, lines) for e, _v, lines, _iv, _fk in results
            if (e["verse"], e["number"]) != CONTROL and any(x[13] for x in lines)]
    print(f"lines with an active correction on a piece's row: {len(hits)}")
    for e, lines in hits:
        print(f"  #{e['n']} {e['verse']} G{e['number']}: " + "; ".join(f"@{x[2]} {x[13]}" for x in lines if x[13]))
    print("every line that is not LINES UP, and every pronoun-family line, in full:")
    shown = 0
    for e, verdict, lines, in_verse, fk in results:
        if (e["verse"], e["number"]) == CONTROL or (verdict == "LINES UP" and e["number"].split(".")[0] not in PRONOUN):
            continue
        shown += 1
        print(f"  #{e['n']} {e['verse']} G{e['number']} [{e['listed']}] {verdict}; number in the verse on {in_verse}: "
              + " | ".join(f"@{x[2]} src {x[1]!r} live {x[3]!r} {x[5]!r} form {x[11]!r}" for x in lines))
    print(f"  ({shown} shown)")
    for name, n in (("rows.tsv", sum(len(r[2]) for r in results)), ("entries.tsv", len(results))):
        p = os.path.join(args.out, name)
        print(f"file: {p} ({n} lines + header) sha256 {sha(p)}")
    print(f"NOT-DETECTED READ CONTROLS: {'PASS' if not bad else 'FAILED - do not trust the read'}")
    sys.exit(2 if bad else 0)


if __name__ == "__main__":
    main()
