#!/usr/bin/env python3
"""Read-only: the mechanism-keyed count (DESIGN 9.301 (b)). Every word the build's _split_compounds hands to a
blank Greek word, move by move, judged, and laid against live.

The build is re-run here exactly as the live build ran it (build_words_from_abp: iter_verses, Rahlfs/TAGNT
pronoun corrections, the attestation map and name roster, live's own lexicon via load_lexicon; BibleHub off -
it sets greek_pos / italics only, never English), with the app-edition step (AppTransplant.apply, the pinned
feed) on every verse. _split_compounds is wrapped, not copied: each row is tagged with its index before the
call (in the morph cell, which the pass only carries), the real pass runs, the tag is read back and the morph
restored, so the rows handed on are the build's own. A MOVE = a row blank before the call with English after
it (the receiver), from the nearest row before it that had English (the holder). The verse's live English came
from the FEED build when the app step composed the verse, else from the OLD build; that build's moves are the
ones counted.

A move is BAD when all four hold:
  1  the receiver's number is a content number (not a pronoun, article, particle, preposition, conjunction,
     negative; not εἰμί; not G*)
  2  every word it received is a helper word (pronoun, article, preposition, auxiliary: 'I', 'it', 'to', 'a',
     'was', 'be', ...)
  3  the holder's number is a function number
  4  the holder still holds a word that is not its own: not a pronoun word, not 'one/thing(s)', not in its
     dictionary words (load_lexicon), and - for a pronoun - not a case word ('to', 'for', 'of', ...); for other
     function numbers the words ABP prints on that number elsewhere (the attestation map) also count as its own.
     (The attestation map is NOT used for pronouns: the source's own pooling puts 'may', 'will', ... on G1473.)
Each bad move is laid against live: the receiver's and holder's live rows at the build's positions, same
number and same words = 'live has this cut'. Its cause is read per moved word: a KJV rendering of the
receiver's number, Strong's 'i.e.', or other words of Strong's definition prose; and which lexicon row
(G or H) the build's dictionary used for that bare number (load_lexicon keys by the bare number, last row wins).

Controls: the 21 positives (DESIGN 9.300-9.301, Eze 16:15 among them) are BAD moves; the 8 negatives (Hag 1:4,
1Co 10:22 by their εἰμί row; Mar 11:25, Mar 11:28, Act 12:5, Act 23:18, Joh 19:24, Joh 5:4 by the holder's
phrase) are not. Live figures as last read.

  python3 -u scripts/read_split_moves_20261130.py --out DIR [--db PATH]

Opens the database read-only (mode=ro). Writes only moves_bad.tsv, counts.tsv in --out.
Exit 0 = every control passed; 2 = a control failed, do not trust the read; 1 = stopped.
"""
import argparse
import hashlib
import os
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import build_words_from_abp as BW  # noqa: E402
from read_pool_cuts_20261130 import (FUNC_NUMS, FW_EN, NEUTRAL, POSITIVES as POS20, PRON_NUMS, PRON_WORDS,  # noqa: E402
                                     base, words)

DB = ROOT / "bible.db"
WORDS_N, VERSES_N, SURFACE_N, ACTIVE_N = 626309, 31237, 394382, 1826          # DESIGN 9.297-9.301
POSITIVES = set(POS20) | {("Eze 16:15", "1096")}                               # the 21 (DESIGN 9.301)
# Negatives (DESIGN 9.301): named by the holder's phrase, since a verse can hold a second, real bad cut
# (Mar 11:28 'do you do these things?' -> 'do' on ποιέω is one; the negative is its 'you should do these things?').
NEG_PHRASE = {("Mar 11:25", "you have anything"), ("Mar 11:28", "you should do these things?"),
              ("Act 12:5", "Then indeed"), ("Act 23:18", "Then indeed"), ("Joh 19:24", "Then indeed"),
              ("Joh 5:4", "The one then")}
NEG_NUM = {("Hag 1:4", "1510"), ("1Co 10:22", "1510")}     # εἰμί with its own English: never a BAD move's row
CASE = frozenset({"to", "for", "of", "with", "by", "on", "in", "from", "at", "upon", "unto", "into", "against",
                  "before", "among", "over", "toward", "towards"})
STAYS = frozenset(BW.ARTICLE_STAYS)
L_KJV, L_IE, L_PROSE = "a KJV rendering", "Strong's 'i.e.'", "Strong's definition prose"


def fam(b):
    return "1473" if b in PRON_NUMS else b


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class Trace:
    """Wraps BW._split_compounds; records moves under the current label."""

    def __init__(self):
        self.real = BW._split_compounds
        self.label = None
        self.moves = defaultdict(list)      # label -> [move]

    def __call__(self, rows, lex, carry=False, **kw):
        # **kw: the build passes ren / refuse_helpers / refusals since DESIGN 9.302 (this read ran 12/1, before)
        before = list(rows)
        for k, r in enumerate(rows):
            rows[k] = r[:11] + (("__T", k, r[11]),) + r[12:]
        self.real(rows, lex, carry, **kw)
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
            self.moves[self.label].append(dict(
                recv_pos=a[0], recv_num=a[3] or "", recv_eng=a[1], hold_pos=after[h][0], hold_num=after[h][3] or "",
                hold_before=before[h][1], hold_after=after[h][1] or ""))


