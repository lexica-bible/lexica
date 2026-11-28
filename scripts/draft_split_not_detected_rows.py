#!/usr/bin/env python3
"""Local, read-only: draft the rows file for the 229 not-detected split words (DESIGN 9.292), from the live read
of 11/28 23:37Z (read_split_not_detected_20261128.py's rows.tsv + entries.tsv, scp'd to abp_helps/, sha-pinned).
Touches no database.

Same shape and keeper rule as the 506 (draft_split_double_rows.py, DESIGN 9.280 (1)-(2)); each Greek word keeps
its number on ONE row; every other row of the word loses strongs + strongs_base; the printed form goes with the
number (a row that loses its number loses its form; when the kept row has none, the form moves there).
The rule lines, as accepted in 9.280 (quoted from draft_split_double_rows.py):
  1  Drop pieces that are only helper words (scaffold: may, let, shall, will, I, they, ...), a translator
     connective (", no.", ", saying,", ", and", "that", "was of", "do."), or English the translator added with
     no Greek behind it.
  2  A prefixed verb keeps the piece that renders the root verb.
  2b A simple verb or adjective followed by a piece that only renders its manner, degree or a supplied object
     keeps the verb / adjective.
  3  A verb built on a noun or adjective keeps the piece carrying that stem.
  4  Where two pieces render one simple verb between them, the piece holding the head word the build would give
     the joined English decides.
  4n rule 4's head-word test used on a noun or particle (not a verb): listed separately so it can be ruled.
Every pick is written out below (KEEP), with its rule; nothing is left to an automatic pass. Where rule 1's
automatic reading (draft_split_double_rows.kind) settles a word on its own, the pick must agree with it.

HELD (not written), each its own item:
  - the 9 G1473 lines (DESIGN 9.292 (3));
  - 18 words where one whole piece is the English of the NEIGHBOURING Greek word, whose own tag is blank in the
    source (splitter polarity B, the shape the 506 held: Exo 33:3, Eze 28:3, Eze 36:14);
  - Rom 3:4: the same number's blank word sits just before, and the two pieces print different Greek;
  - 1Sa 2:22 G3588 'to | the': no rule line decides it;
  - Eze 13:6 and Job 5:1: the piece the rule keeps carries a faulty form (a misplaced accent; a no-break space
    the 10/25 fill was meant to turn into a plain space); keeping it would mean replacing a kept row's form,
    which is not the 506's change.

  python scripts/draft_split_not_detected_rows.py READ_DIR ROWS_OUT
"""
import csv
import hashlib
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from draft_split_double_rows import base, kind  # noqa: E402

READ_SHA = {"rows.tsv": "e96761597f9b23177c3f20e975756e443f5e4e7ab481a3c78a9cba80fd3c79ca",
            "entries.tsv": "6f43f5c041058babd8197d736f73f552d6bfc06def9e5fd3af225b0cbaf1700f"}   # as printed 11/28 23:37Z
NUL = "\\N"
CONTROL = ("2Sa 3:35", "4018.4")
PRONOUN = "1473"
RULE = {"1": "rule 1 (helper, connective or translator-added piece dropped)",
        "2": "rule 2 (prefixed verb: the root verb's piece)",
        "2b": "rule 2b (simple verb + a manner / supplied-object piece: the verb)",
        "3": "rule 3 (verb built on a noun / adjective: the stem's piece)",
        "4": "rule 4 (one verb over two pieces: the build's head word of the joined English)",
        "4n": "rule 4n (rule 4's head-word test on a noun / particle)"}

