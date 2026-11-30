#!/usr/bin/env python3
"""Read-only: the full count behind the Mat 25:21 find (DESIGN 9.300 (b)). How live cut every SOURCE POOL.

A source pool (abp_texts, the build's own tokeniser classify_split_pairs.tokens): one source tag whose
English has 2+ words (its pieces, if the tokeniser cuts it, stay one group), followed by one or more tags
with NO English and a real number. ABP prints the phrase once for all of them ("I will place you;G1473 G2525").
For each pool, live's rows at the same positions are matched to the pool's numbers (order inside the pool
free; the pronoun family counts as one number, the build retags it; G* matches any row). Then:
  NOT LINED UP  live's numbers there are not the pool's (a correction blanked one, positions moved, ...)
  WHOLE         every blank tag's row is still blank on live (the phrase stays where the source put it)
  CUT, CLEAN    a blank tag's row now has English, and no function-number row holds a content word
  CUT, BAD      a function-number row (pronoun, article, particle, preposition, conjunction, negative)
                holds a content word AND a content-number row holds only function words ('I' on καθίστημι,
                'will place you' on σέ) - the Mat 25:21 shape and its sibling (1Ki 21:29, on οὐ)
  CUT, OTHER    one of those two halves only; counted and listed in a file, not judged here
Known positives (must be BAD): the 20 + 1 of DESIGN 9.300. Known negatives (must not be BAD): Hag 1:4,
1Co 10:22 (their εἰμί carries its own English in the source).

For every BAD pool it READS where the cut came from: (1) the app edition's feed slot(s) for those numbers
(one slot holding the whole phrase = the app edition did not cut it); (2) the build re-run on that verse
from the OLD English with live's own lexicon, Rahlfs/TAGNT pronoun retag, attestation map and name roster
(BibleHub off: it sets greek_pos / italics only) - does the build's own pass produce live's cut?; (3) for
each word on the stranded content row: is it in the build's dictionary words for that number
(load_lexicon), and for 'i': only from Strong's 'i.e.'? And the 9 held G1473 lines (DESIGN 9.292 (3)):
which pool, which class, or not a pool.

  python3 -u scripts/read_pool_cuts_20261130.py --out DIR [--db PATH]

Opens the database read-only (mode=ro). Writes only counts.tsv, bad.tsv, other.tsv, held9.tsv in --out.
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
from classify_split_pairs import source_verses, tokens  # noqa: E402
import build_words_from_abp as BW  # noqa: E402

DB = ROOT / "bible.db"
ND = ROOT / "docs" / "handoffs" / "drafts" / "SPLIT_DOUBLES" / "not_detected_20261125.tsv"
ND_SHA = "0b7fd02e04ef8b0358fb0c0941425a49a0df4b419e3337523449ddef477dbdcb"   # DESIGN 9.280
WORDS_N, VERSES_N, SURFACE_N, ACTIVE_N = 626309, 31237, 394382, 1826          # DESIGN 9.297-9.300
# DESIGN 9.300: the 20 of the Mat 25:21 shape + the 1Ki 21:29 sibling (verse, the stranded row's number)
POSITIVES = {("Exo 2:10", "337"), ("1Ch 28:2", "1096"), ("Job 29:22", "2980"), ("Psa 25:5", "5278"),
             ("Psa 119:35", "2309"), ("Eze 16:15", "1096"), ("Dan 10:13", "2641"), ("1Co 14:6", "2980"),
             ("2Co 12:16", "2983"), ("Act 24:16", "778"), ("Act 25:10", "1163"), ("Gal 2:11", "436"),
             ("Joh 10:16", "1163"), ("Joh 18:39", "630"), ("Joh 21:22", "2309"), ("Joh 21:23", "2309"),
             ("Luk 12:22", "3004"), ("Mar 14:31", "1163"), ("Mat 25:21", "2525"), ("Mat 25:23", "2525"),
             ("1Ki 21:29", "1863")}
NEGATIVES = ("Hag 1:4", "1Co 10:22")     # their εἰμί row (1510) must never come out stranded

PRON_NUMS = frozenset({
    "1473", "4771", "846", "2249", "5210", "1438", "848", "4572", "1683",       # source family
    "1691", "1698", "1700", "3165", "3427", "3450", "1699",                     # ἐγώ obliques, ἐμός
    "4571", "4671", "4675", "4674", "2248", "2254", "2257", "2251",             # σύ, ἡμεῖς obliques
    "5209", "5213", "5216", "5212",                                             # ὑμεῖς obliques
})
FUNC_NUMS = frozenset(BW.FUNCTION_TAGS) | PRON_NUMS | frozenset({"3588", "3748", "3780", "3361", "3364",
                                                                  "5037", "3303", "1211", "2228"})
NEUTRAL = frozenset({"1510"})       # εἰμί: its own English is function words ('is', 'were')
PRON_WORDS = frozenset({
    "i", "me", "my", "mine", "myself", "you", "your", "yours", "yourself", "yourselves", "thou", "thee",
    "thy", "thine", "ye", "he", "him", "his", "himself", "she", "her", "hers", "herself", "it", "its",
    "itself", "we", "us", "our", "ours", "ourselves", "they", "them", "their", "theirs", "themselves",
})
FW_EN = frozenset(BW.SCAFFOLD_WORDS) | PRON_WORDS | frozenset({
    "the", "a", "an", "of", "to", "for", "in", "with", "by", "from", "at", "on", "into", "unto", "upon",
    "over", "under", "through", "than", "as", "o", "no", "nor", "or", "if", "because", "lest", "yet",
    "even", "also", "this", "these", "those", "who", "which", "what", "whom", "whose", "same", "being",
})
_NORM = re.compile(r"[^\w]")


class Stop(Exception):
    pass


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def base(st):
    return (st or "").split(".")[0]


def words(eng):
    return [n for n in (_NORM.sub("", w).lower() for w in (eng or "").split()) if n]


def func_only(eng):
    w = words(eng)
    return bool(w) and all(x in FW_EN for x in w)


def has_content(eng):
    return any(x not in FW_EN for x in words(eng))


def ref3(v):
    book, cv = v.split(" ")
    ch, vs = cv.split(":")
    return book, int(ch), int(vs)


def pools(toks):
    """-> [(holders, members)] index lists into toks. holders = one tag's tokens (one chunk) carrying 2+
    English words; members = the tags right after it with no English and a real number."""
    out, i = [], 0
    while i < len(toks):
        if not toks[i][0]:
            i += 1
            continue
        k = i
        while k + 1 < len(toks) and toks[k + 1][2] == toks[i][2] and toks[k + 1][0]:
            k += 1
        hold = list(range(i, k + 1))
        m = k + 1
        mem = []
        while m < len(toks) and not toks[m][0] and toks[m][1] not in ("", None):
            mem.append(m)
            m += 1
        if mem and len(words(" ".join(toks[h][0] for h in hold))) >= 2:
            out.append((hold, mem))
        i = k + 1
    return out


def num_match(src, live):
    if src == "*":
        return bool(live)
    if base(src) in PRON_NUMS and base(live) in PRON_NUMS:
        return True
    return src == live


def match(span_src, live_rows):
    """span_src [(tok index, number)], live_rows [(position, row)] -> {tok index: position} or None.
    Exact numbers first, G* last, each live row used once."""
    left = dict(live_rows)
    got = {}
    for t, n in sorted(span_src, key=lambda x: x[1] == "*"):
        p = next((p for p, r in sorted(left.items()) if num_match(n, r[2] or "")), None)
        if p is None:
            return None
        got[t] = p
        del left[p]
    return got


def classify(toks, hold, mem, vrows):
    span = hold + mem
    if any(t not in vrows for t in span):
        return "NOT LINED UP", None
    m = match([(t, toks[t][1]) for t in span], [(t, vrows[t]) for t in span])
    if m is None:
        return "NOT LINED UP", None
    mem_rows = [m[t] for t in mem]
    if all(not (vrows[p][0] or "").strip() for p in mem_rows):
        return "WHOLE", m
    rows = [vrows[m[t]] for t in span]
    inverted = any(base(r[2]) in FUNC_NUMS and has_content(r[0]) for r in rows)
    stranded = any(r[2] and r[2] != "*" and base(r[2]) not in FUNC_NUMS and base(r[2]) not in NEUTRAL
                   and func_only(r[0]) for r in rows)
    if inverted and stranded:
        return "CUT, BAD", m
    if inverted or stranded:
        return "CUT, OTHER", m
    return "CUT, CLEAN", m


def holder_kind(toks, hold):
    b = base(toks[hold[0]][1])
    return ("pronoun" if b in PRON_NUMS else "article" if b == "3588"
            else "function" if b in FUNC_NUMS else "content")


def lex_note(lex_text, lex, num, eng):
    """For each word of a stranded row: is it in the build's dictionary words for num; 'i' via 'i.e.'?"""
    out = []
    b = base(num)
    text = lex_text.get(b, "")
    own_i = any(_NORM.sub("", t).lower() == "i" for t in re.sub(r"\bi\.\s*e\.", " ", text, flags=re.I).split())
    for w in words(eng):
        if w not in lex.get(b, set()):
            out.append(f"{w}: not in its dictionary words")
        elif w == "i":
            out.append("i: only from Strong's 'i.e.'" if not own_i else "i: in its own definition")
        else:
            out.append(f"{w}: in its dictionary words")
    return "; ".join(out)