def own(hold_num, w, lex, ren):
    b = base(hold_num)
    if w in PRON_WORDS or w in STAYS or w in lex.get(b, set()):
        return True
    if b in PRON_NUMS:
        return w in CASE
    return w in ren.get(b, set())


def is_bad(m, lex, ren):
    r, h = base(m["recv_num"]), base(m["hold_num"])
    if not r or r == "*" or r in FUNC_NUMS or r in NEUTRAL:
        return False
    rw = words(m["recv_eng"])
    if not rw or not all(w in FW_EN for w in rw):
        return False
    if h not in FUNC_NUMS:
        return False
    return any(not own(m["hold_num"], w, lex, ren) for w in words(m["hold_after"]))


def cause(w, recv_num, lexrow):
    """Why the build's dictionary words for the receiver's bare number hold w: a KJV rendering, 'i.e.', prose."""
    sid, kjv, sdef = lexrow.get(base(recv_num), ("", "", ""))
    kw = set(re.sub(r"[^\w\s]", " ", kjv or "").lower().split())
    if w in kw:
        return L_KJV
    prose = sdef or ""
    if w == "i" and not any(re.sub(r"[^\w]", "", t).lower() == "i"
                            for t in re.sub(r"\bi\.\s*e\.", " ", prose, flags=re.I).split()):
        return L_IE
    return L_PROSE


