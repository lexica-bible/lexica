#!/usr/bin/env python3
"""Read-only: Mat 25:21 / 25:23, where the English piece 'I' sits on καθίστημι (G2525) and the rest of the
phrase ('will place you') on σέ, and every other word on live with that same shape (the ruling chat's find,
2026-11-30).

The ABP source prints the phrase once, with both numbers after it:  "I will place you;G1473 G2525"
(the build's tokeniser gives the whole phrase to G1473 and leaves G2525 blank). Live now shows the phrase
cut in two across the two rows, the verb's row holding only the pronoun word. This is not a split word
(one source tag cut into 2+ rows with one number): each row carries a different number, so neither the
split detector nor the not-detected list could see it.

Part 1 - the two verses on live, every row: english, english_head, strongs, strongs_base, the lexicon
headword, greek_pos, bracket_id, italic, italic_words, the printed form and its spelling, and every
active correction on that (verse, position); then the verse's source tags from abp_texts.
Part 2 - the shape, counted on every row of live:
  A  a row whose English is one pronoun word alone (I / you / he / me / him / ...; punctuation ignored)
     while its own number is not a personal pronoun, not the article and not a demonstrative/relative
     that is rendered 'he' / 'who' on its own (the EXCLUDED set below)
  B  an A row with a neighbouring row (position +1 or -1) whose number IS a personal pronoun and whose
     English has two or more words, at least one of them not a pronoun word (= the Mat 25:21 shape)
  For every B row the source verse is read: does the A row's number stand in the source with NO English
  right after a pronoun tag that carries the phrase ("pooled after a pronoun")?
Control (must fire): Mat 25:21 and Mat 25:23 G2525 are B rows. Live figures as last read are printed.

  python3 -u scripts/read_stray_pronoun_20261130.py --out DIR [--db PATH]

Opens the database read-only (mode=ro). Writes only verses.tsv, shape_a.tsv, shape_b.tsv in --out.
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
from classify_split_pairs import PRONOUN_FAMILY, source_verses, tokens  # noqa: E402

DB = ROOT / "bible.db"
# Live as last read (DESIGN 9.297-9.299): the 198 write changed cells, not row counts.
WORDS_N, VERSES_N, SURFACE_N, ACTIVE_N = 626309, 31237, 394382, 1826
VERSES = ("Mat 25:21", "Mat 25:23")
CONTROL = {("Mat", 25, 21, "2525"), ("Mat", 25, 23, "2525")}

# English pronoun words (= build_words_from_abp._ENGLISH_PRONOUN_WORDS, less 'same').
PRON_WORDS = frozenset({
    "i", "me", "my", "mine", "myself",
    "you", "your", "yours", "yourself", "yourselves", "thou", "thee", "thy", "thine", "ye",
    "he", "him", "his", "himself", "she", "her", "hers", "herself", "it", "its", "itself",
    "we", "us", "our", "ours", "ourselves", "they", "them", "their", "theirs", "themselves",
})
# Personal / reflexive / possessive pronoun numbers, source layer and live layer (after the build's
# G1473 -> oblique retag): the source family plus every oblique number the retag and ABP use.
PRON_NUMS = frozenset(PRONOUN_FAMILY) | frozenset({
    "1691", "1698", "1700", "3165", "3427", "3450", "1699",            # ἐγώ obliques, ἐμός
    "4571", "4671", "4675", "4674",                                    # σύ obliques, σός
    "2248", "2254", "2257", "2251",                                    # ἡμεῖς obliques, ἡμέτερος
    "5209", "5213", "5216", "5212",                                    # ὑμεῖς obliques, ὑμέτερος
})
# Numbers whose own English is a lone pronoun word by right: the article, οὗτος, ἐκεῖνος, ὅς, ὅστις.
EXCLUDED = frozenset({"3588", "3778", "1565", "3739", "3748"})
_NORM = re.compile(r"[^\w]")


class Stop(Exception):
    pass


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def norm_words(eng):
    return [n for n in (_NORM.sub("", w).lower() for w in (eng or "").split()) if n]


def base(st):
    return (st or "").split(".")[0]


def is_a(eng, st):
    """A: the English is one pronoun word alone, on a row whose number is not a pronoun / excluded."""
    n = norm_words(eng)
    b = base(st)
    return len(n) == 1 and n[0] in PRON_WORDS and b not in ("", "*") and b not in PRON_NUMS and b not in EXCLUDED


def is_b_neighbour(eng, st):
    """The neighbour of a B row: a pronoun number carrying 2+ words, at least one not a pronoun word."""
    n = norm_words(eng)
    return base(st) in PRON_NUMS and len(n) >= 2 and any(w not in PRON_WORDS for w in n)


def source_kind(toks, st):
    """How the A row's number stands in the source verse."""
    hits = [i for i, t in enumerate(toks) if t[1] == st]
    if not hits:
        return "number not in the source verse"
    for i in hits:
        if toks[i][0]:
            continue
        j = i - 1
        while j >= 0 and not toks[j][0]:
            j -= 1
        if j >= 0 and toks[j][1] in PRON_NUMS:
            return "pooled after a pronoun"
        return "pooled after another word"
    return "own English in the source"