# (verse, first position) -> (live English of the kept piece, rule)
KEEP = {
    ("1Ch 24:6", 36): ("family", "4n"), ("1Ch 24:6", 44): ("family", "4n"), ("1Ki 1:1", 9): ("they put", "2"),
    ("1Ki 3:26", 35): ("not", "1"), ("1Ki 14:15", 41): ("to anger", "3"), ("1Ki 16:2", 22): ("into sin", "2"),
    ("1Ki 16:33", 12): ("to anger", "3"), ("1Ki 17:12", 4): ("lives", "1"), ("1Ki 18:10", 0): ("lives", "1"),
    ("1Ki 18:15", 3): ("lives", "1"), ("1Ki 21:26", 1): ("abhorrent", "4"), ("1Sa 14:27", 6): ("by an oath", "3"),
    ("1Sa 17:10", 19): ("we will fight", "2b"), ("1Sa 25:26", 7): ("lives", "1"), ("1Sa 30:11", 21): ("to drink", "3"),
    ("2Ch 4:12", 0): ("columns", "1"), ("2Ch 21:8", 11): ("reign", "3"), ("2Ch 23:15", 1): ("they placed", "2"),
    ("2Ch 24:22", 17): ("to death", "3"), ("2Ki 2:4", 20): ("lives", "1"), ("2Ki 2:6", 20): ("lives", "1"),
    ("2Ki 3:14", 3): ("lives", "1"), ("2Ki 4:30", 9): ("lives", "1"), ("2Ki 9:30", 9): ("with antimony", "3"),
    ("2Ki 11:16", 1): ("they put", "2"), ("2Ki 17:11", 22): ("to anger", "3"), ("2Sa 13:15", 4): ("hatred", "1"),
    ("2Sa 14:19", 21): ("lives", "1"), ("2Sa 14:25", 9): ("praiseworthy", "1"), ("2Sa 15:21", 10): ("lives", "1"),
    ("2Sa 19:13", 23): ("if", "1"), ("2Sa 19:15", 22): ("to pass over", "4"), ("2Sa 19:41", 24): ("to pass over", "4"),
    ("2Sa 23:15", 6): ("to drink", "3"), ("Amo 2:12", 2): ("to drink", "3"), ("Amo 3:4", 9): ("having", "1"),
    ("Amo 5:11", 3): ("with their fist", "3"), ("Dan 2:32", 4): ("gold", "1"), ("Dan 11:18", 12): ("to cease", "2"),
    ("Dan 11:44", 17): ("to devote", "3"), ("Deu 1:28", 7): ("to abstain", "4"), ("Deu 1:46", 6): ("as many", "4n"),
    ("Deu 12:18", 57): ("you should put", "2"), ("Deu 28:20", 16): ("you should put", "2"),
    ("Deu 32:26", 3): ("to cease", "4"), ("Ecc 5:6", 6): ("into sin", "2"), ("Ecc 7:7", 3): ("drives", "2"),
    ("Exo 5:21", 11): ("to be abhorred", "4"), ("Exo 8:2", 0): ("But if", "1"), ("Exo 12:30", 29): ("in", "1"),
    ("Exo 22:25", 15): ("place", "2"), ("Exo 22:30", 24): ("you shall give", "2"), ("Exo 28:39", 9): ("turban", "1"),
    ("Exo 32:20", 20): ("drink", "3"), ("Exo 35:31", 3): ("spirit", "4n"), ("Eze 9:11", 9): ("tied around", "4"),
    ("Eze 16:10", 9): ("tied", "2b"), ("Eze 16:33", 5): ("she gave", "2"), ("Eze 16:34", 20): ("your giving", "2"),
    ("Eze 21:29", 9): ("oracles", "3"), ("Eze 22:28", 9): ("oracles", "3"), ("Eze 23:15", 0): ("tied", "1"),
    ("Eze 23:26", 1): ("they shall strip", "2"), ("Eze 23:40", 20): ("with antimony", "3"), ("Eze 24:8", 1): ("ascend", "4"),
    ("Eze 26:8", 18): ("he will put", "2"), ("Eze 27:7", 10): ("to put", "2"), ("Eze 41:15", 30): ("porch", "4n"),
    ("Eze 43:8", 23): ("holding me", "2"), ("Gen 19:12", 15): ("any", "4n"), ("Gen 19:32", 2): ("to drink", "3"),
    ("Gen 19:33", 0): ("to drink", "3"), ("Gen 19:34", 19): ("to drink", "3"), ("Gen 22:9", 20): ("hand and foot", "3"),
    ("Gen 37:23", 9): ("they took", "2"), ("Gen 48:9", 18): ("Lead", "2"), ("Hab 2:9", 3): ("wealth", "4n"),
    ("Hab 3:12", 2): ("few", "3"), ("Hag 2:10", 7): ("year", "1"), ("Hos 10:13", 1): ("in silence", "2"),
    ("Isa 8:16", 1): ("apparent", "4n"), ("Isa 17:6", 1): ("should be left behind", "1"), ("Isa 37:26", 14): ("desolate", "3"),
    ("Isa 42:15", 0): ("desolate", "3"), ("Isa 49:7", 11): ("as worthless", "3"), ("Isa 63:1", 6): ("dyed red", "1"),
    ("Jer 3:18", 28): ("to inherit", "2"), ("Jer 7:19", 0): ("not", "1"), ("Jer 9:16", 15): ("I will send", "2"),
    ("Jer 10:23", 13): ("straight", "2"), ("Jer 35:2", 18): ("to drink", "3"), ("Jer 38:21", 1): ("if", "1"),
    ("Jer 41:5", 15): ("being torn", "4"), ("Jer 42:5", 10): ("witness", "1"), ("Jer 49:37", 26): ("I will send", "2"),
    ("Jer 51:25", 21): ("I will roll", "2"), ("Job 3:7", 8): ("not", "1"), ("Job 3:9", 16): ("not", "1"),
    ("Job 12:6", 1): ("to anger", "3"), ("Job 30:1", 11): ("with contempt", "3"), ("Job 38:6", 10): ("laying", "2b"),
    ("Job 42:6", 1): ("as worthless", "3"), ("Jos 4:3", 20): ("in carrying", "2"), ("Jos 7:16", 5): ("led", "2"),
    ("Jdg 2:12", 31): ("to anger", "3"), ("Jdg 2:14", 14): ("they carried", "2"), ("Jdg 2:17", 9): ("to anger", "3"),
    ("Jdg 5:26", 13): ("with a hammer", "3"), ("Jdg 6:11", 24): ("with a rod", "3"), ("Jdg 16:24", 23): ("quite desolate", "3"),
    ("Jdg 19:22", 2): ("good", "3"), ("Jdg 20:42", 13): ("unawares", "4"), ("Lev 3:17", 0): ("law", "1"),
    ("Lev 8:7", 6): ("tied", "2b"), ("Lev 14:7", 15): ("bird", "4n"), ("Lev 14:39", 14): ("was diffused", "1"),
    ("Lev 14:49", 6): ("birds", "4n"), ("Lev 21:10", 10): ("poured", "4"), ("Lev 23:41", 1): ("a holiday", "3"),
    ("Lev 23:41", 23): ("a holiday", "3"), ("Mal 1:6", 35): ("as worthless", "3"), ("Mal 3:15", 3): ("blessed", "3"),
    ("Mic 7:1", 15): ("grapes", "4n"), ("Neh 4:11", 20): ("to cease", "2"), ("Num 5:26", 19): ("to drink", "3"),
    ("Num 21:14", 4): ("scroll", "1"), ("Num 25:11", 8): ("to cease", "2"), ("Num 27:3", 34): ("not", "1"),
    ("Num 28:6", 0): ("whole burnt offering", "1"), ("Num 32:30", 13): ("to pass over", "4"), ("Num 35:33", 15): ("by murder", "3"),
    ("Pro 5:5", 5): ("lead", "2"), ("Pro 8:35", 7): ("is prepared", "1"), ("Pro 16:29", 2): ("to test", "2"),
    ("Pro 21:12", 5): ("as worthless", "3"), ("Pro 24:31", 5): ("overgrown", "3"), ("Pro 25:12", 6): ("word", "1"),
    ("Pro 27:9", 5): ("happy", "4"), ("Pro 27:23", 6): ("you shall set", "2"), ("Pro 28:4", 12): ("put", "2"),
    ("Psa 22:18", 0): ("They divided", "2"), ("Psa 35:19", 0): ("not", "1"), ("Psa 45:17", 0): ("remembered", "4"),
    ("Psa 46:9", 0): ("Taking away", "2"), ("Psa 66:7", 18): ("up high", "3"), ("Psa 66:8", 6): ("to be heard", "4"),
    ("Psa 66:18", 6): ("not", "1"), ("Psa 69:21", 12): ("to drink", "3"), ("Psa 74:1", 6): ("provoked to anger", "1"),
    ("Psa 74:13", 1): ("held", "2b"), ("Psa 76:8", 3): ("to be heard", "4"), ("Psa 78:59", 6): ("with contempt", "3"),
    ("Psa 102:17", 8): ("with contempt", "3"), ("Psa 104:14", 1): ("to rise up", "2"), ("Psa 104:15", 6): ("happy", "3"),
    ("Psa 106:24", 1): ("with contempt", "3"), ("Psa 108:13", 7): ("with contempt", "3"), ("Psa 109:29", 7): ("let them put", "2"),
    ("Psa 110:5", 4): ("fractured", "2"), ("Psa 119:90", 7): ("foundation", "3"), ("Psa 132:17", 1): ("to rise up", "2"),
    ("Psa 141:8", 12): ("take away", "2"), ("Psa 142:7", 0): ("Lead", "2"), ("Psa 147:8", 12): ("to rise up", "2"),
    ("Son 7:12", 8): ("bloomed", "1"), ("Son 7:12", 12): ("bloomed", "1"), ("Zec 3:5", 23): ("they put", "2"),
    ("1Co 8:13", 3): ("to stumble", "3"), ("1Co 10:22", 1): ("to jealousy", "2"), ("1Pe 2:22", 5): ("found", "4"),
    ("1Ti 6:1", 0): ("As many", "4n"), ("2Th 2:8", 15): ("useless", "3"), ("Act 9:34", 13): ("make", "2b"),
    ("Act 13:19", 7): ("by lot", "3"), ("Act 21:28", 31): ("unclean", "3"), ("Act 23:14", 11): ("one thing", "4n"),
    ("Act 23:25", 0): ("written", "4"), ("Act 27:41", 5): ("they ran", "2"), ("Act 28:2", 12): ("they took", "2"),
    ("Act 28:25", 6): ("having spoken", "1"), ("Heb 7:11", 18): ("according to", "1"), ("Heb 8:13", 4): ("old", "3"),
    ("Joh 12:3", 5): ("perfumed", "4n"), ("Joh 18:30", 4): ("If", "1"), ("Luk 9:15", 4): ("laid them", "2"),
    ("Luk 13:13", 1): ("he placed", "2"), ("Luk 17:2", 17): ("to stumble", "3"), ("Luk 22:60", 11): ("still", "1"),
    ("Mar 6:5", 10): ("having placed", "2"), ("Mar 7:15", 20): ("unclean", "3"), ("Mar 8:7", 7): ("to place", "2"),
    ("Mar 15:20", 4): ("they took", "2"), ("Mat 19:15", 1): ("having placed", "2"), ("Mat 25:21", 7): ("manservant", "1"),
    ("Mat 25:23", 6): ("manservant", "1"), ("Mat 27:31", 4): ("they took", "2"), ("Php 3:21", 1): ("appearance", "3"),
    ("Rom 4:17", 13): ("to life", "3"),
}