def fmt(x):
    return "\\N" if x is None else str(x).replace("\t", " ").replace("\n", " ")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(DB))
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    bad = 0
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
        for i, p, eng, st in conn.execute("SELECT verse_id, position, english, strongs FROM words"):
            live[i][p] = (eng, st or "")
        lex = BW.load_lexicon(conn)
        lexrow = {}
        for st, kd, sd in conn.execute("SELECT strongs, kjv_def, strongs_def FROM lexicon"):
            lexrow[st.lstrip("GH").split(".")[0]] = (st, kd, sd)       # the same row load_lexicon keeps
    finally:
        conn.close()
    os.makedirs(args.out, exist_ok=True)

    rahlfs, tagnt = BW._pronoun_sources()
    ren, names = BW.build_attestation_map(), BW.load_name_roster()
    app = BW.AppTransplant(BW.abp_source_texts())
    tr = Trace()
    BW._split_compounds = tr
    used = {}                     # verse name -> "feed" | "old"
    moves = []
    nverse = 0
    try:
        for ab, c, vs, raw in BW.iter_verses(*BW._abp_sources()):
            key = (ab, c, vs)
            name = f"{ab} {c}:{vs}"
            nverse += 1
            tr.moves.clear()
            tr.label = "old"
            wds, corrs = BW._pronoun_corrections(ab, c, vs, raw, rahlfs, tagnt, [])
            old_rows = BW.build_verse_words(wds, [], lex, ren=ren, article_refusals=[], names=names, pn_star_refusals=[])
            tr.label = "feed"
            app.apply(key, raw, corrs, old_rows, [], lex, ren=ren, names=names)
            src = "feed" if app.verdict.get(key) == "" else "old"
            used[name] = src
            for m in tr.moves[src]:
                m.update(verse=name, key=key, build=src)
                moves.append(m)
    finally:
        BW._split_compounds = tr.real
    print(f"the build re-run: {nverse:,} verses; Rahlfs {'on' if rahlfs else 'OFF'}, TAGNT {'on' if tagnt else 'OFF'}, "
          f"attestation map + names on, live lexicon, app step on (composed {sum(1 for x in used.values() if x == 'feed'):,}"
          f" verses, old English kept {sum(1 for x in used.values() if x == 'old'):,}), BibleHub off")

    rows_bad, tally = [], Counter()
    for m in moves:
        b = is_bad(m, lex, ren)
        lv = live.get(vid.get(m["key"]), {})
        lr, lh = lv.get(m["recv_pos"]), lv.get(m["hold_pos"])
        same = (lr is not None and lh is not None and base(lr[1]) and fam(base(lr[1])) == fam(base(m["recv_num"]))
                and fam(base(lh[1])) == fam(base(m["hold_num"])) and words(lr[0]) == words(m["recv_eng"])
                and words(lh[0]) == words(m["hold_after"]))
        m["live_same"] = same
        m["live_recv"], m["live_hold"] = lr, lh
        tally[("BAD" if b else "ok", "live has this cut" if same else "live differs")] += 1
        if b:
            rows_bad.append(m)
    print(f"=== moves made by _split_compounds in the build live used: {len(moves):,} ===")
    for k in sorted(tally):
        print(f"  {k[0]:4} {k[1]:18} {tally[k]:>6,}")
    print(f"=== BAD moves: {len(rows_bad):,} in {len({m['verse'] for m in rows_bad}):,} verses; live has this cut "
          f"{sum(1 for m in rows_bad if m['live_same']):,} ===")

    causes, lexsrc = Counter(), Counter()
    with open(os.path.join(args.out, "moves_bad.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("verse\tbuild\treceiver_pos\treceiver_num\treceived\tholder_pos\tholder_num\tholder_before\t"
                "holder_after\tlive_has_this_cut\tlive_receiver\tlive_holder\tmatched_by\tlexicon_row\n")
        for m in rows_bad:
            by = "; ".join(f"{w}: {cause(w, m['recv_num'], lexrow)}" for w in words(m["recv_eng"]))
            for w in words(m["recv_eng"]):
                causes[cause(w, m["recv_num"], lexrow)] += 1
            lid = lexrow.get(base(m["recv_num"]), ("",))[0]
            lexsrc["Hebrew row" if lid.startswith("H") else "Greek row" if lid.startswith("G") else "no row"] += 1
            m["by"], m["lid"] = by, lid
            f.write("\t".join(fmt(x) for x in (
                m["verse"], m["build"], m["recv_pos"], m["recv_num"], m["recv_eng"], m["hold_pos"], m["hold_num"],
                m["hold_before"], m["hold_after"], "yes" if m["live_same"] else "no",
                m["live_recv"] and f"{m['live_recv'][0]!r} G{m['live_recv'][1]}",
                m["live_hold"] and f"{m['live_hold'][0]!r} G{m['live_hold'][1]}", by, lid)) + "\n")
    with open(os.path.join(args.out, "counts.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("judged\tlive\tmoves\n")
        for (j, l), n in sorted(tally.items()):
            f.write(f"{j}\t{l}\t{n}\n")
    print("each received word, why the build's dictionary held it: " + ", ".join(f"{k} {n:,}" for k, n in causes.most_common()))
    print("the lexicon row the build used for the receiver's bare number: " + ", ".join(f"{k} {n:,}" for k, n in lexsrc.most_common()))
    print("by the received words: " + ", ".join(f"{k} {n}" for k, n in Counter(
        " ".join(words(m["recv_eng"])) for m in rows_bad).most_common(20)))
    print("by the holder's number: " + ", ".join(f"G{k} {n}" for k, n in Counter(
        base(m["hold_num"]) for m in rows_bad).most_common(15)))
    print("by testament: " + ", ".join(f"{k} {n}" for k, n in Counter(
        "NT" if m["key"][0] in NT else "OT" for m in rows_bad).most_common()))
    lim = 400
    print(f"every BAD move{'' if len(rows_bad) <= lim else f' (first {lim}; all in moves_bad.tsv)'} "
          "(verse [build] holder -> receiver | live | matched by | lexicon row):")
    for m in rows_bad[:lim]:
        print(f"  {m['verse']} [{m['build']}] @{m['hold_pos']} G{m['hold_num']} {m['hold_after']!r} -> @{m['recv_pos']} "
              f"G{m['recv_num']} {m['recv_eng']!r} | live {'same' if m['live_same'] else 'DIFFERS'} | {m['by']} | {m['lid']}")

    got = {(m["verse"], base(m["recv_num"])) for m in rows_bad}
    miss = sorted(POSITIVES - got)
    print(f"control, the 21 positives are BAD moves: {'PASS' if not miss else 'FAILED, missing ' + str(miss)}")
    bad += bool(miss)
    nb = sorted({v for v, ph in NEG_PHRASE for m in rows_bad if m["verse"] == v and words(m["hold_before"]) == words(ph)}
                | {v for v, n in NEG_NUM for m in rows_bad
                   if m["verse"] == v and n in (base(m["recv_num"]), base(m["hold_num"]))})
    print(f"control, the 8 negatives are not BAD moves: {'PASS' if not nb else 'FAILED: ' + str(nb)}")
    bad += bool(nb)
    for nm in ("moves_bad.tsv", "counts.tsv"):
        p = os.path.join(args.out, nm)
        with open(p, encoding="utf-8") as fh:
            n = sum(1 for _ in fh) - 1
        print(f"file: {p} ({n} lines + header) sha256 {sha(p)}")
    print(f"SPLIT MOVES READ CONTROLS: {'PASS' if not bad else 'FAILED - do not trust the read'}")
    return 2 if bad else 0


NT = frozenset({"Mat", "Mar", "Luk", "Joh", "Act", "Rom", "1Co", "2Co", "Gal", "Eph", "Php", "Col", "1Th", "2Th",
                "1Ti", "2Ti", "Tit", "Phm", "Heb", "Jas", "1Pe", "2Pe", "1Jn", "2Jn", "3Jn", "Jud", "Rev"})

if __name__ == "__main__":
    sys.exit(main())