def ref3(v):
    book, cv = v.split(" ")
    ch, vs = cv.split(":")
    return book, int(ch), int(vs)


def read(conn):
    vref = {}
    for i, b, c, v in conn.execute("SELECT id, book, chapter, verse FROM verses"):
        vref[i] = (b, c, v)
    rows = defaultdict(dict)
    for vid, p, eng, head, st, sb, gp, bid, it, iw in conn.execute(
            "SELECT verse_id, position, english, english_head, strongs, strongs_base, greek_pos, bracket_id,"
            " italic, italic_words FROM words"):
        if p in rows[vid]:
            raise Stop(f"words ({vid}, {p}): two rows")
        rows[vid][p] = (eng, head, st, sb, gp, bid, it, iw)
    lemma = dict(conn.execute("SELECT strongs_g, lemma FROM lexicon WHERE strongs_g IS NOT NULL"))
    return vref, rows, lemma


def fmt(x):
    return "\\N" if x is None else str(x).replace("\t", " ").replace("\n", " ")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(DB))
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    bad = 0
    try:
        conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
        try:
            mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
            w, v, s = (conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("words", "verses", "abp_surface"))
            a = conn.execute("SELECT count(*) FROM abp_corrections WHERE status='active' AND applied_at='ingest'").fetchone()[0]
            ok = (w, v, s, a) == (WORDS_N, VERSES_N, SURFACE_N, ACTIVE_N)
            bad += not ok
            print(f"live (opened read-only): journal {mode}; words {w:,}; verses {v:,}; abp_surface {s:,}; active corrections "
                  f"{a:,} - {'as last read' if ok else 'NOT as last read (626,309 / 31,237 / 394,382 / 1,826)'}")
            vref, rows, lemma = read(conn)
            by_ref = {r: i for i, r in vref.items()}
            want = [by_ref.get(ref3(x)) for x in VERSES]
            if None in want:
                raise Stop(f"verse not on live: {[x for x, i in zip(VERSES, want) if i is None]}")
            surf, corr = {}, defaultdict(list)
            q = ",".join("?" * len(want))
            for vid, p, f, t in conn.execute(f"SELECT verse_id, position, form, translit FROM abp_surface WHERE verse_id IN ({q})", want):
                surf[(vid, p)] = (f, t)
            for b, c, vs, p, fld, led, cv in conn.execute(
                    "SELECT book, chapter, verse, position, field, ledger_ref, corrected_value FROM abp_corrections"
                    " WHERE status='active'"):
                corr[(b, int(c), int(vs), int(p))].append(f"{led}:{fld}={cv!r}")
        finally:
            conn.close()
    except Stop as e:
        print(f"STRAY PRONOUN READ: STOP - {e}")
        return 1

    src = source_verses()
    os.makedirs(args.out, exist_ok=True)

    # ---- part 1: the two verses ----
    print("=== part 1: the two verses on live, every row (position | english | strongs / strongs_base | lexicon headword"
          " | greek_pos | bracket | italic / italic_words | printed form / spelling | active corrections) ===")
    with open(os.path.join(args.out, "verses.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("verse\tposition\tenglish\tenglish_head\tstrongs\tstrongs_base\tlemma\tgreek_pos\tbracket_id\titalic\t"
                "italic_words\tform\ttranslit\tactive_corrections\n")
        for name, vid in zip(VERSES, want):
            key = ref3(name)
            print(f"--- {name} (verse id {vid}) ---")
            for p in sorted(rows[vid]):
                eng, head, st, sb, gp, bid, it, iw = rows[vid][p]
                fm, tr = surf.get((vid, p), (None, None))
                c = corr.get((*key, p), [])
                mark = "  <-- G2525" if base(st) == "2525" else ""
                print(f"  @{p:<3} {eng!r:28} {st!r}/{sb!r} {lemma.get(sb, '')!r} gpos {gp} br {bid} it {it}/{iw!r} "
                      f"form {fm!r}/{tr!r} corr {c}{mark}")
                f.write("\t".join(fmt(x) for x in (name, p, eng, head, st, sb, lemma.get(sb), gp, bid, it, iw, fm, tr,
                                                     " ; ".join(c))) + "\n")
            toks = tokens(src[name])
            print(f"  source (abp_texts, the build's tokeniser; index | english | number): "
                  + " | ".join(f"{i}:{t[0]!r}:G{t[1]}" for i, t in enumerate(toks)))

    # ---- part 2: the shape on all of live ----
    A, B = [], []
    for vid in sorted(rows):
        vr = rows[vid]
        for p in sorted(vr):
            eng, head, st, sb, gp, bid, it, iw = vr[p]
            if not is_a(eng, st):
                continue
            nb = [(q, vr[q]) for q in (p - 1, p + 1) if q in vr and is_b_neighbour(vr[q][0], vr[q][2])]
            A.append((vid, p))
            if nb:
                B.append((vid, p, nb))
    src_kind = {}
    for vid, p, _nb in B:
        b, c, vs = vref[vid]
        name = f"{b} {c}:{vs}"
        st = rows[vid][p][2]
        src_kind[(vid, p)] = source_kind(tokens(src[name]), st) if name in src else "verse not in abp_texts"

    with open(os.path.join(args.out, "shape_a.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("verse\tposition\tenglish\tstrongs\tstrongs_base\tlemma\tin_b\n")
        inb = {(v, p) for v, p, _ in B}
        for vid, p in A:
            b, c, vs = vref[vid]
            eng, head, st, sb, *_ = rows[vid][p]
            f.write("\t".join(fmt(x) for x in (f"{b} {c}:{vs}", p, eng, st, sb, lemma.get(sb), (vid, p) in inb)) + "\n")
    with open(os.path.join(args.out, "shape_b.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("verse\tposition\tenglish\tstrongs\tlemma\tneighbour_position\tneighbour_english\tneighbour_strongs\tsource\n")
        for vid, p, nb in B:
            b, c, vs = vref[vid]
            eng, head, st, sb, *_ = rows[vid][p]
            for q, r in nb:
                f.write("\t".join(fmt(x) for x in (f"{b} {c}:{vs}", p, eng, st, lemma.get(sb), q, r[0], r[2],
                                                     src_kind[(vid, p)])) + "\n")

    print("=== part 2: the shape on every row of live ===")
    print(f"A  rows whose English is one pronoun word alone on a non-pronoun number (article, οὗτος, ἐκεῖνος, ὅς, ὅστις "
          f"left out): {len(A):,}")
    print("   by the pronoun word: " + ", ".join(f"{k} {n}" for k, n in
                                               Counter(norm_words(rows[v][p][0])[0] for v, p in A).most_common()))
    print(f"B  of those, beside a pronoun-number row that carries other words too (the Mat 25:21 shape): {len(B):,} "
          f"rows in {len({v for v, _p, _n in B}):,} verses")
    print("   by how the number stands in the source: " + ", ".join(f"{k} {n}" for k, n in Counter(src_kind.values()).most_common()))
    print("   by the pronoun word: " + ", ".join(f"{k} {n}" for k, n in
                                               Counter(norm_words(rows[v][p][0])[0] for v, p, _ in B).most_common()))
    print("   by testament: " + ", ".join(f"{k} {n}" for k, n in Counter(
        "NT" if vref[v][0] in NT_BOOKS else "OT" for v, _p, _n in B).most_common()))
    print("every B row (verse @pos 'English' G-number headword | neighbour @pos 'English' G-number | source):")
    for vid, p, nb in B:
        b, c, vs = vref[vid]
        eng, head, st, sb, *_ = rows[vid][p]
        print(f"  {b} {c}:{vs} @{p} {eng!r} G{st} {lemma.get(sb, '')!r} | "
              + " ; ".join(f"@{q} {r[0]!r} G{r[2]}" for q, r in nb) + f" | {src_kind[(vid, p)]}")

    got = {(*vref[v], base(rows[v][p][2])) for v, p, _ in B}
    cok = CONTROL <= got
    bad += not cok
    print(f"control: Mat 25:21 and Mat 25:23 G2525 among the B rows - {'PASS' if cok else 'FAILED (the shape test does not fire on the known case)'}")
    for name in ("verses.tsv", "shape_a.tsv", "shape_b.tsv"):
        pth = os.path.join(args.out, name)
        with open(pth, encoding="utf-8") as fh:
            n = sum(1 for _ in fh) - 1
        print(f"file: {pth} ({n} lines + header) sha256 {sha(pth)}")
    print(f"STRAY PRONOUN READ CONTROLS: {'PASS' if not bad else 'FAILED - do not trust the read'}")
    return 2 if bad else 0


NT_BOOKS = frozenset({"Mat", "Mar", "Luk", "Joh", "Act", "Rom", "1Co", "2Co", "Gal", "Eph", "Php", "Col", "1Th", "2Th",
                      "1Ti", "2Ti", "Tit", "Phm", "Heb", "Jas", "1Pe", "2Pe", "1Jn", "2Jn", "3Jn", "Jud", "Rev"})

if __name__ == "__main__":
    sys.exit(main())