_B = "held: polarity B - the piece {p!r} is the English of the neighbouring Greek word <{n}>, whose tag is blank in the source"
HELD = {
    ("1Ki 2:8", 40): _B.format(p="to death", n="G2289"), ("1Ki 2:26", 25): _B.format(p="to death", n="G2289"),
    ("1Sa 18:17", 30): _B.format(p="be", n="G1510.5"), ("1Sa 23:12", 3): _B.format(p="deliver up", n="G3860"),
    ("2Ch 14:11", 50): _B.format(p="prevail", n="G2729"), ("2Ch 25:7", 9): _B.format(p="go", n="G4198"),
    ("2Ki 10:5", 30): _B.format(p="reign", n="G936"), ("2Sa 19:21", 9): _B.format(p="be put to death", n="G2289"),
    ("Eze 34:2", 20): _B.format(p="graze", n="G1006"), ("Jer 5:9", 11): _B.format(p="take vengeance", n="G1556"),
    ("Jer 50:26", 16): _B.format(p="not be", n="G1096"), ("Psa 77:9", 0): _B.format(p="forget", n="G1950"),
    ("2Co 5:12", 0): _B.format(p="For", n="G1063"), ("2Pe 2:18", 0): _B.format(p="For", n="G1063"),
    ("Isa 15:2", 3): _B.format(p="For", n="G1063"), ("Gal 2:20", 11): _B.format(p="but that", n="G1161"),
    ("Heb 13:11", 0): _B.format(p="For those", n="G1063"), ("Num 4:34", 1): _B.format(p="Moses", n="G* (a name)"),
    ("Rom 3:4", 2): "held: the same number's blank word sits just before (May it not be. <G1096>); the two pieces "
                    "print different Greek (γένοιτο / γινέσθω)",
    ("1Sa 2:22", 11): "held: the article G3588 'to | the' - no rule line decides which piece keeps it",
    ("Eze 13:6", 2): "held: rule 3 keeps 'oracles', whose form μαντεύομενοι carries a misplaced accent; the right "
                     "form μαντευόμενοι is on the piece that would lose it",
    ("Job 5:1", 6): "held: rule 4n keeps 'any', whose form carries a no-break space (ει\\xa0τινα); the plain-space "
                    "form is on the piece that would lose it",
}
PRONOUN_WHY = "held: a G1473 line (DESIGN 9.292 (3)); the pronoun retag already gave the pieces different numbers"


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def canon(ref):
    from audit_abp_app_vs_surface import BOOK_ORDER
    book, cv = ref.split(" ")
    ch, vs = cv.split(":")
    return BOOK_ORDER.index(book), int(ch), int(vs)