def feed_note(feed, key, nums):
    """The app edition's slots in this verse whose numbers touch the pool's."""
    want = {base(n) for n in nums if n != "*"}
    hits, whole = [], False
    for s in feed.get(key, []):
        sn = {base(x) for x in s["strongs"].split("-") if x}
        if sn & want:
            hits.append(f"slot {s['slot_index']} {s['strongs']} {s['english']!r}")
            whole = whole or want <= sn
    return ("one slot holds the whole phrase" if whole else "no one slot holds it" if hits
            else "no feed slot for these numbers"), " | ".join(hits)


def fmt(x):
    return "\\N" if x is None else str(x).replace("\t", " ").replace("\n", " ")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(DB))
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    bad = 0
    try:
        if sha(ND) != ND_SHA:
            raise Stop(f"{ND.name} is not the pinned file")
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
            rows = defaultdict(dict)
            for i, p, eng, st in conn.execute("SELECT verse_id, position, english, strongs FROM words"):
                rows[i][p] = (eng, None, st or "")
            lex = BW.load_lexicon(conn)
            lex_text = {}
            for st, kd, sd in conn.execute("SELECT strongs, kjv_def, strongs_def FROM lexicon"):
                lex_text[st.lstrip("GH").split(".")[0]] = " ".join(filter(None, [kd, sd]))
        finally:
            conn.close()
    except Stop as e:
        print(f"POOL CUTS READ: STOP - {e}")
        return 1

    os.makedirs(args.out, exist_ok=True)
    src = source_verses()
    import abp_app_feed as F
    feed = defaultdict(list)
    for sl in F.read_slots():
        feed[(sl["abbrev"], sl["chapter"], sl["verse"])].append(sl)
    print(f"sources: abp_texts {len(src):,} verses; app feed {sum(len(x) for x in feed.values()):,} slots (pinned, "
          f"read through abp_app_feed.read_slots)")

    results = []          # (verse, hold, mem, class, mapping, toks)
    counts = Counter()
    no_verse = 0
    for name, text in src.items():
        key = ref3(name)
        if key not in vid:
            no_verse += 1
            continue
        toks = tokens(text)
        vrows = rows[vid[key]]
        for hold, mem in pools(toks):
            cls, m = classify(toks, hold, mem, vrows)
            counts[(cls, holder_kind(toks, hold))] += 1
            results.append((name, hold, mem, cls, m, toks, vrows))
    total = len(results)
    print(f"=== source pools: {total:,} (abp_texts verses not on live: {no_verse}) ===")
    by_cls = Counter()
    for (c, k), n in counts.items():
        by_cls[c] += n
    for c in ("WHOLE", "CUT, CLEAN", "CUT, OTHER", "CUT, BAD", "NOT LINED UP"):
        print(f"  {c:13} {by_cls[c]:>7,}   by the phrase's tag: " + ", ".join(
            f"{k} {counts[(c, k)]:,}" for k in ("pronoun", "article", "function", "content") if counts[(c, k)]))
    assert sum(by_cls.values()) == total

    bad_rows = [r for r in results if r[3] == "CUT, BAD"]
    other_rows = [r for r in results if r[3] == "CUT, OTHER"]

    # --- where each bad cut came from ---
    need = sorted({ref3(r[0]) for r in bad_rows})
    rahlfs, tagnt = BW._pronoun_sources()
    try:
        ren, names, rn = BW.build_attestation_map(), BW.load_name_roster(), "on"
    except Exception as e:      # noqa: BLE001 - printed, the re-run is then a weaker witness
        ren, names, rn = None, None, f"OFF ({type(e).__name__})"
    rebuilt = {}
    for ab, c, vs, raw in BW.iter_verses(*BW._abp_sources()):
        if (ab, c, vs) in need:
            wds, _corrs = BW._pronoun_corrections(ab, c, vs, raw, rahlfs, tagnt, [])
            rebuilt[(ab, c, vs)] = {r[0]: r for r in BW.build_verse_words(
                wds, [], lex, ren=ren, article_refusals=[], names=names, pn_star_refusals=[])}
    print(f"the build re-run on the {len(need)} bad-cut verses: old English, live lexicon, Rahlfs "
          f"{'on' if rahlfs else 'OFF'}, TAGNT {'on' if tagnt else 'OFF'}, attestation map + names {rn}, BibleHub off")

    cause = Counter()
    with open(os.path.join(args.out, "bad.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("verse\tsource_phrase\tsource_numbers\tlive_rows\tholder_kind\tstranded_rows\trebuilt_same\t"
                "feed\tfeed_slots\tdictionary\n")
        lines = []
        for name, hold, mem, cls, m, toks, vrows in bad_rows:
            key = ref3(name)
            span = hold + mem
            phrase = " ".join(toks[h][0] for h in hold)
            nums = [toks[t][1] for t in span]
            pos = sorted(m[t] for t in span)
            live = " | ".join(f"@{p} {vrows[p][0]!r} G{vrows[p][2]}" for p in pos)
            rb = rebuilt.get(key, {})
            fk, fs = feed_note(feed, key, nums)
            strand = [(p, vrows[p]) for p in pos if vrows[p][2] and base(vrows[p][2]) not in FUNC_NUMS
                      and base(vrows[p][2]) not in NEUTRAL and func_only(vrows[p][0])]
            # the same CUT: the re-run's row at each position has the same number, English on the same
            # rows, and the stranded rows' words equal (punctuation and the feed's wording aside)
            same = all(p in rb and num_match(vrows[p][2], rb[p][3] or "")
                       and bool(words(rb[p][1])) == bool(words(vrows[p][0])) for p in pos) and \
                all(words(rb[p][1]) == words(r[0]) for p, r in strand)
            dic = " || ".join(f"G{r[2]} {lex_note(lex_text, lex, r[2], r[0])}" for _p, r in strand)
            st = " ; ".join(f"@{p} {r[0]!r} G{r[2]}" for p, r in strand)
            cause[("rebuilt the same" if same else "rebuilt differently", fk,
                   "i.e." if "only from Strong's 'i.e.'" in dic else "other dictionary word" if "in its dictionary words" in dic
                   else "not in its dictionary words")] += 1
            f.write("\t".join(fmt(x) for x in (name, phrase, " ".join("G" + n for n in nums), live, holder_kind(toks, hold),
                                                st, "yes" if same else "no", fk, fs, dic)) + "\n")
            lines.append(f"  {name} src {phrase!r} {' '.join('G' + n for n in nums)} -> {live} | rebuilt "
                         f"{'same' if same else 'DIFFERENT'} | feed: {fk} | {dic}")
    with open(os.path.join(args.out, "other.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("verse\tsource_phrase\tsource_numbers\tlive_rows\tholder_kind\n")
        for name, hold, mem, cls, m, toks, vrows in other_rows:
            pos = sorted(m[t] for t in hold + mem)
            f.write("\t".join(fmt(x) for x in (name, " ".join(toks[h][0] for h in hold),
                                                " ".join("G" + toks[t][1] for t in hold + mem),
                                                " | ".join(f"@{p} {vrows[p][0]!r} G{vrows[p][2]}" for p in pos),
                                                holder_kind(toks, hold))) + "\n")
    with open(os.path.join(args.out, "counts.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("class\tholder_kind\tpools\n")
        for (c, k), n in sorted(counts.items()):
            f.write(f"{c}\t{k}\t{n}\n")

    print(f"=== CUT, BAD: {len(bad_rows):,} pools in {len({r[0] for r in bad_rows}):,} verses ===")
    print("where they came from (re-run of the build | the app edition's slot | the stranded word in the dictionary):")
    for k, n in cause.most_common():
        print(f"  {n:>5}  {k[0]} | {k[1]} | {k[2]}")
    print("by the phrase's tag: " + ", ".join(f"{k} {n}" for k, n in Counter(
        holder_kind(r[5], r[1]) for r in bad_rows).most_common()))
    if len(lines) <= 400:
        print("every bad cut (verse, source phrase and numbers -> live rows | re-run | feed | dictionary):")
        for ln in lines:
            print(ln)
    else:
        print(f"the bad cuts are {len(lines):,}: listed in full in bad.tsv only; the first 40 here:")
        for ln in lines[:40]:
            print(ln)
    print(f"=== CUT, OTHER: {len(other_rows):,} pools (listed in other.tsv; 30 here) ===")
    for name, hold, mem, cls, m, toks, vrows in other_rows[:30]:
        pos = sorted(m[t] for t in hold + mem)
        print(f"  {name} src {' '.join(toks[h][0] for h in hold)!r} -> "
              + " | ".join(f"@{p} {vrows[p][0]!r} G{vrows[p][2]}" for p in pos))

    # --- the 9 held G1473 lines ---
    print("=== the 9 held G1473 lines (DESIGN 9.292 (3)) ===")
    import csv
    by_start = defaultdict(list)
    for r in results:
        by_start[r[0]].append(r)
    with open(ND, encoding="utf-8", newline="") as fh, \
            open(os.path.join(args.out, "held9.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("verse\tsource_position\tpieces\tclass\tlive_rows\n")
        n9 = 0
        for r in csv.DictReader(fh, delimiter="\t", quoting=csv.QUOTE_NONE):
            if base(r["strongs"]) != "1473":
                continue
            n9 += 1
            p = int(r["source_position"])
            in_src = [hm for hm in pools(tokens(src[r["verse"]])) if p in hm[0]] if r["verse"] in src else []
            hit = [x for x in by_start.get(r["verse"], []) if p in x[1]]
            if in_src and not hit:
                live, desc = "", "a pool in the source, but its verse is not on live"
            elif hit:
                name, hold, mem, cls, m, toks, vrows = hit[0]
                live = " | ".join(f"@{q} {vrows[q][0]!r} G{vrows[q][2]}" for q in sorted(m[t] for t in hold + mem)) if m else ""
                desc = f"{cls}; source pool {' '.join(toks[h][0] for h in hold)!r} " \
                       f"{' '.join('G' + toks[t][1] for t in hold + mem)}"
            else:
                live = ""
                desc = "not a pool (no blank tag right after the phrase)"
            print(f"  {r['verse']} @{p} {r['pieces']!r}: {desc}" + (f" -> {live}" if live else ""))
            f.write("\t".join(fmt(x) for x in (r["verse"], p, r["pieces"], desc, live)) + "\n")
    if n9 != 9:
        print(f"  the file has {n9} G1473 lines, not 9 - FAILED")
        bad += 1

    # --- controls ---
    got = set()
    for name, hold, mem, cls, m, toks, vrows in bad_rows:
        for t in hold + mem:
            r = vrows[m[t]]
            if r[2] and base(r[2]) not in FUNC_NUMS and func_only(r[0]):
                got.add((name, base(r[2])))
    miss = sorted(POSITIVES - got)
    print(f"control, the 21 known positives all CUT, BAD: {'PASS' if not miss else 'FAILED, missing ' + str(miss)}")
    bad += bool(miss)
    neg = sorted(n for n in NEGATIVES if (n, "1510") in got)
    print(f"control, Hag 1:4 and 1Co 10:22 not CUT, BAD: {'PASS' if not neg else 'FAILED: ' + str(neg)}")
    bad += bool(neg)
    for name in ("counts.tsv", "bad.tsv", "other.tsv", "held9.tsv"):
        pth = os.path.join(args.out, name)
        with open(pth, encoding="utf-8") as fh:
            n = sum(1 for _ in fh) - 1
        print(f"file: {pth} ({n} lines + header) sha256 {sha(pth)}")
    print(f"POOL CUTS READ CONTROLS: {'PASS' if not bad else 'FAILED - do not trust the read'}")
    return 2 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