def nul(x):
    return "" if x == NUL else x


def main():
    read_dir, out_path = Path(sys.argv[1]), sys.argv[2]
    for name, want in READ_SHA.items():
        if sha(read_dir / name) != want:
            raise SystemExit(f"{name}: not the pinned read output")
    rd = lambda n: list(csv.DictReader(open(read_dir / n, encoding="utf-8", newline=""), delimiter="\t",  # noqa: E731
                                       quoting=csv.QUOTE_NONE))
    rows = {}
    for r in rd("rows.tsv"):
        rows.setdefault(r["line"], []).append(r)
    entries = sorted(rd("entries.tsv"), key=lambda e: canon(e["verse"]) + (int(e["source_position"]),))
    used_keep, used_held, tally, lines = set(), set(), Counter(), []
    for n, e in enumerate(entries, 1):
        key = (e["verse"], int(e["source_position"]))
        if (e["verse"], e["number"]) == CONTROL:
            continue
        rs = sorted(rows[e["line"]], key=lambda r: int(r["position"]))
        pieces = " | ".join(r["english"] for r in rs)
        if e["number"].split(".")[0] == PRONOUN or key in HELD:
            why = PRONOUN_WHY if e["number"].split(".")[0] == PRONOUN else HELD[key]
            if key in HELD:
                used_held.add(key)
            if key in KEEP:
                raise SystemExit(f"{key}: both kept and held")
            lines.append((e["verse"], n, "held", key[1], "", "", f"{pieces} (G{e['number']}); {why}"))
            tally["held"] += 1
            continue
        if e["verdict"] not in ("LINES UP", "LINES UP, ENGLISH DIFFERS"):
            raise SystemExit(f"{key}: verdict {e['verdict']} but not held")
        if key not in KEEP:
            raise SystemExit(f"{key}: no pick")
        used_keep.add(key)
        want, rule = KEEP[key]
        hit = [r for r in rs if r["english"] == want]
        if len(hit) != 1:
            raise SystemExit(f"{key}: kept English {want!r} matches {len(hit)} pieces of {pieces!r}")
        k = hit[0]
        content = [r for r in rs if kind(r["english"]) == "C"]
        auto = content[0] if len(content) == 1 else (rs[-1] if not content else None)
        if auto is not None and auto is not k and rule == "1":
            raise SystemExit(f"{key}: rule 1 pick {want!r} disagrees with the automatic reading {auto['english']!r}")
        for r in rs:
            if r["strongs"] != e["number"] or r["strongs_base"] != base(e["number"]):
                raise SystemExit(f"{key} @{r['position']}: number cells {r['strongs']!r}/{r['strongs_base']!r}")
        kp, kf = int(k["position"]), nul(k["form"])
        tag = e["source_tag"]
        how = "auto" if auto is k and rule == "1" else "hand"
        lines.append((e["verse"], n, "keeps", kp, e["number"], e["number"],
                      f"one Greek word, one source tag: {tag}; {RULE[rule]}; keeps the number: @{kp} '{want}' ({how})"))
        tally[f"rule {rule}"] += 1
        moved = False
        for r in rs:
            if r is k:
                continue
            p, eng, f = int(r["position"]), r["english"], nul(r["form"])
            lines.append((e["verse"], n, "words.strongs", p, e["number"], "", f"'{eng}'"))
            lines.append((e["verse"], n, "words.strongs_base", p, base(e["number"]), "", f"'{eng}'"))
            tally["rows losing the number"] += 1
            if f:
                if not kf and not moved:
                    lines.append((e["verse"], n, "abp_surface.form", kp, "", f, f"the form moves to the kept row '{want}'"))
                    moved = True
                    tally["form moved"] += 1
                else:
                    tally["form removed"] += 1
                lines.append((e["verse"], n, "abp_surface.form", p, f, "", f"'{eng}' loses its form"))
    if set(KEEP) - used_keep or set(HELD) - used_held:
        raise SystemExit(f"unused picks {sorted(set(KEEP) - used_keep)} / holds {sorted(set(HELD) - used_held)}")
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("verse\tword\tcell\tposition\tbefore\tafter\tread\n")
        for x in lines:
            f.write("\t".join(str(c).replace("\t", " ") for c in x) + "\n")
    words = sum(v for k, v in tally.items() if k.startswith("rule "))
    print(f"read lines {len(entries)} (control left out) -> written words {words}, held {tally['held']}")
    for k in sorted(tally):
        print(f"  {k}: {tally[k]}")
    print(f"lines written: {len(lines)}")


if __name__ == "__main__":
    main()
