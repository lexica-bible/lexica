#!/usr/bin/env python3
"""
build_words_from_abp.py

Rebuilds the words table using ABP text files for word order and glosses,
with BH scrape as a metadata overlay (italic_words, smcap_words, greek_pos).

Bracket groups and word order within brackets are derived from ABP position
numbers ([1word 2word 3word]) — not from BH greek_pos, which is unreliable
for this purpose.

Run on PythonAnywhere:
    python scripts/build_words_from_abp.py [bible.db] [bh_scrape.db]
    python scripts/build_words_from_abp.py --test [--book Gen] [--chapter 1] [--verse 1]
"""

import collections
import re
import sys
import shutil
import sqlite3
import zipfile
from pathlib import Path

try:
    sys.path.insert(0, str(Path(__file__).parent))
    from parse_abp import _head_word, _FUNCTION_WORDS, _HEAD_STOP
except ImportError:
    _ARTICLES = frozenset({"the", "a", "an"})
    _FUNCTION_WORDS = frozenset()
    _HEAD_STOP = frozenset()

    def _head_word(text, italic_words=None, prefer_name=False):
        if not text:
            return None
        skip = {w.strip().lower() for w in italic_words} if italic_words else set()
        words = re.sub(r"[^\w]", " ", text).split()

        def pick(drop):
            for w in words:
                lw = w.lower()
                if lw in _ARTICLES:
                    continue
                if drop and lw in skip:
                    continue
                return w
            return None
        if skip:
            h = pick(True)
            if h is not None:
                return h
        return pick(False) or (words[0] if words else None)


try:
    from lxx_align import RahlfsLXX, TAGNTSource, correct_verse
    # _EN_BUCKET (gloss-person table) + _last_en_word power the g1473-gloss fold below
    from lxx_align import _EN_BUCKET as _G1473_BUCKET, _last_en_word as _g1473_last
except ImportError:
    RahlfsLXX = TAGNTSource = None
    _G1473_BUCKET = _g1473_last = None

try:
    # The 5 ABP words ABP left with a blank "G." number — filled as a finishing step so a
    # rebuild reproduces the fix (see fill_blank_strongs.py for the table + rationale).
    from fill_blank_strongs import apply_blank_strongs_fills
except ImportError:
    apply_blank_strongs_fills = None

try:
    # Subject NAMES merged onto their verb's cell ("David took" on λαμβάνω, the name's
    # own G* slot left empty) — split back out so the name is its own clickable word.
    # Folded as a finishing step (needs the tipnr roster + G-prefixed bases, both present
    # after copy-first) so a rebuild reproduces it. See fix_pn_subject_merge.py.
    from fix_pn_subject_merge import run as apply_pn_subject_split
except ImportError:
    apply_pn_subject_split = None

try:
    # Re-clean english_head AFTER the subject-name split (which rewrites heads without the
    # italic set). Runs post-insert because the split is post-insert; the pre-insert
    # _strip_italic_heads pass can't see the split's new cells. See fix_italic_heads.py.
    from fix_italic_heads import run as apply_italic_heads
except ImportError:
    apply_italic_heads = None

BASE_DIR    = Path(__file__).parent.parent
ABP_OT_ZIP  = BASE_DIR / "abp_ot_texts.zip"
ABP_NT_ZIP  = BASE_DIR / "abp_nt_texts.zip"
ABP_OT_DIR  = BASE_DIR / "abp_texts" / "abp_ot_texts"
ABP_NT_DIR  = BASE_DIR / "abp_texts" / "abp_nt_texts"
RAHLFS_DIR  = Path.home() / "LXX-Rahlfs-1935"   # 4 data files fetched separately on PA; not in git
TAGNT_FILES = [Path.home() / "TAGNT_Mat-Jhn.txt",
               Path.home() / "TAGNT_Act-Rev.txt"]  # STEPBible TAGNT (CC-BY); fetched on PA, not in git

ABBREV_TO_SLUG = {
    "Gen": "genesis",        "Exo": "exodus",          "Lev": "leviticus",
    "Num": "numbers",        "Deu": "deuteronomy",      "Jos": "joshua",
    "Jdg": "judges",         "Rth": "ruth",             "1Sa": "1_samuel",
    "2Sa": "2_samuel",       "1Ki": "1_kings",          "2Ki": "2_kings",
    "1Ch": "1_chronicles",   "2Ch": "2_chronicles",     "Ezr": "ezra",
    "Neh": "nehemiah",       "Est": "esther",           "Job": "job",
    "Psa": "psalms",         "Pro": "proverbs",         "Ecc": "ecclesiastes",
    "Son": "songs",          "Isa": "isaiah",           "Jer": "jeremiah",
    "Lam": "lamentations",   "Eze": "ezekiel",          "Dan": "daniel",
    "Hos": "hosea",          "Joe": "joel",             "Amo": "amos",
    "Oba": "obadiah",        "Jon": "jonah",            "Mic": "micah",
    "Nah": "nahum",          "Hab": "habakkuk",         "Zep": "zephaniah",
    "Hag": "haggai",         "Zec": "zechariah",        "Mal": "malachi",
    "Mat": "matthew",        "Mar": "mark",             "Luk": "luke",
    "Joh": "john",           "Act": "acts",             "Rom": "romans",
    "1Co": "1_corinthians",  "2Co": "2_corinthians",    "Gal": "galatians",
    "Eph": "ephesians",      "Php": "philippians",      "Col": "colossians",
    "1Th": "1_thessalonians","2Th": "2_thessalonians",  "1Ti": "1_timothy",
    "2Ti": "2_timothy",      "Tit": "titus",            "Phm": "philemon",
    "Heb": "hebrews",        "Jas": "james",            "1Pe": "1_peter",
    "2Pe": "2_peter",        "1Jn": "1_john",           "2Jn": "2_john",
    "3Jn": "3_john",         "Jud": "jude",             "Rev": "revelation",
}

_STRONGS_RE  = re.compile(r"(G\*|G\d+(?:\.\d+)*)")
_VERSE_RE    = re.compile(r"^\((\w+)\s+(\d+):(\d+)\)\s+(.*)")
_STRIP_PUNCT = re.compile(r"[^\w\s]")
_WORD_NUM    = re.compile(r"(?<!\w)\d+")
_LEAD_NUM    = re.compile(r"^\d+")
_NUM_PIECE   = re.compile(r"(?<![\w.])\d+(?=\s*[A-Za-z])")  # an ABP position number leading a word; the
# lookahead allows an OPTIONAL space so a spaced slot-digit ("3 be multiplied", not just glued "3say") is
# still a cut point — else _split_numbered misses the 2nd position and the shared gloss collapses onto the
# first slot, mis-ordering the interleaved word (Dan 4:1/Isa 10:23/Luk 8:28/Pro 3:15, S9 (P2); corpus-proven
# to split exactly those 4 chunks and no others).


# ── Parsing ───────────────────────────────────────────────────────────────────

def normalize(text: str) -> str:
    return _STRIP_PUNCT.sub("", text or "").lower().strip()


def clean_english(text: str) -> str:
    """Strip ABP bracket chars and position numbers from a gloss token."""
    t = text.strip()
    t = t.replace("[", "").replace("]", "")
    t = _WORD_NUM.sub("", t)
    return t.strip()


def bracket_info(raw: str):
    """
    Extract bracket metadata from a raw (pre-clean) token text.
    Returns (abp_pos, opens_bracket, closes_bracket).

    '[2was not'  → (2, True,  False)
    '1That one]' → (1, False, True)
    ' 3light'    → (3, False, False)
    'God made'   → (None, False, False)
    ''           → (None, False, False)
    """
    opens  = "[" in raw
    closes = "]" in raw
    # Strip surrounding whitespace, brackets, and trailing punctuation so the
    # leading position number (e.g. "1 the second]." → "1") is always reachable.
    s = re.sub(r"[^\w\s]", "", raw.strip().lstrip("[")).strip()
    m = _LEAD_NUM.match(s)
    abp_pos = int(m.group()) if m else None
    return abp_pos, opens, closes


def _split_numbered(mid: str):
    """Split a bracket-interior gloss that carries MORE THAN ONE ABP position number
    into one piece per number — so a single Greek word whose English is spread across
    two reorder slots ('1Was 5justified]' for ἐδικαιώθη; '1let 3have]' for ἐχέτω)
    keeps BOTH slot numbers instead of collapsing onto the first.

    Returns [mid] unchanged when there are 0 or 1 position numbers, so every
    unaffected verse parses byte-for-byte as before. Any text before the first number
    (a leading '[' or a peeled-off helper) rides along on the first piece; the '['/']'
    markers stay on whichever piece holds them.
        "1Was 5justified],"  -> ["1Was ", "5justified],"]
        "[2let 6boast"       -> ["[2let ", "6boast"]
        "1may 5search 7out"  -> ["1may ", "5search ", "7out"]
    (Jas 2:21 / Job 3:4 class — 321 spots canon-wide where ABP wraps one verb's
    English around the subject; the old single-number read dropped the later slot.)
    """
    cuts = [m.start() for m in _NUM_PIECE.finditer(mid)][1:]  # split BEFORE each number after the 1st
    if not cuts:
        return [mid]
    pieces, prev = [], 0
    for c in cuts:
        pieces.append(mid[prev:c]); prev = c
    pieces.append(mid[prev:])
    return pieces


def _emit_words(raw: str, strongs):
    """
    Expand ONE (gloss, strongs) chunk into 1-3 words, peeling gloss text the SOURCE
    places OUTSIDE the bracket markers so '[' / ']' land on the right word.

    A helper word that shares the bracketed verb's single Strong's number (nothing
    separates them) lands in the SAME chunk as the verb — e.g. "May [2be found" or
    "1may] be found". Left whole, the '[' swallows "May" and the source's position
    number is lost. Peel it back out, keeping the SAME Strong's (it is the same
    Greek word) and sitting OUTSIDE the bracket:
        "May [2be found"  -> "May" (outside)        + "[2be found" (opens, pos 2)
        "1may] be found"  -> "1may]" (closes, pos 1) + "be found"  (outside)
    A chunk with no straddling text is returned unchanged, so every unaffected verse
    parses byte-for-byte as before. (Psa 21:8 lesson — the helper-word/bracket
    problem; ~943 verses across the canon. The peeled word's abp_pos is None and it
    opens/closes nothing, so the bracket state machine leaves it outside; the bracket
    word keeps the source position number via bracket_info.)
    """
    lead = trail = None
    mid = raw
    if "[" in mid:
        k = mid.index("[")
        if re.search(r"[A-Za-z]", mid[:k]):          # real words BEFORE the '['
            lead, mid = mid[:k], mid[k:]
    if "]" in mid:
        k = mid.index("]")
        if re.search(r"[A-Za-z]", mid[k + 1:]):      # real words AFTER the ']'
            trail, mid = mid[k + 1:], mid[:k + 1]

    out = []
    if lead is not None:                             # outside, before the bracket
        out.append((clean_english(lead), strongs, None, False, False))
    for piece in _split_numbered(mid):               # one word per ABP slot (verb split over 2+ slots)
        ap, ob, cb = bracket_info(piece)             # each piece keeps its own marker + number
        out.append((clean_english(piece), strongs, ap, ob, cb))
    if trail is not None:                            # outside, after the bracket
        out.append((clean_english(trail), strongs, None, False, False))
    return out


def parse_abp_line(line: str):
    """
    Returns (abbrev, chapter, verse, words) or None.
    words = [(english, strongs_raw, abp_pos, opens_bracket, closes_bracket), ...]

    Each (gloss, strongs) chunk goes through _emit_words, which peels a helper word
    glued onto a bracketed verb back outside the bracket (Psa 21:8 lesson).
    """
    m = _VERSE_RE.match(line.strip())
    if not m:
        return None
    book    = m.group(1)
    chapter = int(m.group(2))
    verse   = int(m.group(3))
    text    = m.group(4)

    parts = _STRONGS_RE.split(text)
    words = []
    i = 0
    while i < len(parts) - 1:
        words.extend(_emit_words(parts[i], parts[i + 1]))
        i += 2
    if parts and parts[-1].strip():
        words.extend(_emit_words(parts[-1], None))
    return book, chapter, verse, words


def iter_source_tokens(text):
    """Canonical PEELED source tokenization, shared with the bracket audits so they
    can never drift from the build's bracket boundaries. Mirrors parse_abp_line
    exactly (same _emit_words helper-peel + bracket state machine). Yields one dict
    per source word:
        eng     clean_english'd gloss (may be '')
        sbase   source Strong's in strongs_base form ('G2962'/'G1249'/'*'/'')
        abp_pos source position number (None outside a numbered slot)
        br      1-based source bracket index the word sits in (None = outside)
        src_i   0-based source reading-order index
    """
    parts = _STRONGS_RE.split(text)
    pairs = []
    i = 0
    while i < len(parts) - 1:
        pairs.append((parts[i], parts[i + 1]))
        i += 2
    if parts and parts[-1].strip():
        pairs.append((parts[-1], None))

    in_bracket = False
    br = src_i = 0
    for raw, strongs in pairs:
        for eng, st, abp_pos, opens, closes in _emit_words(raw, strongs):
            if opens and not in_bracket:
                br += 1
                in_bracket = True
            cur_br = br if in_bracket else None
            if closes:
                in_bracket = False
            if not st:
                sbase = ""
            elif st == "G*":
                sbase = "*"
            else:
                sbase = st.split(".")[0]
            yield {"eng": eng, "sbase": sbase, "abp_pos": abp_pos,
                   "br": cur_br, "src_i": src_i}
            src_i += 1


def _abp_sources():
    """Return directory paths if present, otherwise fall back to zip files."""
    ot = ABP_OT_DIR if ABP_OT_DIR.is_dir() else ABP_OT_ZIP
    nt = ABP_NT_DIR if ABP_NT_DIR.is_dir() else ABP_NT_ZIP
    return ot, nt


def iter_verses(*sources):
    """Accept zip file paths or directory paths interchangeably."""
    for src in sources:
        src = Path(src)
        if src.is_dir():
            for txt in sorted(src.glob("*.txt")):
                with txt.open(encoding="utf-8", errors="replace") as f:
                    for raw in f:
                        parsed = parse_abp_line(raw)
                        if parsed:
                            yield parsed
        else:
            with zipfile.ZipFile(src) as z:
                for name in sorted(z.namelist()):
                    if not name.endswith(".txt"):
                        continue
                    with z.open(name) as f:
                        for raw in f:
                            parsed = parse_abp_line(raw.decode("utf-8", errors="replace"))
                            if parsed:
                                yield parsed


# ── BH index ──────────────────────────────────────────────────────────────────

def load_bh_verse_index(scrape: sqlite3.Connection) -> dict:
    index: dict = {}
    cur_key = None
    cur_rows: list = []
    for slug, ch, vs, strongs, english, iw, sw, gpos in scrape.execute(
        "SELECT book, chapter, verse, strongs, english, italic_words, smcap_words, greek_pos"
        " FROM bh_words ORDER BY book, chapter, verse, position"
    ):
        key = (slug, ch, vs)
        if key != cur_key:
            if cur_key is not None:
                index[cur_key] = cur_rows
            cur_key = key
            cur_rows = []
        base = strongs.split("-")[0].split(".")[0] if strongs else "*"
        cur_rows.append((base, normalize(english or ""), gpos, iw or "", sw or ""))
    if cur_key is not None:
        index[cur_key] = cur_rows
    return index


def bh_lookup(bh_rows: list, used: set, abp_base: str, abp_norm: str):
    for i, (base, norm, gpos, iw, sw) in enumerate(bh_rows):
        if i not in used and base == abp_base and norm == abp_norm:
            used.add(i)
            return gpos, iw, sw
    for i, (base, norm, gpos, iw, sw) in enumerate(bh_rows):
        if i not in used and base == abp_base:
            used.add(i)
            return gpos, iw, sw
    return None, "", ""


# ── Lexicon helpers ───────────────────────────────────────────────────────────

def load_lexicon(conn: sqlite3.Connection) -> dict:
    lex: dict = {}
    for strongs, kjv_def, strongs_def in conn.execute(
        "SELECT strongs, kjv_def, strongs_def FROM lexicon"
    ):
        base = strongs.lstrip("GH").split(".")[0]
        text = " ".join(filter(None, [kjv_def, strongs_def]))
        lex[base] = set(re.sub(r"[^\w\s]", " ", text).lower().split())
    return lex


# ── Compound splitting ────────────────────────────────────────────────────────

# Leading subject pronouns / auxiliaries that never carry a lexical sense, so the
# def-match below can't place them. Used ONLY when carry=True (see _split_compounds).
_CARRY_FW = frozenset({
    "i", "you", "ye", "thou", "thee", "we", "they", "he", "she", "it", "who",
    "do", "did", "does", "shall", "will", "would", "should",
    "may", "might", "can", "could", "must", "let", "have", "has", "had",
})


# ── Helper double-tag strip (splitter charter, docs/CHARTER_splitter_fix.md) ───────
# When ABP glues a helper word onto a bracketed verb ("May [2reproachG2008"),
# _emit_words peels the helper back outside the bracket but keeps the verb's
# Strong's on it — two rows, one tag (Jud 1:9 / Job 18:13 / Job 3:4). That
# inflates occurrence counts and surfaces the helper as a phantom "rendering".
# The strip below blanks the helper row's tag (english stays; an untagged word
# renders as plain text). The screen (helper_ok) is shared verbatim with the
# read-only finder (audit_helper_double_tag.py) and the source-level
# re-derivation (gen_splitter_a_expected.py); the two derivations diffed empty
# over the whole corpus (607 rows) before this rule landed.

# Scaffold words: auxiliaries + subject pronouns + connective glue that can
# legitimately ride in front of a verb without carrying the verb's sense.
SCAFFOLD_WORDS = frozenset({
    "may", "might", "shall", "should", "will", "would", "let", "did", "do", "does",
    "was", "were", "be", "been", "is", "are", "am", "had", "has", "have",
    "can", "could", "must", "and", "but", "then", "so", "that", "when",
    "not", "now", "us", "you", "your", "he", "she", "it", "they", "we", "i",
    "them", "him", "her", "me", "ye", "thou", "thee",
})

# Function-word tags (bare base). A helper whose SHARED tag is one of these is
# never stripped — the "helper" may be that word's own rendering ('Let not'
# G3361: "not" IS the negation; stripping would delete a real occurrence).
FUNCTION_TAGS = frozenset({
    "3588",                                    # article
    "846", "1473", "4771", "3778", "1565",     # pronouns
    "3739", "5100", "1536",                    # relatives/indefinites
    "3756", "3361", "3364", "3366", "3383",    # negations
    "2532", "1161", "235", "1063", "3754",     # conjunctions
    "2443", "5613", "5620", "1487", "1437",    # subordinators
    "302", "686", "1065",                      # particles
    "1722", "1519", "1537", "1909", "4314",    # prepositions
    "575", "1223", "2596", "3326", "4012",
    "5259", "5228", "4253", "1799", "1520",
    "3844", "4862", "891", "2193", "5613.1",
})

_SCAFF_NORM = re.compile(r"[^\w\s]")


def helper_ok(eng, st):
    """The unified strip screen. Strip only when (1) EVERY word of the helper is
    scaffold — aux, subject pronoun, glue — and (2) the shared tag is a CONTENT
    word. Both halves earned their place in the charter dry-runs: 'throne were'
    (Rev 4:4) fails (1) — 'throne' is content; 'Let not' G3361 fails (2)."""
    words = [_SCAFF_NORM.sub("", w).lower().strip() for w in (eng or "").split()]
    words = [w for w in words if w]
    if not words or len(words) > 3:
        return False
    if any(w not in SCAFFOLD_WORDS for w in words):
        return False
    if (st or "").split(".")[0] in FUNCTION_TAGS:
        return False
    return True


def _strip_helper_double_tag(rows: list) -> None:
    """Blank the Strong's tag on a peeled helper row that duplicates the next
    row's bracketed tag. Fingerprint (structural, proven on 3 exhibits + the
    whole-corpus source-vs-table diff): helper row sits OUTSIDE any bracket
    with a real tag; the very next row carries the SAME full dotted tag and IS
    bracketed. english/english_head stay — only the Greek identity clears,
    matching how the builder stores untagged source text ('' / '').
    A legit reorder split (Jas 2:21 'Was..justified') has both pieces inside
    the bracket, so it never matches."""
    for i in range(len(rows) - 1):
        r, n = rows[i], rows[i + 1]
        st, sbase, bid = r[3], r[4], r[6]
        if not st or st in ("*", "") or bid is not None:
            continue
        if n[3] != st or n[6] is None:
            continue
        if not helper_ok(r[1], st):
            continue
        # blank strongs (3) + strongs_base (4) + greek_pos (5, orphan without a tag)
        rows[i] = r[:3] + ("", "", None) + r[6:]


# ── Helper-word refusal in _split_compounds (DESIGN 9.300-9.302) ───────────────
# The split pass hands a word to a blank neighbour when the word is in that number's
# dictionary words (load_lexicon: KJV renderings + Strong's definition text). Helper
# words ride in on prose: "i" from Strong's "i.e.", "to" from "to place down", "it",
# "a". Measured on live 12/1 (scripts/read_split_moves_20261130.py, DESIGN 9.301-9.302):
# 17,462 moves, 184 of this shape (Mat 25:21 'I' on καθίστημι, 'will place you' on σέ).
# A move is refused when all four hold - the ONE definition; the reads import it:
#   1 the receiver is a content number (not SPLIT_FUNC_NUMS, not εἰμί, not G*)
#   2 every word it would receive is a helper word (SPLIT_HELPER_WORDS)
#   3 the holder is a function number
#   4 the holder would still hold a word that is not its own (split_holder_owns)
# unless the backwards-pairing pass would repair that pair later in the same build
# (_backwards_pair_fires - 5 such on 12/1: Zec 8:13, 1Pe 5:12, 2Co 8:10, Eph 3:3,
# Mat 26:44 read right on live). A refused word stays on its holder: the phrase as
# ABP prints it. Values are exactly the sets the 12/1 read used.
SPLIT_PRON_NUMS = frozenset({
    "1473", "4771", "846", "2249", "5210", "1438", "848", "4572", "1683",
    "1691", "1698", "1700", "3165", "3427", "3450", "1699",
    "4571", "4671", "4675", "4674", "2248", "2254", "2257", "2251",
    "5209", "5213", "5216", "5212",
})
SPLIT_FUNC_NUMS = FUNCTION_TAGS | SPLIT_PRON_NUMS | frozenset({
    "3588", "3748", "3780", "3361", "3364", "5037", "3303", "1211", "2228"})
SPLIT_NEUTRAL = frozenset({"1510"})          # εἰμί: its own English is helper words
SPLIT_PRON_WORDS = frozenset({
    "i", "me", "my", "mine", "myself", "you", "your", "yours", "yourself", "yourselves", "thou", "thee",
    "thy", "thine", "ye", "he", "him", "his", "himself", "she", "her", "hers", "herself", "it", "its",
    "itself", "we", "us", "our", "ours", "ourselves", "they", "them", "their", "theirs", "themselves",
})
SPLIT_HELPER_WORDS = SCAFFOLD_WORDS | SPLIT_PRON_WORDS | frozenset({
    "the", "a", "an", "of", "to", "for", "in", "with", "by", "from", "at", "on", "into", "unto", "upon",
    "over", "under", "through", "than", "as", "o", "no", "nor", "or", "if", "because", "lest", "yet",
    "even", "also", "this", "these", "those", "who", "which", "what", "whom", "whose", "same", "being",
})
SPLIT_CASE_WORDS = frozenset({"to", "for", "of", "with", "by", "on", "in", "from", "at", "upon", "unto",
                              "into", "against", "before", "among", "over", "toward", "towards"})
_SPLIT_NORM = re.compile(r"[^\w]")


def split_words(text):
    """Lower-case words with punctuation stripped (the split refusal's and the reads' word test)."""
    return [n for n in (_SPLIT_NORM.sub("", w).lower() for w in (text or "").split()) if n]


def split_holder_owns(hold_base, word, lex, ren):
    """A word the holder may keep as its own: a pronoun word, one/thing(s)/the article words, its
    dictionary words; a pronoun also its case words; another function number also the words ABP
    prints on it elsewhere (the attestation map - never for pronouns: the source's own pooling
    puts 'may', 'will', ... on G1473)."""
    if word in SPLIT_PRON_WORDS or word in ARTICLE_STAYS or word in lex.get(hold_base, set()):
        return True
    if hold_base in SPLIT_PRON_NUMS:
        return word in SPLIT_CASE_WORDS
    return word in (ren or {}).get(hold_base, set())


def split_move_refused(hold_base, hold_after, recv_base, received, lex, ren):
    """Rules 1-4 above for one move (bare bases; hold_after = the holder's English after every
    move from it; received = the words the receiver would get)."""
    if not recv_base or recv_base == "*" or recv_base in SPLIT_FUNC_NUMS or recv_base in SPLIT_NEUTRAL:
        return False
    rw = split_words(received)
    if not rw or not all(w in SPLIT_HELPER_WORDS for w in rw):
        return False
    if hold_base not in SPLIT_FUNC_NUMS:
        return False
    return any(not split_holder_owns(hold_base, w, lex, ren) for w in split_words(hold_after))


def _split_compounds(rows: list, lex: dict, carry: bool = False, ren=None,
                     refuse_helpers: bool = True, refusals: list = None) -> None:
    """
    Redistribute words from compound ABP glosses to subsequent empty-english slots
    using lexicon evidence, then swap position numbers so redistributed words
    display before the verb/head word.

    carry=False (DEFAULT, used by the build): original behavior, unchanged — a
    rebuild produces exactly the same output it always has.

    carry=True (used ONLY by scripts/_gen_split_candidates.py): also lets a leading
    subject/aux word ("I", "do", "shall") ride to the verb it fronts, which fixes
    the reorder-merge garbles ("I see magistrates" -> "I see" | "magistrates"). This
    is NOT on by default because corpus-wide it also regresses ~85 verses
    (article/copula garbles the leaky lexicon match can't avoid); instead the
    PROVABLY-clean subset is frozen in split_merge_fixes.json and applied as a
    pinned data-patch by fix_split_merges.py. Leave carry=False here.

    refuse_helpers=True (DEFAULT, DESIGN 9.302): a move that split_move_refused judges
    bad is not made (see the block above split_words). Off with carry=True (the
    candidate generator's leading-word carry is a different shape), and off only when
    a read asks for the pre-9.302 behaviour to compare against.
    ren = the attestation map (split_holder_owns); None = no attested words.
    refusals = a list each refused move is appended to, (holder pos, receiver pos, word).

    Row tuple indices (11 elements while processing):
      0:pos  1:english  2:english_head  3:strongs  4:sbase  5:gpos
      6:bracket_id  7:italic  8:iw  9:sw  10:abp_pos
    """
    _NORM = re.compile(r"[^\w]")

    for i in range(len(rows)):
        pos_i, eng, head, strongs, sbase, gpos, bid, italic, iw, sw, abp_pos_i = rows[i][:11]
        morph_i, lemma_i = rows[i][11], rows[i][12]     # slot i's own morph/lemma (carried along)
        if not eng or " " not in eng:
            continue
        if not sbase or sbase in ("*", ""):
            continue
        # Bracketed slots are left exactly as the source orders them. ee84aa0 ("Keep
        # Greek word order within brackets") set bracket rendering to Greek/source order,
        # with the gpos superscripts conveying the English reading order. The
        # redistribution + front-swap below was only ever safe under the _sort_brackets
        # re-sort that ee84aa0 removed — so inside a bracket the swap silently garbled the
        # word order (audit_bracket_order.py: 374 cases, e.g. 1Ch 15:13 "the and LORD").
        # Splitting still runs for NON-bracketed glosses ("God made" → a separate
        # θεός/G2316 chip), where there are no source numbers to order by.
        if bid is not None:
            continue

        own_def = lex.get(sbase, set())
        gloss_words = eng.split()

        ahead = []
        for j in range(i + 1, len(rows)):
            if rows[j][1]:
                break
            slot_base = rows[j][4]
            if slot_base and slot_base not in ("*", ""):
                # facet (a): never redistribute a gloss word INTO the copula slot
                # (εἰμί, every conjugation → base 1510). Extracting e.g. "is" from
                # "he is a prophet" and fronting it (the swap below) renders
                # "is he a prophet"; leaving the copula slot empty keeps the
                # predicate gloss whole → "...for he is a prophet,".
                # (A broader morph-POS gate to also block this/that-into-demonstrative
                # over-reach was tried + REVERTED — it bundled "the LORD"/"their X"
                # corpus-wide, 11k verses. See TODO "_split_compounds demonstrative fix".)
                if slot_base == "1510":
                    continue
                ahead.append((j, slot_base, lex.get(slot_base, set())))

        if not ahead:
            continue

        # Leading-run rule (only non-bracketed slots reach here now): front a
        # redistributed gloss word only when no kept "own" word precedes it — so a
        # leading determiner ("the LORD", "their X") still splits, but a word sitting
        # after a kept word ("of this possession", "he is a prophet") stays put.
        apply_leading_run = True
        taken: dict = {}          # slot index -> [gloss words] in reading order
        taken_gi: dict = {}       # slot index -> its first word's index in the SOURCE phrase
        own = []
        seen_own = False
        pending = []              # held leading subject/aux words awaiting a verb slot

        for gi, word in enumerate(gloss_words):
            norm = _NORM.sub("", word).lower()
            if not norm:
                if pending:
                    own.extend(pending); pending = []
                own.append(word)
                seen_own = True
                continue
            if norm in own_def:
                if pending:
                    own.extend(pending); pending = []
                own.append(word)
                seen_own = True
                continue
            # Once a kept "own" word has appeared, a non-bracketed slot stops
            # fronting (leading-run): a determiner at the head ("the LORD",
            # "their X") still fronts; one sitting AFTER a kept word ("of THIS
            # possession", "of THE LORD") stays put. Keys on gloss word-order,
            # not target POS (the POS gate of attempt 1 regressed every leading
            # determiner corpus-wide).
            if apply_leading_run and seen_own:
                own.append(word)
                continue
            placed = False
            for j, slot_base, slot_def in ahead:
                if j in taken:
                    continue
                if slot_def and norm in slot_def:
                    # held leading pronouns/aux ride to the verb's slot ("I see")
                    taken[j] = pending + [word]
                    taken_gi[j] = gi - len(pending)   # leftmost source-phrase index of this group
                    pending = []
                    placed = True
                    break
            if placed:
                continue
            # Unmatched word. A leading subject/aux ("I", "do", "shall") matches no
            # definition; hold it so it travels with the verb it fronts instead of
            # poisoning the leading run and stranding the verb's gloss (1Sa 28:13).
            if carry and norm in _CARRY_FW and not seen_own:
                pending.append(word)
            else:
                if pending:
                    own.extend(pending); pending = []
                own.append(word)
                seen_own = True

        if pending:
            own.extend(pending); pending = []

        if not taken:
            continue

        # DESIGN 9.302: refuse helper-word moves (split_move_refused), judged against the
        # holder's English after EVERY move from it, as measured; a refused word goes back
        # to the holder in its source place. Not with carry (one word per receiver only).
        if refuse_helpers and not carry:
            hold_after = " ".join(own)
            refused = [j for j in taken
                       if split_move_refused(sbase, hold_after, rows[j][4], " ".join(taken[j]), lex, ren)
                       and not _backwards_pair_fires(sbase, hold_after, rows[j][4], " ".join(taken[j]), lex)]
            if refused:
                for j in refused:
                    if refusals is not None:
                        refusals.append((pos_i, rows[j][0], " ".join(taken[j])))
                    del taken[j]
                    del taken_gi[j]
                # A refused word goes back into the holder; a word still handed on that sits AFTER any word
                # the holder now keeps would be fronted before it and the phrase would read out of order
                # (Act 24:23 'own' | 'his people'; Psa 81:14 'the' | 'not less' - found 12/1 by the lane-B
                # input read). Such a word stays with the holder too, so the phrase stays whole in order.
                while taken:
                    kept_gi = set(taken_gi.values())
                    first_own = min((g for g in range(len(gloss_words)) if g not in kept_gi), default=None)
                    late = [j for j in taken if first_own is not None and taken_gi[j] > first_own]
                    if not late:
                        break
                    for j in late:
                        if refusals is not None:
                            refusals.append((pos_i, rows[j][0], " ".join(taken[j]) + " (kept with the phrase)"))
                        del taken[j]
                        del taken_gi[j]
                kept_gi = set(taken_gi.values())
                own = [w for g, w in enumerate(gloss_words) if g not in kept_gi]
                if not taken:
                    continue

        # Assign english + inherit bracket_id, abp_pos, and gpos from source.
        # gpos (the position number superscript) moves to the first chip of the
        # compound so it displays before the first visible word.
        src_gpos    = rows[i][5]
        src_bid     = rows[i][6]
        src_abp_pos = rows[i][10]
        for j, words in taken.items():
            r = rows[j]
            eng = " ".join(words)
            # slot j keeps its OWN morph/lemma (r[11]/r[12]) — only the english moved in
            rows[j] = (r[0], eng, _head_word(eng), r[3], r[4], src_gpos, src_bid, r[7], r[8], r[9],
                       src_abp_pos, r[11], r[12])

        new_eng = " ".join(own) if own else None
        rows[i] = (pos_i, new_eng, _head_word(new_eng) if new_eng else None,
                   strongs, sbase, None, bid, italic, iw, sw, abp_pos_i, morph_i, lemma_i)

        # Front the spread-out words in SOURCE PHRASE order (their index in the original
        # gloss, taken_gi), NOT Greek slot order — else "the LORD" flips to "LORD the"
        # (the article's Greek slot sits after the noun's). Sorting by the explicit gloss
        # index fronts a whole RUN of spread words in one shot (a list "the A the B the C"),
        # not just a single pair, and never leans on dict insertion order. The verb/head
        # (slot i, the kept "own" words) always sorts LAST — it's the tail of the gloss.
        front = sorted(taken.keys(), key=lambda j: taken_gi[j])
        involved = sorted([rows[i][0]] + [rows[j][0] for j in taken])
        for slot, new_pos in zip(front + [i], involved):
            rows[slot] = (new_pos,) + rows[slot][1:]

    rows.sort(key=lambda r: r[0])


# ── Backwards-pairing correction (number-reversal repair) ──────────────────────
# ABP writes a multi-word gloss with its Greek numbers tacked on the end
# ("of God  G3588 G2316"). _split_compounds hands the words to the empty slots by
# lexicon evidence, and for a [connector + content-noun] lump on a FUNCTION word
# (article ὁ/G3588 or a preposition) it can pair them BACKWARDS — the noun's tag
# landing on the function word and the connector's on the real noun (1Sa 5:2,
# Rom 8:34, the "a <noun>" prep cases). The English reads fine; only the
# clickable Strong's tag under each word ends up on the wrong slot.
#
# This pass corrects exactly that fingerprint — the same one scan_strongs_cross.py
# detects — by swapping the two slots' Greek identity (strongs, strongs_base,
# morph, lemma). It REPLACES the per-verse fix_article_noun_swaps.py band-aid:
# evidence-driven, no hardcoded verse list, re-applies on every rebuild. English
# text and word positions are untouched, so the verse reads identically.
_ARTICLE_FW   = "3588"
_PREP_FW = frozenset({
    "1722", "1519", "1537", "575", "4314", "1909", "2596", "3326", "1223",
    "5259", "5228", "3844", "4012", "1799", "1715", "3694", "561", "1726",
    "630", "3936",
})
_FUNCTION_FW  = frozenset({_ARTICLE_FW}) | _PREP_FW
_CONNECTOR_FW = frozenset({
    "of", "the", "a", "an", "to", "in", "by", "with", "for", "from", "at", "on",
    "into", "unto", "upon", "over", "under", "through", "s",
})
_SKIP_HEAD_FW = frozenset({
    "the", "a", "an", "this", "that", "these", "those", "of", "in", "by", "to",
    "with", "for", "from", "at", "on", "into", "unto", "and", "or", "not",
    "he", "she", "it", "they", "we", "i", "you", "me", "him", "her", "them",
    "us", "one", "ones", "thing", "things", "who", "which", "what", "both",
    "all", "any", "some", "each", "every", "other", "same", "is", "are", "was",
    "were", "be", "been", "being", "because", "therefore", "so", "then", "lest",
    "though", "while", "when", "where", "why", "how", "as", "than", "if",
})
_DET_FW = frozenset({
    "the", "a", "an", "this", "that", "these", "those", "my", "your", "his",
    "her", "our", "their", "its", "all", "of", "some", "any", "each", "every",
    "no", "which", "what", "one", "ones",
})


def _bare_fw(s):
    return re.sub(r"[^\w]", "", s or "").lower()


def _singular_fw(w):
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def _backwards_head(sbase, eng, head):
    """The function slot's half of the backwards-pairing fingerprint: -> its bare head word
    when the slot (article/prep) carries a content head that is not a substantival
    "the X", else None. Shared by _fix_backwards_pairing and the split refusal."""
    if sbase not in _FUNCTION_FW or not head:
        return None
    h = _bare_fw(head)
    if not h or h in _SKIP_HEAD_FW:
        return None
    toks = (eng or "").split()
    if toks and _bare_fw(toks[0]) in _DET_FW:        # substantival "the X" = legit
        return None
    return h


def _backwards_pair(h, nsb, neng_raw, lex):
    """The neighbour's half: a content slot showing only a connector, whose meaning holds h."""
    if not nsb or nsb in _FUNCTION_FW or nsb in ("*", ""):
        return False
    neng = (neng_raw or "").strip().lower().strip(".,;:")
    d = lex.get(nsb, set())
    return neng in _CONNECTOR_FW and (h in d or _singular_fw(h) in d)


def _backwards_pair_fires(hold_base, hold_eng, recv_base, recv_eng, lex):
    """Would _fix_backwards_pairing swap this holder / receiver pair after the split (the two
    sit side by side after _split_compounds fronts the receiver)? DESIGN 9.302: such a move
    is not refused - the later swap puts the noun's number under the noun."""
    h = _backwards_head(hold_base, hold_eng, _head_word(hold_eng) if hold_eng else None)
    return bool(h) and _backwards_pair(h, recv_base, recv_eng, lex)


def _fix_backwards_pairing(rows: list, lex: dict) -> None:
    """Swap the Greek tag on the two slots of a backwards number-pairing (see note
    above). Acts only on the high-precision fingerprint: a function-word slot
    (article/prep) carrying a real content noun whose meaning is found in an
    ADJACENT content slot that itself shows only a connector. Touches strongs,
    strongs_base, morph, lemma — never english/position — so the verse reads the
    same; only the tag under each word is corrected."""
    by_pos = {r[0]: i for i, r in enumerate(rows)}
    for idx, r in enumerate(rows):
        pos, eng, head, sbase = r[0], r[1], r[2], r[4]
        h = _backwards_head(sbase, eng, head)
        if not h:
            continue
        for delta in (1, -1):
            nidx = by_pos.get(pos + delta)
            if nidx is None:
                continue
            nb  = rows[nidx]
            if _backwards_pair(h, nb[4], nb[1], lex):
                a, b = rows[idx], rows[nidx]
                # swap Greek identity (strongs=3, sbase=4, morph=11, lemma=12)
                rows[idx]  = (a[0], a[1], a[2], b[3], b[4], a[5], a[6], a[7],
                              a[8], a[9], a[10], b[11], b[12])
                rows[nidx] = (b[0], b[1], b[2], a[3], a[4], b[5], b[6], b[7],
                              b[8], b[9], b[10], a[11], a[12])
                break


# ── Lumped proper-noun + article split (Problem 2) ─────────────────────────────
_TRAIL_ARTICLE = frozenset({"the", "a", "an"})
_LEAD_SKIP = _DET_FW | _SKIP_HEAD_FW | frozenset({
    "for", "but", "yet", "nor", "indeed", "now", "also", "therefore",
    "moreover", "wherefore", "thus", "even",
})


def _split_pn_article_lump(rows: list) -> None:
    """ABP lumps a proper noun and a trailing article into ONE chip on the article
    slot ("Jesus the" on ὁ/G3588) and leaves the proper-noun slot (G* → '*') empty.
    Split into two plain, separately-clickable chips that read in English order
    "Jesus the" — NO bracket, NO reorder superscripts (matches eSword: "Jesus the
    Christ"). The EARLIER position takes the proper noun ("Jesus", '*' tag for
    import_tipnr to fill); the later position takes the article ("the", G3588). Only
    the pair's english/head/strongs/strongs_base/morph/lemma move; greek_pos and
    bracket_id are cleared so it renders inline with no [ ] markers. Rare (Act 19:4
    is the only corpus case) but built-in, not a per-verse patch. Runs last."""
    by_pos = {r[0]: i for i, r in enumerate(rows)}

    for idx, r in enumerate(rows):
        if r[4] != _ARTICLE_FW or r[6] is not None:        # article slot, unbracketed
            continue
        toks = (r[1] or "").split()
        if len(toks) < 2 or _bare_fw(toks[-1]) not in _TRAIL_ARTICLE:
            continue
        if _bare_fw(toks[0]) in _LEAD_SKIP:
            continue
        nidx = by_pos.get(r[0] + 1)
        if nidx is None:
            nidx = by_pos.get(r[0] - 1)
        if nidx is None:
            continue
        nb = rows[nidx]
        if (nb[1] and nb[1].strip()) or nb[4] != "*" or nb[6] is not None:
            continue
        art_eng = toks[-1]                  # "the"
        pn_eng  = " ".join(toks[:-1])       # "Jesus"
        art, pn = rows[idx], rows[nidx]     # article identity vs '*' identity
        early, late = (idx, nidx) if art[0] <= pn[0] else (nidx, idx)
        e, l = rows[early], rows[late]
        # earlier position -> proper noun ("Jesus"): '*' tag + its morph/lemma
        rows[early] = (e[0], pn_eng, _head_word(pn_eng), pn[3], pn[4], None, None,
                       e[7], e[8], e[9], e[10], pn[11], pn[12])
        # later position -> article ("the"): G3588 tag + its morph/lemma
        rows[late]  = (l[0], art_eng, _head_word(art_eng), art[3], art[4], None, None,
                       l[7], l[8], l[9], l[10], art[11], art[12])


# ── Verse builder ─────────────────────────────────────────────────────────────

def apply_pronoun_corrections(abp_words: list, corrections: list,
                              flag_log: list, ref: str) -> list:
    """Pre-pass: rewrite raw_strongs for G1473 slots that confidently align to a
    Rahlfs pronoun (correct_verse → action 'fix'/'keep'). SURGICAL — only those
    slots change; everything else (incl. '*' proper-noun placeholders) passes
    through untouched. Flagged slots are logged and left as G1473. Returns a NEW
    list so the downstream reorder logic in build_verse_words is unaffected.

    Each output tuple is widened to 7 elements — (eng, raw, abp_pos, opens, closes,
    morph, lemma) — carrying the per-word morph + lemma the alignment found
    (None where it didn't anchor-match) on into build_verse_words."""
    out = []
    for (eng, raw, ap, ob, cb), c in zip(abp_words, corrections):
        if c.action in ("fix", "keep") and c.new_strong:
            out.append((eng, "G" + c.new_strong, ap, ob, cb, c.morph, c.lemma))
        else:
            if c.action == "flag":
                flag_log.append(f"{ref}\t{eng}\t{c.reason}")
            out.append((eng, raw, ap, ob, cb, c.morph, c.lemma))
    return out


# ── Pronoun-compound redistribution (symptom #2) ───────────────────────────────

_PRONOUN_BASES = frozenset({
    "846", "4675", "4771", "4571", "4674", "4671",
    "5210", "5216", "5213", "5209", "2249", "2257", "2254", "2248",
})
_ARTICLE_BASE = "3588"

# English pronoun words ABP uses — so we can tell the pronoun's OWN word from the
# verb phrase bundled onto it. (The lexicon def is KJV-style "thee/thy" and won't
# match ABP's "you/your", so an explicit set is used instead.)
_ENGLISH_PRONOUN_WORDS = frozenset({
    "i", "me", "my", "mine", "myself",
    "you", "your", "yours", "yourself", "yourselves", "thou", "thee", "thy", "thine", "ye",
    "he", "him", "his", "himself",
    "she", "her", "hers", "herself",
    "it", "its", "itself",
    "we", "us", "our", "ours", "ourselves",
    "they", "them", "their", "theirs", "themselves", "same",
})

# ── The article's OWN English — ONE definition, shared (ruling 4, 2026-07-31) ──
#
# Two sets used to state this, and they disagreed: the audit script's residue()
# stripped only the article-word set, while its own bin-S predicate counted
# "one/ones/thing(s)" as the article's English too. Building a pass on the
# narrower set would have dragged "one" off "But the one" and left a bare "the" —
# 226 NEW defects while fixing old ones. Defined here, in the build, and IMPORTED
# by scripts/audit_article_slot_carrier.py so the two cannot drift apart again.
#
# ARTICLE_OWN_ENGLISH: the article word plus the case words English needs when the
# article stands in an oblique case with no preposition of its own.
ARTICLE_OWN_ENGLISH = frozenset({
    "the", "of", "to", "for", "in", "with", "by", "from", "at", "on",
    "unto", "into", "upon", "a", "an", "o",
})
# ARTICLE_SUBSTANTIVAL: τό/τά/ὁ standing alone as a substantive. Also the
# article's own English — it is what bin S IS.
ARTICLE_SUBSTANTIVAL = frozenset({"one", "ones", "thing", "things"})
ARTICLE_STAYS = ARTICLE_OWN_ENGLISH | ARTICLE_SUBSTANTIVAL

_SLOT_NORM = re.compile(r"[^\w]")

# ── Lane ② (PN-star merged-verb): the pinned name roster + ONE splitter ────────
#
# Owned by the BUILD; scripts/audit_pn_star_verb_merge.py imports these rather
# than carrying copies (ruling-4 discipline). Predicate record:
# docs/tickets/TICKET_pn_star_fix.md (reviewer-ruled 2026-08-02).

try:
    sys.path.insert(0, str(Path(__file__).parent.parent))   # repo root
    from entity_resolution import norm_name as _norm_name, parse_tipnr as _parse_tipnr
except ImportError:                       # audit-only environments
    _norm_name = _parse_tipnr = None

_TIPNR_TXT = Path(__file__).parent.parent / "tipnr" / "TIPNR.txt"


def load_name_roster():
    """Name tokens from the PINNED vendored TIPNR (no database needed).

    MEASURED HAZARD (census 2026-08-02): TIPNR spelling PARTS include common
    English words — 'the', 'new', 'mount', 'queen' — so roster membership alone
    NEVER classifies a word as a name; pn_star_split adds the capitalization
    and stays-word legs.
    """
    if _parse_tipnr is None:
        raise RuntimeError("entity_resolution unavailable — no roster")
    import io
    with io.open(_TIPNR_TXT, encoding="utf-8", errors="replace") as f:
        ents = _parse_tipnr(f.read().splitlines())
    names = set()
    for e in ents:
        for sp in (e.get("spellings") or [e.get("head")]):
            if not sp:
                continue
            for part in re.split(r"[-\s]+", sp):
                n = _norm_name(part)
                if len(n) > 2:
                    names.add(n)
    return names


def _cap_printed(word):
    """First alphabetic character is printed uppercase."""
    for ch in word:
        if ch.isalpha():
            return ch.isupper()
    return False


def pn_star_split(eng, names):
    """(name_idx, other_idx) over eng.split() — which words are the NAME's own.

    A word counts as a name ONLY when all three legs hold:
      (a) its normalized form is in the pinned TIPNR roster,
      (b) it is printed capitalized (ABP prints proper nouns capitalized;
          a lowercase roster collision like 'the' never classifies), and
      (c) it is not an ARTICLE_STAYS word — sentence-initial 'The'/'Of' pass
          leg (b) and 'the' sits in the roster, so caps alone cannot carry it
          (amendment recorded in TICKET_pn_star_fix.md).
    Exposed (no underscore): the audit sizes on the real split — one splitter,
    never two.
    """
    name_idx, other_idx = [], []
    for gi, word in enumerate((eng or "").split()):
        bare = _SLOT_NORM.sub("", word)
        is_name = (bool(bare) and _norm_name is not None
                   and bare.lower() not in ARTICLE_STAYS
                   and _cap_printed(word)
                   and _norm_name(bare) in names)
        (name_idx if is_name else other_idx).append(gi)
    return name_idx, other_idx


def build_attestation_map(sources=None, min_verses=5):
    """RULING 10 (TICKET_509 §6j, 2026-08-01): base -> words ABP itself prints on it.

    Harvested from SINGLE-WORD English tokens ONLY — the attributions the page
    itself makes one-to-one. A multi-word token ("and heG1473", "his eyes?G3788")
    is a pooled attribution: which word belongs to which number is exactly the
    ambiguity this pass exists to repair, so pooled tokens prove nothing and are
    not harvested. Measured 2026-08-01: pooled harvest attested 'but'->G1473 in
    293 verses (all pooling defects — the single-token count is 1) and would have
    written δέ's 'but' onto a pronoun in Mat 7:3; single-token harvest reads
    'but'->G1161 at 366 and 'but'->G1473 at 1.

    A (base, word) pair counts only when it appears in >= min_verses DISTINCT
    VERSES. Default 5, set from the same measurement: defect singles reach 4
    ('and'->G1473), while every real pair checked sits at 15–55,000. The cost
    asymmetry rules the bias: a false refusal is the live status quo, a false
    write is a brand-new wrong card. The audit's --plan itemizes refusals that
    would pass at min_verses=1, so the threshold stays revisitable with data.

    BASE, not dotted, with the standing dotted-rule's reason stated: per-dotted
    evidence is too sparse to key on, and the guarded risk (English handed to a
    DIFFERENT WORD's slot) turns on base identity, not sense subdivisions — a
    dotted-only rendering can only cause a false refusal here, never a false write.

    SOURCE-layer numbers on both sides: the pass runs before the G1473->846
    pronoun retag, and so does this harvest, so map and pass speak the same layer.

    Returns {bare_base: frozenset(words)}. Owned by the BUILD; the audit script
    imports this function rather than carrying a copy (ruling-4 discipline).
    """
    seen = {}                                    # (base, word) -> set of verse keys
    for abbrev, chapter, verse, abp_words in iter_verses(*(sources or _abp_sources())):
        vkey = (abbrev, chapter, verse)
        for w in abp_words:
            english, raw_strongs = w[0], w[1]
            if not english or not raw_strongs or raw_strongs == "G*":
                continue
            base = raw_strongs[1:].split(".")[0]
            if not base:
                continue
            norms = [n for n in (_SLOT_NORM.sub("", word).lower()
                                 for word in english.split()) if n]
            if len(norms) != 1:
                continue          # pooled attribution — proves nothing, not harvested
            seen.setdefault((base, norms[0]), set()).add(vkey)
    ren = {}
    for (base, norm), verses in seen.items():
        if len(verses) >= min_verses:
            ren.setdefault(base, set()).add(norm)
    return {base: frozenset(words) for base, words in ren.items()}


def _slot_order(keep_idx: list, move_idx: list):
    """(keep_gpos, move_gpos) for a two-slot English move, or None to REFUSE.

    Extracted verbatim from _redistribute_pronoun_compounds, where it was written
    for the 2026-07-05 (P1) defect, so both passes decide this the same way rather
    than each carrying a copy. THE RULE: English may be split across two slots only
    when the kept words sit entirely BEFORE or entirely AFTER the moved run. Kept
    words on BOTH sides is a STRADDLE — two slots cannot hold three positions — and
    the caller must leave the phrase whole. The old hard-coded verb-first ordering
    flipped both non-after cases; that was the 204-verse (P1) defect.
    """
    if not keep_idx or not move_idx:
        return None
    if max(keep_idx) < min(move_idx):
        return 1, 2          # kept word(s) lead  ("his hand", "with our own")
    if min(keep_idx) > max(move_idx):
        return 2, 1          # moved run leads    ("will give heed to your", "But the")
    return None              # straddle           ("I beheld you", "the same things")


def _redistribute_pronoun_compounds(rows: list) -> None:
    """Symptom #2: ABP bundles a verb's English onto a PRONOUN slot, leaving the
    verb's own slot glossless — e.g. Gen 3:15 "will give heed to your" sits on
    σου/G4675 while τηρέω/G5083 is empty. Keep the pronoun's own word ("your") on
    the pronoun; move the rest ("will give heed to") to the adjacent empty slot;
    put the two into a NEW 2-word bracket.

    ORDER BY SOURCE, not a hard-coded verb-first (S9 (P1), 2026-07-05). The two
    greek_pos values follow where the kept pronoun sits in the SOURCE gloss:
      * kept word(s) entirely AFTER the moved run  -> verb=1, pronoun=2
        ("will give heed to your" — unchanged, the original case).
      * kept word(s) entirely BEFORE the moved run -> pronoun=1, verb=2
        ("his hand", not the old "hand his").
      * kept words STRADDLE the moved run          -> SKIP, leave the phrase whole
        ("I beheld you": "I" before, "you" after "beheld" — two slots can't hold
        both positions, so leaving it whole reads as the source). The old fixed
        verb-first flipped both non-after cases; that was the 204-verse (P1) defect.

    SURGICAL: fires only for a known-pronoun slot with a multi-word gloss whose
    very next slot is empty, real-Strong's, non-article, and (like the pronoun)
    currently bracket-free. Touches english/english_head/greek_pos/bracket_id
    ONLY — never strongs/strongs_base/is_pn. Runs BEFORE _split_compounds so it
    sees the original bundled gloss (split's one-word-per-slot pass mangles it).

    Row tuple (11 elts): 0:pos 1:eng 2:head 3:strongs 4:sbase 5:gpos 6:bid
                         7:italic 8:iw 9:sw 10:abp_pos
    """
    _NORM = re.compile(r"[^\w]")
    existing = [r[6] for r in rows if r[6] is not None]
    next_bid = (max(existing) + 1) if existing else 1

    for i in range(len(rows) - 1):
        eng, sbase = rows[i][1], rows[i][4]
        if sbase not in _PRONOUN_BASES or not eng or " " not in eng:
            continue
        if rows[i][6] is not None:                 # pronoun already bracketed → defer
            continue
        j = i + 1
        if rows[j][1]:                             # next slot must be empty
            continue
        sbj = rows[j][4]
        if not sbj or sbj in ("*", "") or sbj == _ARTICLE_BASE or rows[j][6] is not None:
            continue

        words = eng.split()
        keep_idx, move_idx = [], []
        for gi, word in enumerate(words):
            norm = _NORM.sub("", word).lower()
            (keep_idx if norm in _ENGLISH_PRONOUN_WORDS else move_idx).append(gi)
        if not keep_idx or not move_idx:
            continue

        # order the two slots by SOURCE position (see docstring); straddle -> leave whole
        order = _slot_order(keep_idx, move_idx)
        if order is None:
            continue                             # straddle ("I beheld you") -> leave whole
        keep_gpos, move_gpos = order

        keep_eng = " ".join(words[k] for k in keep_idx)
        move_eng = " ".join(words[k] for k in move_idx)
        bid = next_bid
        next_bid += 1

        ri, rj = rows[i], rows[j]
        # pronoun keeps its own word(s); greek_pos by source order
        rows[i] = (ri[0], keep_eng, _head_word(keep_eng), ri[3], ri[4],
                   keep_gpos, bid, ri[7], ri[8], ri[9], ri[10], ri[11], ri[12])
        # verb gets the moved phrase; greek_pos by source order
        rows[j] = (rj[0], move_eng, _head_word(move_eng), rj[3], rj[4],
                   move_gpos, bid, rj[7], rj[8], rj[9], rj[10], rj[11], rj[12])


def article_slot_split(eng: str):
    """(keep_idx, move_idx) over eng.split() — which words are the article's OWN.

    Punctuation-insensitive, so "(for" and "things," classify as their bare words.
    Exposed (no underscore) because the audit script reports on the real split
    rather than modelling it.
    """
    keep_idx, move_idx = [], []
    for gi, word in enumerate((eng or "").split()):
        norm = _SLOT_NORM.sub("", word).lower()
        (keep_idx if norm in ARTICLE_STAYS else move_idx).append(gi)
    return keep_idx, move_idx


def _redistribute_article_slot(rows: list, ren=None, refusals=None) -> None:
    """LANE A of the article-slot re-sweep: a word's English riding the bare
    article's slot, while the word's OWN slot sits beside it empty.

    ⚡ RULING 10 (TICKET_509 §6j, 2026-08-01) — THE POSITIVE PREDICATE. The
    2026-08-01 scratch rebuild proved the original neighbour test unsound: a blank
    neighbour can mean "not this word's number" (2Sa 12:9 — 'Uriah' written onto
    G846/αὐτός) or "its English was merged elsewhere" (Mat 20:22 — 'Jesus' written
    onto a δέ emptied by pooling). The write now requires ATTESTATION: EVERY moved
    word must be a rendering the ABP source itself prints on the target's number
    elsewhere in the corpus (>= 2 distinct verses), per the `ren` map from
    build_attestation_map. All words, never the head — _head_word picks the first
    non-article word, so possessives would ride coincidences. No map (ren=None)
    means NO WRITES: the safe failure is inertness, never an unvetted write.

    Every refusal is typed into `refusals` (list of (carrier_pos, neighbour_pos,
    neighbour_base, reason)) so the build and the audit can print what a passing
    run still refused — the §6i lesson that a gate must say what it permits.
    Reasons: 'star' (ruling 6), 'article' (ruling 8), 'bracketed' (⑤, own cycle),
    'unattested' (ruling 10), 'ambiguous' (ruling 10: BOTH neighbours attest the
    moved words, so the evidence cannot pick a slot — refuse rather than
    coin-flip); each WRITE is logged to the same list as 'WRITTEN',
    so the log is the pass's full decision record. A FILLED neighbour is not a
    candidate and is not logged — only blank-slot candidates it vetoed are. The
    audit's sizing separately itemizes rows refused ONLY by the >=2-verse
    threshold, so the threshold stays revisitable with data.

    Clicking that word served the article's card (ὁ/ἡ/τό) instead of its own —
    1Ki 9:26 "the city" is the archetype of the class, though that row is lane B
    (nothing to fill). Lane A is the repairable half: the number is already in the
    verse with a blank slot, so the English is handed back to it.

    THE RULE IS WORD CLASS, NEVER POSITION (ruling 3, 2026-07-31). The census over
    all 1,325 lane-A rows: 869 moved-run-leads, 373 whole-slot, 58 kept-words-lead,
    25 straddle. Prefix is not the rule, it is the rule's most common consequence —
    456 rows sit off it. So: move the words that are not the article's own, keep the
    ones that are, wherever they sit.

    WHAT IT REFUSES, and why each refusal is a ruling and not a guess:
      * STRADDLE — kept words either side of the moved run ("the same things",
        "for indeed the"). _slot_order refuses; two slots cannot hold three
        positions. 25 rows. Contiguous residue is NOT the test: 11 of these have
        it and are still wrong. Same defect class as (P1).
      * A '*' STAR NEIGHBOUR — 8 rows. A star slot is a PROPER-NOUN slot, and six
        of the eight carry possessives or function words ('his', 'so as', 'with
        his'), which are wrong to write there on their own terms. The two that DO
        carry a name (Gen 22:21 'Huz', Isa 46:13 'to Israel') are held for a
        landing after the PN-star merged-verb fix. This also leaves
        _split_pn_article_lump sole owner of the "Jesus the" + blank-star shape.
      * A BRACKETED slot either side — the bracket already groups that English.
      * A neighbour that is itself an article, or has no real number.

    WHOLE-SLOT MOVES leave the article with NO English (ruling 7, 373 rows). The
    pronoun pass refuses that case because a pronoun always renders in English; an
    article often does not, and a bare G3588 is an ordinary state throughout the
    corpus. If none of the English is the article's own, all of it belongs to the
    neighbour. Counted separately in the audit's --plan so the ruling stays
    revisitable instead of dissolving into the pass total.

    Partial moves put the pair in a NEW 2-word bracket with greek_pos by SOURCE
    order, exactly as _redistribute_pronoun_compounds does — the established
    mechanism for one English phrase spread across two Greek slots. Whole moves
    need no bracket: only one slot ends up holding text.

    Runs BESIDE the pronoun pass, before _split_compounds, so it sees the original
    bundled gloss. Touches english/english_head/greek_pos/bracket_id ONLY — never
    strongs/strongs_base/is_pn.

    Row tuple (13 elts): 0:pos 1:eng 2:head 3:strongs 4:sbase 5:gpos 6:bid
                         7:italic 8:iw 9:sw 10:abp_pos 11:morph 12:lemma
    """
    existing = [r[6] for r in rows if r[6] is not None]
    next_bid = (max(existing) + 1) if existing else 1

    def refuse(carrier_pos, n_pos, n_base, reason, moved=()):
        # (carrier_pos, neighbour_pos, neighbour_base, reason, moved_norms) — the
        # moved words ride along so the audit's --plan can re-test 'unattested'
        # entries against a min_verses=1 map (the threshold-only itemization).
        if refusals is not None:
            refusals.append((carrier_pos, n_pos, n_base, reason, tuple(moved)))

    for i, r in enumerate(rows):
        if r[4] != _ARTICLE_BASE or r[6] is not None:
            continue
        eng = (r[1] or "").strip()
        if not eng:
            continue
        keep_idx, move_idx = article_slot_split(eng)
        if not move_idx:
            continue                       # wholly the article's own English
        if keep_idx and _slot_order(keep_idx, move_idx) is None:
            continue                       # STRADDLE -> leave the phrase whole

        words = eng.split()
        moved_norms = [w for w in
                       (_SLOT_NORM.sub("", words[k]).lower() for k in move_idx) if w]

        vetted = []
        for cand in (i - 1, i + 1):
            if not (0 <= cand < len(rows)):
                continue
            n = rows[cand]
            if (n[1] or "").strip():
                continue                   # filled -> not a candidate (not logged)
            sb = n[4]
            if not sb or sb in ("*", ""):
                refuse(r[0], n[0], sb, "star", moved_norms)        # ruling 6
                continue
            if sb == _ARTICLE_BASE:
                refuse(r[0], n[0], sb, "article", moved_norms)     # ruling 8
                continue
            if n[6] is not None:
                refuse(r[0], n[0], sb, "bracketed", moved_norms)   # ⑤ own cycle
                continue
            # RULING 10 — the positive predicate: EVERY moved word must be an
            # ABP-attested rendering of THIS neighbour's number (single-word
            # page attributions, >=5 distinct verses, per the ren map), or the
            # write refuses. No map, no writes.
            attested = (ren or {}).get(sb, frozenset())
            if not moved_norms or any(w not in attested for w in moved_norms):
                refuse(r[0], n[0], sb, "unattested", moved_norms)  # ruling 10
                continue
            vetted.append(cand)
        if not vetted:
            continue
        if len(vetted) > 1:
            # BOTH neighbours attest the moved words — the evidence cannot say
            # which slot owns them, and a coin-flip is not a repair. Refuse both.
            for cand in vetted:
                refuse(r[0], rows[cand][0], rows[cand][4], "ambiguous", moved_norms)
            continue
        j = vetted[0]

        move_eng = " ".join(words[k] for k in move_idx)
        ri, rj = rows[i], rows[j]

        refuse(ri[0], rj[0], rj[4], "WRITTEN", moved_norms)

        if not keep_idx:
            # RULING 7: the whole slot belongs to the neighbour; article goes bare.
            rows[i] = (ri[0], None, None, ri[3], ri[4], ri[5], ri[6],
                       ri[7], ri[8], ri[9], ri[10], ri[11], ri[12])
            rows[j] = (rj[0], move_eng, _head_word(move_eng), rj[3], rj[4],
                       rj[5], rj[6], rj[7], rj[8], rj[9], rj[10], rj[11], rj[12])
            continue

        keep_gpos, move_gpos = _slot_order(keep_idx, move_idx)
        keep_eng = " ".join(words[k] for k in keep_idx)
        bid = next_bid
        next_bid += 1
        rows[i] = (ri[0], keep_eng, _head_word(keep_eng), ri[3], ri[4],
                   keep_gpos, bid, ri[7], ri[8], ri[9], ri[10], ri[11], ri[12])
        rows[j] = (rj[0], move_eng, _head_word(move_eng), rj[3], rj[4],
                   move_gpos, bid, rj[7], rj[8], rj[9], rj[10], rj[11], rj[12])


def _redistribute_pn_star_merge(rows: list, ren=None, names=None,
                                refusals=None) -> None:
    """Lane ② — the PN-star merged-verb class, BOTH orientations (predicate
    reviewer-ruled 2026-08-02, docs/tickets/TICKET_pn_star_fix.md; detector
    scripts/audit_pn_star_verb_merge.py, 4,996 source-side rows).

    ABP glues a proper-noun star chunk and an adjacent content word's English
    into one cell; _split_compounds skips star slots, so the build never
    redistributed it:

      Class A — the STAR carries the merged English, a numbered neighbour is
        blank: Mat 27:26 "scourging Jesus,G* G5417". Split: roster-name words
        stay on the star; the moved run goes to the blank neighbour, gated by
        RULING-10 ATTESTATION (every moved word page-attested for that number,
        >=5 distinct verses) — same gate, same map as the article pass.
      Class B — the NUMBER carries it, the star sits empty: Mat 26:1
        "Jesus finishedG5055 G3588 G*". A star has no number to attest against,
        so the evidence runs NEGATIVE: every moved word must be (a) a pinned-
        roster name, (b) printed capitalized, (c) NOT an ARTICLE_STAYS word
        (all three via pn_star_split), and (d) NOT page-attested for the
        CARRIER's number — a word ABP itself prints on that number elsewhere
        ("of DavidG1138") is no evidence of a merge. Leg (d) is what keeps
        roster collisions ('the', 'new', 'mount', 'queen') off name chips.
        KEPT words stay unexamined by ruling (2026-08-02): they make no new
        claim — they stay on the slot they already occupied.

    Adjacency is NOT the discriminator (Gen 23:19 "Abraham entombedG2290 G*
    SarahG*" is adjacent AND genuine — the reverted-guard lesson); whether the
    carrier holds a name is, and the gates above are what "holds a name" means.

    Straddles refuse (_slot_order — two slots cannot hold three positions).
    Writes use the pronoun-pass mechanism verbatim: a NEW 2-slot bracket,
    greek_pos by source (English) order. In class B every slot between carrier
    and star is blank by construction (the carrier walk crosses only blank
    slots), so the pair renders clean even when non-adjacent.

    ren=None or names=None leaves the pass INERT — with no attestation map
    class B's negative gate (d) cannot be checked, so the safe failure is zero
    writes, never unvetted ones. Every decision is typed into `refusals` as
    (class, carrier_pos, neighbour_pos, neighbour_base, reason, moved_norms):
    WRITTEN / no-name / all-names / straddle / bracketed / star / star-carrier
    / unattested / ambiguous / carrier-attested-name. 'no-name' rows are the
    B2/gentilic residue — lane ③'s eyeball list, reported never dropped.

    Runs AFTER _redistribute_article_slot (both write only into still-blank
    slots; order pins which pass wins a shared candidate) and BEFORE
    _split_compounds (must see the original bundled gloss). Touches
    english/english_head/greek_pos/bracket_id ONLY — never
    strongs/strongs_base/is_pn; the star keeps its '*' for import_tipnr.

    Row tuple (13 elts): 0:pos 1:eng 2:head 3:strongs 4:sbase 5:gpos 6:bid
                         7:italic 8:iw 9:sw 10:abp_pos 11:morph 12:lemma
    """
    if ren is None or names is None:
        return
    existing = [r[6] for r in rows if r[6] is not None]
    next_bid = (max(existing) + 1) if existing else 1

    def log(cls, c_pos, n_pos, n_base, reason, moved=()):
        if refusals is not None:
            refusals.append((cls, c_pos, n_pos, n_base, reason, tuple(moved)))

    def norms(words, idxs):
        return [w for w in (_SLOT_NORM.sub("", words[k]).lower() for k in idxs)
                if w]

    def write_pair(keep_i, move_j, keep_idx, move_idx, words):
        nonlocal next_bid
        keep_gpos, move_gpos = _slot_order(keep_idx, move_idx)
        keep_eng = " ".join(words[k] for k in keep_idx)
        move_eng = " ".join(words[k] for k in move_idx)
        bid = next_bid
        next_bid += 1
        ri, rj = rows[keep_i], rows[move_j]
        rows[keep_i] = (ri[0], keep_eng, _head_word(keep_eng), ri[3], ri[4],
                        keep_gpos, bid, ri[7], ri[8], ri[9], ri[10], ri[11], ri[12])
        rows[move_j] = (rj[0], move_eng, _head_word(move_eng), rj[3], rj[4],
                        move_gpos, bid, rj[7], rj[8], rj[9], rj[10], rj[11], rj[12])

    for i in range(len(rows)):
        r = rows[i]
        if r[4] != "*":
            continue
        eng = (r[1] or "").strip()

        if eng:
            # ── class A: the star carries the merged English ──
            if " " not in eng:
                continue
            if r[6] is not None:
                log("A", r[0], None, "", "bracketed")
                continue
            words = eng.split()
            name_idx, other_idx = pn_star_split(eng, names)
            moved_norms = norms(words, other_idx)
            if not name_idx:
                log("A", r[0], None, "", "no-name", moved_norms)
                continue
            if not other_idx:
                log("A", r[0], None, "", "all-names")
                continue
            if _slot_order(name_idx, other_idx) is None:
                log("A", r[0], None, "", "straddle", moved_norms)
                continue
            vetted = []
            for cand in (i - 1, i + 1):
                if not (0 <= cand < len(rows)):
                    continue
                n = rows[cand]
                if (n[1] or "").strip():
                    continue                    # filled -> not a candidate
                sb = n[4]
                if not sb or sb in ("*", ""):
                    log("A", r[0], n[0], sb, "star", moved_norms)
                    continue
                if n[6] is not None:
                    log("A", r[0], n[0], sb, "bracketed", moved_norms)
                    continue
                attested = ren.get(sb, frozenset())
                if not moved_norms or any(w not in attested for w in moved_norms):
                    log("A", r[0], n[0], sb, "unattested", moved_norms)
                    continue
                vetted.append(cand)
            if not vetted:
                continue
            if len(vetted) > 1:
                for cand in vetted:
                    log("A", r[0], rows[cand][0], rows[cand][4], "ambiguous",
                        moved_norms)
                continue
            j = vetted[0]
            log("A", r[0], rows[j][0], rows[j][4], "WRITTEN", moved_norms)
            write_pair(i, j, name_idx, other_idx, words)
            continue

        # ── class B: the star is empty; the nearest English is the carrier ──
        if r[6] is not None:
            continue            # bracketed star (1Sa 25:42 shape) — ⑤/artifact land
        left = i - 1
        while left >= 0 and not (rows[left][1] or "").strip():
            left -= 1
        right = i + 1
        while right < len(rows) and not (rows[right][1] or "").strip():
            right += 1
        c = None
        if left >= 0 and " " in (rows[left][1] or "").strip():
            c = left
        elif right < len(rows) and " " in (rows[right][1] or "").strip():
            c = right
        if c is None:
            continue                            # no multi-word carrier: not the class
        carrier = rows[c]
        ceng = (carrier[1] or "").strip()
        csb = carrier[4]
        if not csb or csb in ("*", ""):
            log("B", carrier[0], r[0], csb, "star-carrier")
            continue                            # chained stars: class A owns the English
        if carrier[6] is not None:
            log("B", carrier[0], r[0], csb, "bracketed")
            continue
        words = ceng.split()
        name_idx, other_idx = pn_star_split(ceng, names)
        moved_norms = norms(words, name_idx)
        if not name_idx:
            log("B", carrier[0], r[0], csb, "no-name")       # B2 residue, lane ③
            continue
        if not other_idx:
            log("B", carrier[0], r[0], csb, "all-names", moved_norms)
            continue
        if _slot_order(other_idx, name_idx) is None:
            log("B", carrier[0], r[0], csb, "straddle", moved_norms)
            continue
        attested = ren.get(csb, frozenset())
        if any(w in attested for w in moved_norms):
            # the page itself prints this word on the carrier's number — the
            # legitimate-genitive / roster-collision refusal (gate (d))
            log("B", carrier[0], r[0], csb, "carrier-attested-name", moved_norms)
            continue
        log("B", carrier[0], r[0], csb, "WRITTEN", moved_norms)
        write_pair(c, i, other_idx, name_idx, words)


# ── Folded post-build repairs (the former fix_*.py chain) ──────────────────────
# These six transforms used to run as standalone scripts AFTER the rebuild (see the
# CLAUDE.md "Words rebuild checklist"). Each is a per-verse, shape-keyed, re-runnable
# repair, so it folds into the single build pass here — applied in the SAME relative
# order the checklist used. The standalone scripts are kept as idempotent re-appliers
# and read-only audit twins; on a fresh build they now find 0 rows to change (that 0
# is itself the faithfulness check). strongs_base is still BARE at this stage (the 'G'
# prefix is added by _prefix_base at INSERT), so these match on bare numbers.
#
# Row tuple (13 elements here): 0:pos 1:english 2:english_head 3:strongs 4:strongs_base
#   5:greek_pos 6:bracket_id 7:italic 8:italic_words 9:smcap_words 10:abp_pos 11:morph 12:lemma

_TRAIL_PUNCT = re.compile(r"[.,;:!?·)]+$")   # ) added 2026-07-05 (paren-edge, S9 fix e-#1; 0-row diff — all `)` already position-last)


def _italic_flag(head, iw_str):
    """italic=1 iff the head/display word is in the italic_words set (mirrors
    build_verse_words + fix_lord_subject.italic_flag)."""
    iset = {x for x in (iw_str or "").split(",") if x}
    return 1 if head and head.lower() in iset else 0


def _bracket_punct_float(rows: list) -> None:
    """Fold of fix_bracket_punct.py — float trailing clause punctuation within each
    bracket group onto the group's position-last displayed word, so chip mode reads
    cleanly ('[you? scrutinizes]' -> 'you scrutinizes?'). english column only."""
    by_bid: dict = {}
    for r in rows:
        if r[6] is not None:
            by_bid.setdefault(r[6], []).append(r[0])
    pos_to_idx = {r[0]: i for i, r in enumerate(rows)}
    for positions in by_bid.values():
        members = [rows[pos_to_idx[p]] for p in sorted(positions)]
        ti = None
        for k in range(len(members) - 1, -1, -1):
            t = (members[k][1] or "").strip()
            if t and _TRAIL_PUNCT.sub("", t) != "":
                ti = k
                break
        if ti is None:
            continue
        trailing = ""
        pending: dict = {}                 # position -> new english
        for k, w in enumerate(members):
            if k == ti:
                continue
            t = (w[1] or "").strip()
            if not t:
                continue
            if _TRAIL_PUNCT.sub("", t) == "":           # standalone punct token
                trailing += t
                pending[w[0]] = ""
                continue
            m = _TRAIL_PUNCT.search(t)
            if m:
                trailing += m.group()
                pending[w[0]] = t[: m.start()].rstrip()
        if not trailing:
            continue
        tw = members[ti]
        pending[tw[0]] = (tw[1] or "").rstrip() + trailing
        for p, new_eng in pending.items():
            i = pos_to_idx[p]
            rows[i] = (rows[i][0], new_eng) + rows[i][2:]


# ── g1473-gloss retag (fold of fix_g1473_gloss.py) ─────────────────────────────
_SU_SING = {"N": "4771", "V": "4771", "G": "4675", "D": "4671", "A": "4571"}   # σύ
_SU_PLUR = {"N": "5210", "G": "5216", "D": "5213", "A": "5209"}                # ὑμεῖς
_HEMEIS  = {"N": "2249", "G": "2257", "D": "2254", "A": "2248"}                # ἡμεῖς


def _g1473_case_num(morph):
    """(case, number) from a pronoun morph — CATSS 'RP.GS' / Robinson 'P-2GS'."""
    if not morph:
        return (None, None)
    m = morph.strip()
    if "." in m:
        tail = m.split(".", 1)[1]
    elif "-" in m:
        seg = m.split("-")
        tail = seg[1] if len(seg) > 1 else ""
        if tail[:1] in "123":
            tail = tail[1:]
    else:
        return (None, None)
    case = tail[0] if tail and tail[0] in "NVGDA" else None
    num = tail[1] if len(tail) > 1 and tail[1] in "SPD" else None
    return (case, num)


def _g1473_is_pron_morph(morph):
    """True/False if the morph denotes a pronoun (CATSS R*, Robinson P-/F-/S-);
    None if unknown."""
    if not morph:
        return None
    m = morph.strip()
    if "." in m:
        return m[0] == "R"
    if "-" in m:
        return m[0] in "PFS"
    return m and m[0] in "RPFS"


def _g1473_target(gloss_bucket, morph):
    """ABP gloss person (contradicting 1st-singular) + morph case/number -> the
    case-split (new_bare_base, lemma) or (None, None)."""
    case, num = _g1473_case_num(morph)
    if gloss_bucket == "3P":                            # αὐτός, all cases
        return ("846", "αὐτός")
    if gloss_bucket == "2P":                            # σύ (sing) / ὑμεῖς (plur)
        if case is None or num is None:
            return (None, None)
        n = (_SU_PLUR if num == "P" else _SU_SING).get(case)
        return (n, "σύ") if n else (None, None)
    if gloss_bucket == "1P":                            # ἡμεῖς
        if case is None:
            return (None, None)
        n = _HEMEIS.get(case)
        return (n, "ἐγώ") if n else (None, None)
    return (None, None)


def _g1473_gloss_retag(rows: list) -> None:
    """Fold of fix_g1473_gloss.py — residual ἐγώ/1473 slots whose ABP gloss is a
    DIFFERENT person (he/you/we) get the correct case-split number from gloss+morph
    (the un-fixed tail of pronoun correction). A consistent 'I/me/my', a reflexive
    '-self', or a 1P/2P slot with no parseable morph case+number is left untouched —
    never guessed. Touches strongs / strongs_base / lemma only."""
    if _G1473_BUCKET is None:                           # lxx_align unavailable
        return
    for i, r in enumerate(rows):
        if r[4] != "1473":
            continue
        gw = _g1473_last(r[1] or "")
        if gw.endswith("self") or gw.endswith("selves"):
            continue
        eb = _G1473_BUCKET.get(gw)
        if eb is None or eb == "1S":                    # no cue, or consistent → leave
            continue
        if _g1473_is_pron_morph(r[11]) is False:        # morph says not a pronoun → suspect
            continue
        new_base, lemma = _g1473_target(eb, r[11])
        if new_base is None:
            continue
        # strongs (3) + strongs_base (4) -> bare new number; lemma (12) -> new lemma
        rows[i] = r[:3] + (new_base, new_base) + r[5:12] + (lemma,)


# ── LORD-subject dual-ordering (fold of fix_lord_subject.py) ───────────────────
_LS_ARTICLES = ("the", "a", "an")


def _ls_bare(s):
    return re.sub(r"[^\w]", "", s or "").lower()


def _ls_prefix_split(eng):
    """'(the) LORD <rest...>' (LORD at the head, >=1 word after) -> (move, keep);
    else None (incl. wrapped 'May the LORD add' — a word before LORD)."""
    parts = eng.split()
    i = 0
    while i < len(parts) and _ls_bare(parts[i]) in _LS_ARTICLES:
        i += 1
    if i >= len(parts) or _ls_bare(parts[i]) != "lord":
        return None
    move, keep = parts[: i + 1], parts[i + 1:]
    if not keep:
        return None
    return " ".join(move), " ".join(keep)


def _lord_subject_split(rows: list) -> None:
    """Fold of fix_lord_subject.py (dual-ordering pilot #1) — '(the) LORD <verb...>'
    bundled on the verb with an adjacent EMPTY, bracket-free κύριος/2962 slot: move
    'the LORD' to the κύριος slot (greek_pos 1, reads first), keep the verb on its
    slot (greek_pos 2), bind both in a NEW per-verse bracket. Positions never move,
    so the as-printed INTERLINEAR = verb · the LORD (source order, LORD clickable ->
    2962) while PROSE and CHIP read "the LORD verb" (chip took English order and
    dropped bracket marks 2026-07-04, 9ff47f00 / 7b7fc505). Mirrors _redistribute_pronoun_compounds. Touches english / head /
    greek_pos / bracket_id / italic / italic_words only."""
    pos_to_idx = {r[0]: i for i, r in enumerate(rows)}
    existing = [r[6] for r in rows if r[6] is not None]
    next_bid = (max(existing) + 1) if existing else 1
    for i, r in enumerate(rows):
        eng = r[1] or ""
        if r[6] is not None or " " not in eng or "lord" not in eng.lower():
            continue
        if r[4] == "2962":
            continue
        split = _ls_prefix_split(eng)
        if not split:
            continue
        move, keep = split
        bj = pos_to_idx.get(r[0] + 1)                   # adjacent next slot
        if bj is None:
            continue
        b = rows[bj]
        if (b[1] or "").strip() != "" or b[4] != "2962" or b[6] is not None:
            continue
        src_iw = {_ls_bare(x) for x in (r[8] or "").split(",") if x}
        b_iw = ",".join(w for w in move.split() if _ls_bare(w) in src_iw)   # "the" rides w/ LORD
        a_iw = ",".join(w for w in keep.split() if _ls_bare(w) in src_iw)
        b_head, a_head = _head_word(move), _head_word(keep)
        bid = next_bid
        next_bid += 1
        # κύριος slot (b): "the LORD", reads first
        rows[bj] = (b[0], move, b_head, b[3], b[4], 1, bid,
                    _italic_flag(b_head, b_iw), b_iw) + b[9:]
        # verb slot (r): keeps the verb gloss, reads second
        rows[i] = (r[0], keep, a_head, r[3], r[4], 2, bid,
                   _italic_flag(a_head, a_iw), a_iw) + r[9:]


# ── function-word noun-relocate (fold of fix_funcword_subject.py, all rounds) ──
_FW_PREP = {
    "1722", "1519", "1537", "575", "4314", "1909", "2596", "3326", "1223",
    "5259", "5228", "3844", "4012", "1799", "1715", "3694", "561", "1726",
    "630", "1838", "3936",
}
_FW_HOSTS = {"3588"} | _FW_PREP
_FW_IDIOM_ORPHANS = {"4383", "5034"}      # πρόσωπον "in front", τάχος "quickly"
_FW_EXTRA = {
    "me", "him", "them", "us", "thee", "thy", "thine", "mine", "whom", "whose",
    "one", "ones", "thing", "things", "both", "who", "which", "what", "all",
    "any", "some", "each", "every", "other", "others", "same", "such",
    "whoever", "whatever", "anyone", "none",
}
_FW_SKIP_HEADS = set(_FUNCTION_WORDS) | set(_HEAD_STOP) | _FW_EXTRA


def _fw_singular(w):
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 4 and w.endswith(("ses", "xes", "zes", "ches", "shes")):
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def _fw_derive_head(english):
    for tok in reversed((english or "").split()):
        b = _ls_bare(tok)
        if b and b not in _FW_SKIP_HEADS:
            return b
    return None


def _fw_pos(morph):
    if not morph:
        return None
    c = morph.lstrip("-")[:1].upper()
    return c if c.isalpha() else None


def _funcword_noun_relocate(rows: list, lex: dict) -> None:
    """Fold of fix_funcword_subject.py (rounds 1-3: --include-idioms
    --include-bracketed) — a real noun's English bundled onto an adjacent
    function-word slot (article/preposition) while the noun's OWN slot sits empty:
    relocate the English onto the noun slot, blank the function word. One of the two
    adjacent slots is always empty, so the visible word sequence is unchanged — only
    WHICH Strong's each word attaches to. In a shared bracket, carry the host's
    greek_pos to the noun so prose order holds. english / head / italic /
    italic_words (+ greek_pos in-bracket) only.

    NOTE vs the standalone script: at build time a proper-noun orphan is still '*'
    (import_tipnr runs later), so the script's is_pn fallback can never fire here —
    its concrete-noun targets are morph POS=N, so the morph test alone is faithful."""
    pos_to_idx = {r[0]: i for i, r in enumerate(rows)}

    def orphan_base(nb, host_bid):
        if not nb or (nb[1] or "").strip() != "":       # must be empty
            return None
        if nb[6] != host_bid:                            # same bracket context
            return None
        sb = nb[4]
        if not sb or sb in ("*", "", "3588") or sb in _FW_HOSTS:
            return None
        base = sb.split(".")[0]
        if base in _FW_IDIOM_ORPHANS:                    # known nouns (morph gate redundant)
            return base
        if _fw_pos(nb[11]) == "N":
            return base
        return None

    for i, r in enumerate(rows):
        if r[4] not in _FW_HOSTS or not (r[1] and r[1].strip()):
            continue
        head = _fw_derive_head(r[1])
        if not head:
            continue
        host_bid = r[6]
        chosen = None
        for delta in (1, -1):
            nj = pos_to_idx.get(r[0] + delta)
            if nj is None:
                continue
            nb = rows[nj]
            base = orphan_base(nb, host_bid)
            d = lex.get(base, set()) if base else set()
            if base and (head in d or _fw_singular(head) in d):
                chosen = (nj, nb)
                break
        if not chosen:
            continue
        nj, nb = chosen
        moved = r[1]
        new_head = _head_word(moved)
        if not new_head or _ls_bare(new_head) in _FW_SKIP_HEADS:
            new_head = head
        if host_bid is not None:                         # in-bracket: carry host greek_pos
            rows[nj] = (nb[0], moved, new_head, nb[3], nb[4], r[5], nb[6],
                        r[7], r[8]) + nb[9:]
        else:
            rows[nj] = (nb[0], moved, new_head, nb[3], nb[4], nb[5], nb[6],
                        r[7], r[8]) + nb[9:]
        # function-word slot goes empty (keeps its OWN strongs + greek_pos + bracket_id)
        rows[i] = (r[0], None, None, r[3], r[4], r[5], r[6], 0, "") + r[9:]


# ── LORD-oath formula (fold of fix_lord_oath.py) ───────────────────────────────
_OATH_RE = re.compile(r"^(the [Ll][Oo][Rr][Dd])\s+(.*)$")


def _oath_head(eng):
    for w in re.sub(r"[^\w ]", " ", eng or "").split():
        if w.lower() not in ("the", "a", "an", "as"):
            return w
    return (eng or "").split()[0] if eng else None


def _lord_oath_fix(rows: list) -> None:
    """Fold of fix_lord_oath.py — 'As the LORD lives' oath (chay-YHWH): the reorder
    put 'As' on κύριος/2962 and 'the LORD lives' on ζάω/2198. Move 'the LORD' onto
    the κύριος chip -> 'As the LORD' | 'lives,'. Reading order + positions unchanged.
    english / head only."""
    pos_to_idx = {r[0]: i for i, r in enumerate(rows)}
    for i, r in enumerate(rows):
        if r[4] != "2962" or (r[1] or "").strip().lower() != "as":
            continue
        nj = pos_to_idx.get(r[0] + 1)
        if nj is None:
            continue
        nb = rows[nj]
        if nb[4] != "2198":
            continue
        m = _OATH_RE.match(nb[1] or "")
        if not m:
            continue
        det, remainder = m.group(1), m.group(2)          # "the LORD", "lives,"
        new_kyrios = f"{r[1].strip()} {det}"               # "As the LORD"
        rows[i] = (r[0], new_kyrios, det.split()[1]) + r[3:]
        rows[nj] = (nb[0], remainder, _oath_head(remainder)) + nb[3:]


# ── Greek-numeral gloss fill (fold of fix_abp_numerals.py) ─────────────────────
# ABP spells some numbers as Greek numeral LETTERS (χ ξ ϛ = 600 60 6, e.g. 666 in
# Rev 13:18), each parked at a dotted Strong's whose base is an unrelated word. The
# numeric gloss came across blank, so the reader dropped those words and the number
# vanished. These dotted codes mean the same numeral wherever they occur, so fill the
# digit by code (english only; leaves a real gloss alone). Greek letter side: pinned
# in build_dotted_lexicon.py so the chip's Greek line shows χ/ξ/ϛ.
_NUMERAL_GLOSS = {
    "5462.1": "600",   # χ
    "3577.2": "60",    # ξ
    "2193.2": "6",     # ϛ
}


def _numeral_gloss_fill(rows: list) -> None:
    """Fold of fix_abp_numerals.py — fill the digit for ABP's Greek-numeral words
    when their gloss is blank or bare punctuation. strongs (idx 3) is the shape key;
    english (idx 1) / head (idx 2) only. Re-runnable: a filled gloss won't re-fill."""
    for i, r in enumerate(rows):
        digit = _NUMERAL_GLOSS.get(r[3])
        if digit and not (r[1] or "").strip(" .,:;·"):
            rows[i] = (r[0], digit, digit) + r[3:]


# ── greek_pos backfill (fold of fix_greek_pos_gaps.py) ─────────────────────────
def _greek_pos_backfill(rows: list) -> None:
    """Fold of fix_greek_pos_gaps.py — a bracketed gloss word with NULL greek_pos
    inherits the nearest PRECEDING numbered word's greek_pos (else the next), so
    prose keeps it next to the word it was split from. greek_pos column only."""
    by_bid: dict = {}
    pos_to_idx = {r[0]: i for i, r in enumerate(rows)}
    for r in rows:
        if r[6] is not None:
            by_bid.setdefault(r[6], []).append(r[0])
    updates: dict = {}                     # position -> new greek_pos
    for positions in by_bid.values():
        members = [rows[pos_to_idx[p]] for p in sorted(positions)]
        last = None
        for w in members:
            if w[5] is not None:
                last = w[5]
            elif (w[1] or "").strip() and last is not None:
                updates[w[0]] = last
        nxt = None
        for w in reversed(members):
            if w[5] is not None:
                nxt = w[5]
            elif (w[1] or "").strip() and w[0] not in updates and nxt is not None:
                updates[w[0]] = nxt
    for p, gp in updates.items():
        i = pos_to_idx[p]
        rows[i] = rows[i][:5] + (gp,) + rows[i][6:]


def _strip_italic_heads(rows: list) -> None:
    """Final pass: a slot's search head must be its OWN word, never a translator-
    ADDED (italic) one. ABP marks added words italic; an added word has no Greek
    behind it, so letting it become the head mislabels the Greek word in the
    Word-study finder — 'take favor' (favor italic) made λαμβάνω/G2983 surface
    under a search for "favor". Recompute the head skipping italics for any
    multi-word gloss that carries italic markings; _head_word falls back to the
    plain pick when every content word is added, so bare article slots are left
    exactly as before. Touches english_head (idx 2) ONLY — never strongs/italic.
    Re-runnable: a row already on its own word won't change."""
    for i, r in enumerate(rows):
        eng, iw = r[1], r[8]
        if not eng or " " not in eng or not iw:
            continue
        italic_set = {w.strip().lower() for w in iw.split(",") if w.strip()}
        if not italic_set:
            continue
        new_head = _head_word(eng, italic_set)
        if new_head != r[2]:
            rows[i] = r[:2] + (new_head,) + r[3:]


def _star_name_heads(rows: list) -> None:
    """RC-1: a star/PN slot's search head prefers the capitalized NAME over a
    trailing common word ("Hezekiah said," -> hezekiah, "Bashan area." ->
    bashan) so the surface-keyed Strong's backfill (import_tipnr) looks up the
    name, not the tail. Scoped to strongs='*' ONLY — content slots keep the
    existing last-word pick (JP-ruled 2026-07-16; the 14,938-row measurement
    proved a blanket rule rewrites correct heads). Runs LAST in the repair
    chain so it sees the final English of every star row. Touches english_head
    (idx 2) only; re-runnable."""
    for i, r in enumerate(rows):
        if r[3] != "*" or not r[1] or " " not in r[1]:
            continue
        new_head = _head_word(r[1], prefer_name=True)
        if new_head and new_head != r[2]:
            rows[i] = r[:2] + (new_head,) + r[3:]


def build_verse_words(abp_words: list, bh_rows: list, lex: dict = None,
                      ren: dict = None, article_refusals: list = None,
                      names: set = None, pn_star_refusals: list = None,
                      bh_match_english: list = None, split_refuse: bool = True,
                      split_refusals: list = None) -> list:
    """
    Combine ABP word list with BH metadata.
    Bracket groups and reading order within brackets come from ABP position
    numbers ([1...2...3...]) — opens/closes bracket flags drive bracket_id.

    Row tuple (13 elements during processing, 12 returned):
      pos, english, english_head, strongs, strongs_base, greek_pos,
      bracket_id, italic, italic_words, smcap_words  [+ abp_pos (idx 10) stripped on
      return; morph (idx 11) + lemma (idx 12) kept as the final two columns].
      morph/lemma pin to the slot's OWN Greek word — they ride along by index
      through the reorder passes (which redistribute ENGLISH, never the Greek slot).

    abp_words tuples may be 5-wide (eng, raw, abp_pos, opens, closes) or 7-wide
    (… + morph, lemma) when apply_pronoun_corrections ran first; both are accepted.

    bh_match_english (edition-upgrade DESIGN §9.43): None = today's behaviour exactly.
    When given — one English string per abp_word, same order — bh_lookup matches the
    BibleHub row on THAT English instead of the word's own. Derivation A passes the OLD
    English here when building the FEED row set, so greek_pos / italic_words /
    smcap_words come from the same BibleHub rows as today (§9.29). Nothing else changes.
    """
    used: set = set()
    rows: list = []
    pos = 0
    bid = 0
    in_bracket = False

    if bh_match_english is not None and len(bh_match_english) != len(abp_words):
        raise ValueError("bh_match_english must have one entry per abp_word")
    for w_idx, w in enumerate(abp_words):
        english, raw_strongs, abp_pos, opens_bracket, closes_bracket = w[:5]
        bh_eng = english if bh_match_english is None else bh_match_english[w_idx]
        w_morph = w[5] if len(w) > 5 else None     # aligned morph (None if not anchor-matched)
        w_lemma = w[6] if len(w) > 6 else None     # aligned Greek lemma (None likewise)
        if raw_strongs is None:
            strongs = ""
            sbase   = ""
            gpos, iw, sw = None, "", ""
        elif raw_strongs == "G*":
            strongs = "*"
            sbase   = "*"
            gpos, iw, sw = None, "", ""
        else:
            # Keep strongs/sbase BARE here — bh_lookup() and the lexicon index
            # match on bare numbers. The 'G' prefix is re-applied to strongs_base
            # at INSERT time (see module-level _prefix_base). Do NOT prefix here or the
            # internal matching against lex/bh bare keys breaks.
            strongs = raw_strongs[1:]
            sbase   = strongs.split(".")[0]
            gpos, iw, sw = bh_lookup(bh_rows, used, sbase, normalize(bh_eng))

        # The bracket chip's superscript IS the source's ABP position number (ee84aa0:
        # "gpos superscripts show English reading order"). abp_pos is non-None only for
        # bracketed source tokens, so this makes the source number authoritative there
        # (fixing the cases where the BibleHub gpos disagreed with the source) while
        # non-bracketed words keep their BH gpos.
        if abp_pos is not None:
            gpos = abp_pos

        # Bracket state machine driven by ABP [/] markers
        if opens_bracket and not in_bracket:
            bid += 1
            in_bracket = True

        if in_bracket:
            bracket_id = bid
        else:
            bracket_id = None

        if closes_bracket:
            in_bracket = False

        # Malformed bracket (ABP feed defect): a ']' that closes with no matching '['.
        # bracket_id is still None here, yet abp_pos carries the source's reading-order
        # digit. Left alone, _prefix_base drops greek_pos on the un-bracketed slots and
        # the digit order is lost — the words freeze in raw Greek order (Mat 21:19
        # "dried up immediately the fig-tree" for source "1immediately 2the 3fig-tree
        # 4dried up"). Fix: tag the closer + the contiguous run of preceding digit-
        # carrying slots as a real bracket, so greek_pos survives _prefix_base and the
        # reader / v2 order by it (and float the trailing '.' to the reading-last word).
        # Word POSITIONS never move — only bracket_id/greek_pos. A BARE stray ']' (no
        # digit — Zec 10:3 "I visit]") has abp_pos None and is skipped. Pre-registered
        # to EXACTLY 3 verses by scripts/scan_malformed_brackets.py (Mat 21:19,
        # 1Ch 22:15, Job 24:19); cert S10 word-side follow-up.
        if closes_bracket and bracket_id is None and abp_pos is not None:
            bid += 1
            bracket_id = bid
            k = len(rows) - 1
            while k >= 0 and rows[k][10] is not None and rows[k][6] is None:
                rows[k] = rows[k][:6] + (bid,) + rows[k][7:]
                k -= 1

        english_head = _head_word(english) if english else None
        display      = english_head or (english if english and " " not in english else None)
        italic_set   = set(iw.split(",")) if iw else set()
        italic       = 1 if (display and display.lower() in italic_set) else 0

        # 11th element (abp_pos) is temporary — stripped before return
        rows.append((
            pos, english or None, english_head,
            strongs, sbase, gpos, bracket_id, italic,
            iw if iw else "", sw if sw else "",
            abp_pos, w_morph, w_lemma,
        ))
        pos += 1

    _redistribute_pronoun_compounds(rows)
    # ORDER IS LOAD-BEARING: _redistribute_article_slot must run AFTER any pass that
    # fills a blank slot, because it only writes into a slot that is still empty. Pro
    # 15:19 slot 6 'ways of the' is the pinned witness — its neighbour is blank in the
    # SOURCE but filled by build time, so the pass correctly declines it. Move this
    # call earlier in the chain and rows like it silently start being written into
    # slots that already hold English. Verified refusal, not a theory: the audit
    # counts it by slot (TICKET_509 §6f).
    # ren = build_attestation_map()'s ruling-10 map; None leaves the pass INERT
    # (zero writes) — the safe failure is inertness, never an unvetted write.
    _redistribute_article_slot(rows, ren, article_refusals)   # lane A hand-back
    # Lane ② (PN-star merged-verb, both orientations). AFTER the article pass —
    # both write only into still-blank slots, so run order pins which pass wins
    # a shared candidate — and BEFORE _split_compounds (original bundled gloss).
    # ren+names both required; either missing leaves the pass INERT (zero writes).
    _redistribute_pn_star_merge(rows, ren, names, pn_star_refusals)
    if lex:
        # ren: the helper refusal's attested words; split_refuse / split_refusals: DESIGN 9.302
        _split_compounds(rows, lex, ren=ren, refuse_helpers=split_refuse, refusals=split_refusals)
        _fix_backwards_pairing(rows, lex)
    _split_pn_article_lump(rows)

    # Folded post-build repairs (formerly the fix_*.py chain), in the CLAUDE.md
    # checklist's relative order: bracket_punct first, then g1473 -> LORD-subject ->
    # funcword, then LORD-oath, and greek_pos backfill LAST. Each is shape-keyed and
    # re-runnable; together they make the single pass self-correcting.
    _bracket_punct_float(rows)
    _g1473_gloss_retag(rows)
    _lord_subject_split(rows)
    if lex:
        _funcword_noun_relocate(rows, lex)
    _lord_oath_fix(rows)
    _numeral_gloss_fill(rows)
    _greek_pos_backfill(rows)
    _strip_helper_double_tag(rows)  # splitter charter: peeled helper never keeps the verb's tag
    _strip_italic_heads(rows)   # LAST: head must be the slot's own word, not an added (italic) one
    _star_name_heads(rows)      # RC-1: star/PN slots head the NAME, not a trailing common word

    # Strip temporary abp_pos (idx 10); keep morph (11) + lemma (12) as the last two columns.
    return [r[:10] + (r[11], r[12]) for r in rows]


# ── Derivation A — app-feed English transplant (edition-upgrade DESIGN §9.17–§9.47) ──
#
# Two COMPLETE row-set builds per verse (§9.33): the OLD set is today's build, untouched
# (old English, every pass); the FEED set is the same pipeline on the feed's English,
# with BibleHub matched on the OLD English (§9.43 keyword) and the OLD set's pronoun
# corrections applied by row index (§9.45). Compose at the end, row-aligned by position:
#   from OLD  — position, strongs, strongs_base, morph, lemma, smcap_words, italic,
#               italic_words (italics held, §9.23/§9.44)
#   from FEED — english, english_head, greek_pos, bracket_id
# Check order (§9.47 + §9.51/§9.53, first fire takes the reason): frozen count-differs →
# versification → correction (the 6 still-present prose verses, before any feed-shape check
# so they always read "correction") → untagged → markup → dash → bracket → Strong's test
# (swap → dotted → other) → compose (rows → passdiff). Anything that does not pass keeps the
# OLD rows unchanged. Every verse's verdict goes to eligible_<date>.tsv (§9.48) for B.

APP_FIX_DIR = BASE_DIR / "tests" / "fixtures" / "edition_upgrade"
APP_COUNT_DIFFERS = APP_FIX_DIR / "count_differs_chunk_20261031.tsv"
APP_DASH_CENSUS = APP_FIX_DIR / "feed_dash_census_20261031.tsv"
APP_MARKUP_CENSUS = APP_FIX_DIR / "feed_markup_census_20261031.tsv"
APP_GLUE_CENSUS = APP_FIX_DIR / "feed_glue_census_20261031.tsv"
APP_BRACKET_CENSUS = APP_FIX_DIR / "feed_bracket_census_20261031.tsv"      # §9.53
APP_CORRECTION_CARVEOUT = APP_FIX_DIR / "correction_carveout_20261031.tsv"  # §9.51, charter §4.7
APP_MERGE_PAIRS = APP_FIX_DIR / "merge_pairs_20261102.tsv"                # §9.73, frozen from PA
APP_EDGE_SPLITS = APP_FIX_DIR / "edge_splits_20261102.tsv"                # §9.75, frozen from PA
APP_DASH_END_PIN = 4248     # §9.38: end-of-cell " -" → " --", exactly this many cells
APP_SPACE_FOLD_PIN = 12480  # §9.42: runs of spaces folded to one, exactly this many cells
APP_REASONS = ("swap", "dotted", "untagged", "dash", "markup", "bracket", "correction",
               "rows", "passdiff", "other")
_SPACE_RUN = re.compile(r" {2,}")


def abp_source_texts(*sources) -> dict:
    """{(abbrev, chapter, verse): verse text after the reference} from abp_texts/, read
    exactly as iter_verses reads it (same files, same order, same _VERSE_RE)."""
    out = {}
    for src in (sources or _abp_sources()):
        src = Path(src)
        lines = []
        if src.is_dir():
            for txt in sorted(src.glob("*.txt")):
                with txt.open(encoding="utf-8", errors="replace") as f:
                    lines.extend(f)
        else:
            with zipfile.ZipFile(src) as z:
                for name in sorted(z.namelist()):
                    if name.endswith(".txt"):
                        with z.open(name) as f:
                            lines.extend(raw.decode("utf-8", errors="replace") for raw in f)
        for raw in lines:
            m = _VERSE_RE.match(raw.strip())
            if m:
                out[(m.group(1), int(m.group(2)), int(m.group(3)))] = m.group(4)
    return out


def _old_chunks(text: str):
    """-> ([(gloss, tag), ...], trailing_untagged_text_or_None) — the Strong's spine."""
    parts = _STRONGS_RE.split(text)
    pairs = [(parts[i], parts[i + 1]) for i in range(0, len(parts) - 1, 2)]
    trail = parts[-1] if parts and parts[-1].strip() else None
    return pairs, trail


# ── merge pairs (DESIGN §9.73) ───────────────────────────────────────────────
# The app edition sometimes writes two Greek words' English on ONE word and leaves the other
# blank (Exo 20:13: οὐ "You shall not murder.", φονεύσεις blank). The reading text is right,
# but a click on "murder" would open οὐ — the fix_split_merges defect class. For such a pair
# compose keeps the OLD english + english_head on both rows; the words are the same, only
# their placement differs, so the word rows still agree with the prose (gate 3). Strict on
# purpose: reworded, non-adjacent or different-Strong's cases are NOT pairs — they stay feed.
_MERGE_WORD = re.compile(r"[A-Za-z']+")
MERGE_PAIR_HEADER = ("book", "chapter", "verse", "blank_pos", "neighbor_pos", "blank_strongs",
                     "neighbor_strongs", "old_blank_english", "old_neighbor_english",
                     "feed_neighbor_english")


def _merge_words(s):
    return [w.lower() for w in _MERGE_WORD.findall(s or "")]


def _merge_pairs(old_rows, rows):
    """-> [(blank, neighbor)] row indexes: rows[blank] has no English where old_rows[blank]
    does, and rows[neighbor] (adjacent) carries exactly both rows' OLD English, in position
    order, whitespace/punctuation-normalized, with the same Strong's as the old rows."""
    used, pairs = set(), []
    for b in range(len(rows)):
        if (rows[b][1] or "").strip() or not (old_rows[b][1] or "").strip():
            continue
        for n in (b - 1, b + 1):
            if n < 0 or n >= len(rows) or n in used or not (rows[n][1] or "").strip():
                continue
            if old_rows[b][4] != rows[b][4] or old_rows[n][4] != rows[n][4]:
                continue
            ob, on = _merge_words(old_rows[b][1]), _merge_words(old_rows[n][1])
            if _merge_words(rows[n][1]) == (on + ob if n < b else ob + on):
                pairs.append((b, n))
                used.update((b, n))
                break
    return pairs


def _join_neighbour_group(rows, b, n):
    """DESIGN §9.88 — the ONE placement rule for a restored cell (merge pair or edge split), used
    by the build AND by the built-copy repair (scripts/eu_repair_restore_digits.py).
    The restored row b takes its neighbour n's bracket group AS IT STANDS (the feed's group id),
    placed directly on the side it came from — after n when b > n, before n when b < n ("of" +
    a name) — so the group reads in the merged cell's own order; members of that group at or
    past the slot move up one. An ungrouped neighbour leaves b ungrouped (two adjacent ungrouped
    rows already read in position order = the merged cell's order). A grouped neighbour with no
    greek_pos gives b the group with no greek_pos. A row ALREADY in place (in n's group, numbered
    next to n on its side, sharing its number with no other member) is left alone, so a second
    pass changes nothing. Rows are build tuples: greek_pos idx 5, bracket_id idx 6. -> new rows."""
    out = list(rows)
    gid, gp = out[n][6], out[n][5]
    rb = list(out[b])
    if gid is None:
        rb[5], rb[6] = None, None
    elif gp is None:
        rb[5], rb[6] = None, gid
    else:
        want = gp + 1 if b > n else gp - 1
        if rb[6] == gid and rb[5] == want and not any(
                j != b and r[6] == gid and r[5] == want for j, r in enumerate(out)):
            return out
        slot = gp + 1 if b > n else gp
        for j, r in enumerate(out):
            if j != b and r[6] == gid and r[5] is not None and r[5] >= slot:
                r = list(r)
                r[5] += 1
                out[j] = tuple(r)
        rb[5], rb[6] = slot, gid
    out[b] = tuple(rb)
    return out


def _restore_merge_pairs(old_rows, rows, pairs):
    """-> rows with OLD english + english_head on both rows of every pair, and the blank row
    placed in its neighbour's bracket group (§9.88, _join_neighbour_group); all else unchanged."""
    out = list(rows)
    for b, n in pairs:
        for j in (b, n):
            r = list(out[j])
            r[1], r[2] = old_rows[j][1], old_rows[j][2]
            out[j] = tuple(r)
        out = _join_neighbour_group(out, b, n)
    return out


# ── edge splits (DESIGN §9.75) ───────────────────────────────────────────────
# A near miss of the merge rule: the feed's merged cell is not exactly the two old cells, but
# the blank row's OLD English sits intact at one end of it ("did not find." where the old verb
# row read "find."). Split the feed cell at that character boundary: the end piece goes to the
# blank row, the rest stays put. The piece is character-for-character the old English, so it
# is also the feed's own text — no old wording is brought in and the words still match the
# prose. Normalization: only the cells' outer whitespace is trimmed, the cut must fall on a
# space, and the space(s) at the cut are dropped; everything else must match exactly
# (punctuation included — "has not come" does not split against an old "come,").
EDGE_SPLIT_HEADER = ("book", "chapter", "verse", "blank_pos", "neighbor_pos", "blank_strongs",
                     "neighbor_strongs", "old_blank_english", "feed_neighbor_english",
                     "split_blank_english", "split_neighbor_english")


def _edge_piece(feed, old, right):
    """-> (rest, piece) when `old` sits at the right (or left) end of `feed` on a space
    boundary with something left over; else None."""
    f, o = (feed or "").strip(), (old or "").strip()
    if not o or len(f) <= len(o):
        return None
    if right and f.endswith(o) and f[-len(o) - 1] == " ":
        rest, piece = f[:-len(o)].rstrip(), f[-len(o):]
    elif not right and f.startswith(o) and f[len(o)] == " ":
        rest, piece = f[len(o):].lstrip(), f[:len(o)]
    else:
        return None
    return (rest, piece) if rest else None


def _edge_splits(old_rows, rows, skip=()):
    """-> [(blank, neighbor, rest, piece)]: rows[blank] has no English where old_rows[blank]
    does; rows[neighbor] (adjacent, same Strong's as the old rows) ends — on the side facing
    the blank — with exactly old_rows[blank]'s English. Rows in `skip` (merge pairs) and rows
    already used by a split are never touched."""
    used, out = set(skip), []
    for b in range(len(rows)):
        if b in used or (rows[b][1] or "").strip() or not (old_rows[b][1] or "").strip():
            continue
        for n in (b - 1, b + 1):
            if n < 0 or n >= len(rows) or n in used or not (rows[n][1] or "").strip():
                continue
            if old_rows[b][4] != rows[b][4] or old_rows[n][4] != rows[n][4]:
                continue
            cut = _edge_piece(rows[n][1], old_rows[b][1], right=n < b)
            if cut:
                out.append((b, n) + cut)
                used.update((b, n))
                break
    return out


def _apply_edge_splits(old_rows, rows, splits):
    """-> rows with each split made. The blank row takes the piece and its OLD english_head
    (the piece IS its old English); the neighbor keeps the rest, headed by its old head when
    the rest's words equal its old English, else by _head_word(rest). The blank row is then
    placed in the neighbour's bracket group (§9.88, _join_neighbour_group)."""
    out = list(rows)
    for b, n, rest, piece in splits:
        rb = list(out[b]); rb[1], rb[2] = piece, old_rows[b][2]; out[b] = tuple(rb)
        rn = list(out[n])
        same = _merge_words(rest) == _merge_words(old_rows[n][1])
        rn[1], rn[2] = rest, (old_rows[n][2] if same else _head_word(rest))
        out[n] = tuple(rn)
        out = _join_neighbour_group(out, b, n)
    return out


def _check_merge_pairs(members, frozen, mode, label="merge-pair"):
    """Compare this run's merge-pair (or edge-split, label=) members with the frozen list (§9.73).
    mode 'nodb'  -> skipped, said out loud (no dictionary: its pairs differ from PA's by design)
    mode 'dry'   -> compared if the frozen file exists, else names the file to freeze
    mode 'build' -> the frozen file must exist and match exactly, else FeedError (STOP).
    Returns the line to print."""
    from abp_app_feed import FeedError, verify_sidecar
    frozen = Path(frozen)
    if mode == "nodb":
        return (f"{label} list check SKIPPED - local run without the dictionary; its members "
                "differ from PA's by design (sec 9.73/9.75)")
    if not frozen.is_file():
        if mode == "build":
            raise FeedError(f"frozen {label} list {frozen} not found - freeze it from the PA "
                            "dry run first (sec 9.73)")
        return f"{label} list: no frozen list yet ({frozen.name}) - this run's list is the one to freeze"
    verify_sidecar(frozen)
    with open(frozen, encoding="utf-8", newline="") as f:
        lines = f.read().split("\n")
    want = [tuple(ln.split("\t")) for ln in lines[1:] if ln]
    got = [tuple(str(x) for x in m) for m in members]
    if got == want:
        return f"{label} list: MATCHES the frozen {frozen.name} ({len(want):,} rows)"
    only_run = [m for m in got if m not in set(want)]
    only_frozen = [m for m in want if m not in set(got)]
    msg = (f"{label} list DIFFERS from the frozen {frozen.name}: this run {len(got):,}, "
           f"frozen {len(want):,}; only this run {only_run[:3]}, only frozen {only_frozen[:3]}")
    if mode == "build":
        raise FeedError(msg)
    return msg


def _load_census_slots(path, keep):
    """{key3: lowest slot_index} for census rows where keep(row) is true. Sidecar checked."""
    import csv as _csv
    from abp_app_feed import verify_sidecar
    verify_sidecar(path)
    out = {}
    with open(path, encoding="utf-8", newline="") as f:
        for r in _csv.DictReader(f, delimiter="\t", quoting=_csv.QUOTE_NONE):
            if keep(r):
                k = (r["book"], int(r["chapter"]), int(r["verse"]))
                s = int(r["slot_index"])
                out[k] = min(s, out.get(k, s))
    return out


class AppTransplant:
    """Holds the frozen inputs and tallies one run. Never opens a database."""

    def __init__(self, src_texts: dict, count_differs=APP_COUNT_DIFFERS,
                 feed_path=None, manifest_path=None, vclass_path=None,
                 dash_path=APP_DASH_CENSUS, markup_path=APP_MARKUP_CENSUS,
                 glue_path=APP_GLUE_CENSUS, bracket_path=APP_BRACKET_CENSUS,
                 correction_path=APP_CORRECTION_CARVEOUT, dash_pin=APP_DASH_END_PIN,
                 fold_pin=APP_SPACE_FOLD_PIN, record_cells=False):
        import abp_app_feed as F
        from census_feed_dash import shapes as dash_shapes
        from audit_abp_app_vs_surface import clean_num
        self.F, self.clean_num = F, clean_num
        self.src = src_texts
        slots = F.read_slots(feed_path or F.FEED_PATH, manifest_path or F.MANIFEST_PATH)
        self.feed = F.group_verses(slots)
        # §9.38 / §9.42 normalizations — on the transplant side only; the reader stays verbatim.
        self.norm, dash_fixed, folded = {}, 0, 0
        for s in slots:
            e = s["english"]
            if dash_shapes(e) == {"end_space_hyphen"}:
                e = e[:-2] + " --"
                dash_fixed += 1
            if "  " in e:
                e = _SPACE_RUN.sub(" ", e)
                folded += 1
            self.norm[(s["abbrev"], s["chapter"], s["verse"], s["slot_index"])] = e
        if dash_pin is not None and dash_fixed != dash_pin:
            raise F.FeedError(f"end-of-cell ' -' cells {dash_fixed} != pinned {dash_pin}")
        if fold_pin is not None and folded != fold_pin:
            raise F.FeedError(f"space-folded cells {folded} != pinned {fold_pin}")
        self.dash_fixed, self.folded = dash_fixed, folded
        # frozen censuses: dash + markup keyed on the FEED verse, glue on OUR verse
        self.dash_bad = _load_census_slots(dash_path, lambda r: r["shape"] != "end_space_hyphen")
        self.markup_bad = _load_census_slots(markup_path, lambda r: True)
        self.glue_bad = _load_census_slots(glue_path, lambda r: r["verdict"] in ("glued", "unclear"))
        self.bracket_bad = set(_load_census_keys(bracket_path))          # FEED verse keys
        self.correction_keep = set(_load_census_keys(correction_path))   # OUR verse keys
        self.vclass = F.load_versification_class(vclass_path or F.VCLASS_PATH)
        res = F.pair_keys(src_texts.keys(), self.feed.keys(), self.vclass)
        if res["feed_only_outside"]:
            raise F.FeedError(f"feed-only verse(s) outside the versification class: {res['feed_only_outside']}")
        self.pairs, self.ours_only, self.feed_only = res["pairs"], res["ours_only"], res["feed_only"]
        # §9.18: chunk-level count-differs, recomputed and diffed against the frozen file
        self.count_differs = {k for k, ka in self.pairs.items()
                              if len(_old_chunks(src_texts[k])[0]) != len(self.feed_chunks(ka))}
        if count_differs is not None:
            frozen = set(_load_census_keys(count_differs))
            if frozen != self.count_differs:
                raise F.FeedError(
                    f"chunk-level count-differs ({len(self.count_differs)}) != frozen "
                    f"({len(frozen)}): only computed {sorted(self.count_differs - frozen)[:5]}, "
                    f"only frozen {sorted(frozen - self.count_differs)[:5]} - inputs drifted")
        self.tally = collections.Counter()
        self.reasons = collections.Counter()
        self.strict_fail = []
        self.merge_members = []     # §9.73: one row per merge pair, MERGE_PAIR_HEADER order
        self.edge_members = []      # §9.75: one row per edge split, EDGE_SPLIT_HEADER order
        self.verdict = {}           # our key -> '' (eligible) or the outcome / reason
        self.split_skipped = set()  # DESIGN 9.302: composed with the refusal OFF (sets did not line up)
        # step-4 A dry-run output (edition upgrade DESIGN §9.139 (1) / §9.142 (4)): OFF unless asked
        # for; when on it only READS old_rows / composed and appends here, so A's rows are unchanged.
        self.record_cells = record_cells
        self.cell_members = []      # (book, ch, v, position, column, before, after)
        self.gb_raw_verses = set()  # verses the greek_pos/bracket_id tally counts (raw ids)

    def feed_chunks(self, ka):
        """Feed sub-slots for one feed verse: [(strongs_part, english, slot_index)], a
        dash-joined compound expanded one part per number, English on the first part."""
        out = []
        for s in self.feed[ka]:
            parts = s["strongs"].split("-") if s["strongs"] else [""]
            eng = self.norm[(ka[0], ka[1], ka[2], s["slot_index"])]
            for j, p in enumerate(parts):
                out.append((self.clean_num(p).strip(), eng if j == 0 else "", s["slot_index"]))
        return out

    def write_count_differs(self, out_path):
        from audit_abp_app_vs_surface import BOOK_ORDER
        rank = {b: i for i, b in enumerate(BOOK_ORDER)}
        with open(out_path, "w", encoding="utf-8", newline="\n") as f:
            f.write("book\tchapter\tverse\n")
            for b, c, v in sorted(self.count_differs, key=lambda k: (rank.get(k[0], 99), k[1], k[2])):
                f.write(f"{b}\t{c}\t{v}\n")

    def _fail(self, key, reason, pos, ours, feed):
        self.reasons[reason] += 1
        self.strict_fail.append((key[0], key[1], key[2], pos, ours, feed, reason))
        return "strict_fail", reason

    def decide(self, key):
        """Pre-compose outcome for OUR verse key: ('ours_only'|'count_differs'|
        'versification'|'compose', None) or ('strict_fail', reason)."""
        if key not in self.pairs:
            return "ours_only", None
        if key in self.count_differs:
            return "count_differs", None
        if (key[0], key[1]) in self.vclass:
            return "versification", None
        if key in self.correction_keep:
            return self._fail(key, "correction", "", "", "")
        ka = self.pairs[key]
        pairs, trail = _old_chunks(self.src[key])
        fch = self.feed_chunks(ka)
        ours = [t[1:] for _, t in pairs]
        first_chunk = {}
        for i, (_p, _e, si) in enumerate(fch):
            first_chunk.setdefault(si, i)
        if trail is not None:
            i = len(pairs)
            return self._fail(key, "untagged", i, trail.strip(), fch[i][0] if i < len(fch) else "")
        hits = [first_chunk[s] for s in (self.markup_bad.get(ka), self.glue_bad.get(key)) if s is not None]
        if hits:
            i = min(hits)
            return self._fail(key, "markup", i, ours[i], fch[i][0])
        if ka in self.dash_bad:
            i = first_chunk[self.dash_bad[ka]]
            return self._fail(key, "dash", i, ours[i], fch[i][0])
        if ka in self.bracket_bad:          # verse-level class: no single slot to name
            return self._fail(key, "bracket", "", "", "")
        feeds = [p for p, _e, _s in fch]
        diffs = [i for i in range(len(ours)) if ours[i] != feeds[i]]
        if not diffs:
            return "compose", None
        i = diffs[0]
        swap = (len(diffs) % 2 == 0 and all(
            diffs[j + 1] == diffs[j] + 1 and ours[diffs[j]] == feeds[diffs[j + 1]]
            and ours[diffs[j + 1]] == feeds[diffs[j]] for j in range(0, len(diffs), 2)))
        if swap:
            return self._fail(key, "swap", i, ours[i], feeds[i])
        if all(ours[d].split(".")[0] == feeds[d].split(".")[0] for d in diffs):
            return self._fail(key, "dotted", i, ours[i], feeds[i])
        return self._fail(key, "other", i, ours[i], feeds[i])

    def apply(self, key, raw_words, corrs, old_rows, bh_rows, lex, ren=None, names=None,
              old_refused=None):
        """-> the rows to insert for this verse: the composed rows on a pass, else
        old_rows unchanged. raw_words = parse_abp_line words BEFORE pronoun correction;
        corrs = the OLD set's correct_verse output (None when no Rahlfs/TAGNT).

        DESIGN 9.302 - the split helper-word refusal never changes this step's verdict: when
        the refusal fired in the OLD build (old_refused) or the FEED build, both sets are
        built again with it OFF and the strict test (passdiff) is judged on those, as before
        the refusal existed. On a pass the refused sets are composed when they line up row
        for row (positions + numbers); when they do not (the refusal fired in one set only),
        the OFF sets are composed, the verse stays as it was, and it is counted
        (tally 'split_refusal_skipped', self.split_skipped)."""
        outcome, reason = self.decide(key)
        if outcome != "compose":
            self.tally[outcome] += 1
            self.verdict[key] = reason or outcome
            return old_rows
        pairs, _trail = _old_chunks(self.src[key])
        fch = self.feed_chunks(self.pairs[key])
        feed_words = [w for (_g, tag), (_p, eng, _s) in zip(pairs, fch) for w in _emit_words(eng, tag)]
        if len(feed_words) != len(raw_words) or any(
                f[1] != o[1] for f, o in zip(feed_words, raw_words)):
            i = next((j for j, (f, o) in enumerate(zip(feed_words, raw_words)) if f[1] != o[1]),
                     min(len(feed_words), len(raw_words)))
            o = raw_words[i][1] if i < len(raw_words) else ""
            f = feed_words[i][1] if i < len(feed_words) else ""
            self.tally["strict_fail"] += 1
            self._fail(key, "rows", i, (o or "")[1:], (f or "")[1:])
            self.verdict[key] = "rows"
            return old_rows
        if corrs is not None:
            feed_words = apply_pronoun_corrections(feed_words, corrs, [], "")
        feed_refused: list = []
        feed_rows = build_verse_words(feed_words, bh_rows, lex, ren=ren, article_refusals=[],
                                      names=names, pn_star_refusals=[],
                                      bh_match_english=[w[0] for w in raw_words],
                                      split_refusals=feed_refused)

        def _misfit(o_rows, f_rows):
            if len(f_rows) != len(o_rows):
                return min(len(f_rows), len(o_rows))
            return next((k for k, (o, f) in enumerate(zip(o_rows, f_rows))
                         if o[0] != f[0] or o[3] != f[3] or o[4] != f[4]), None)

        if old_refused or feed_refused:          # DESIGN 9.302: judge the verdict with the refusal OFF
            old_words = (apply_pronoun_corrections(list(raw_words), corrs, [], "")
                         if corrs is not None else raw_words)
            old_off = build_verse_words(old_words, bh_rows, lex, ren=ren, article_refusals=[],
                                        names=names, pn_star_refusals=[], split_refuse=False)
            feed_off = build_verse_words(feed_words, bh_rows, lex, ren=ren, article_refusals=[],
                                         names=names, pn_star_refusals=[],
                                         bh_match_english=[w[0] for w in raw_words], split_refuse=False)
            bad = _misfit(old_off, feed_off)
            if bad is None and _misfit(old_rows, feed_rows) is not None:
                self.tally["split_refusal_skipped"] += 1
                self.split_skipped.add(key)
                old_rows, feed_rows = old_off, feed_off
            elif bad is not None:
                o = old_off[bad][3] if bad < len(old_off) else ""
                f = feed_off[bad][3] if bad < len(feed_off) else ""
                self.tally["strict_fail"] += 1
                self._fail(key, "passdiff", bad, o, f)
                self.verdict[key] = "passdiff"
                return old_rows
        else:
            bad = _misfit(old_rows, feed_rows)
        if bad is not None:
            o = old_rows[bad][3] if bad < len(old_rows) else ""
            f = feed_rows[bad][3] if bad < len(feed_rows) else ""
            self.tally["strict_fail"] += 1
            self._fail(key, "passdiff", bad, o, f)
            self.verdict[key] = "passdiff"
            return old_rows
        composed = [(o[0], f[1], f[2], o[3], o[4], f[5], f[6], o[7], o[8], o[9], o[10], o[11])
                    for o, f in zip(old_rows, feed_rows)]
        merge = _merge_pairs(old_rows, composed)           # §9.73: keep the OLD split
        if merge:
            self.tally["merge_pairs"] += len(merge)
            self.tally["merge_pair_verses"] += 1
            for b, n in merge:
                self.merge_members.append((key[0], key[1], key[2], composed[b][0], composed[n][0],
                                           composed[b][4], composed[n][4], old_rows[b][1] or "",
                                           old_rows[n][1] or "", composed[n][1] or ""))
            composed = _restore_merge_pairs(old_rows, composed, merge)
        splits = _edge_splits(old_rows, composed, skip={j for p in merge for j in p})   # §9.75
        if splits:
            self.tally["edge_splits"] += len(splits)
            self.tally["edge_split_verses"] += 1
            for b, n, rest, piece in splits:
                self.edge_members.append((key[0], key[1], key[2], composed[b][0], composed[n][0],
                                          composed[b][4], composed[n][4], old_rows[b][1] or "",
                                          composed[n][1] or "", piece, rest))
            composed = _apply_edge_splits(old_rows, composed, splits)
        self.tally["transplanted"] += 1
        self.verdict[key] = ""
        if any(o[1] != c[1] for o, c in zip(old_rows, composed)):
            self.tally["english_changed"] += 1
        if any(o[5] != c[5] or o[6] != c[6] for o, c in zip(old_rows, composed)):
            self.tally["greek_pos_or_bracket_changed"] += 1
            if self.record_cells:
                self.gb_raw_verses.add(key)
        if self.record_cells:
            self._record_cells(key, old_rows, composed)
        return composed

    # (column, index in a build row) — the cells the step-4 A dry-run output lists by value
    _CELL_COLS = (("english", 1), ("english_head", 2), ("greek_pos", 5))

    @staticmethod
    def _bracket_rank(rows):
        """{position: bracket_id as a per-verse RANK} — exactly eu_words_delta.load_words: walk the
        verse in position order, a bracket's rank = the order it first appears, None stays None."""
        rank, out = {}, {}
        for r in sorted(rows, key=lambda r: r[0]):
            out[r[0]] = None if r[6] is None else rank.setdefault(r[6], len(rank) + 1)
        return out

    def _record_cells(self, key, old_rows, composed):
        """Append one member per changed cell: english / english_head / greek_pos by value,
        bracket_id by per-verse rank (the delta's normalisation). Reads only. Both sides are
        compared AS STORED: each row through _prefix_base, the insert's own conversion (it blanks
        greek_pos on a word with no bracket) — the delta reads stored cells."""
        if [o[0] for o in old_rows] != [c[0] for c in composed]:
            raise self.F.FeedError(f"{key}: composed positions differ from the OLD set's - "
                                   "the cell list would be keyed wrongly")
        old_rows = [_prefix_base(o) for o in old_rows]
        composed = [_prefix_base(c) for c in composed]
        ro, rc = self._bracket_rank(old_rows), self._bracket_rank(composed)
        for o, c in zip(old_rows, composed):
            for col, i in self._CELL_COLS:
                if o[i] != c[i]:
                    self.cell_members.append((key[0], key[1], key[2], o[0], col, o[i], c[i]))
            if ro[o[0]] != rc[c[0]]:
                self.cell_members.append((key[0], key[1], key[2], o[0], "bracket_id",
                                          ro[o[0]], rc[c[0]]))

    def report(self, out_dir=None, stamp="20261031"):
        t = self.tally
        print("\n-- app-feed transplant (DESIGN sec 9.17-sec 9.47) --")
        print(f"  feed normalizations: end ' -' -> ' --' {self.dash_fixed:,} (pin {APP_DASH_END_PIN:,})"
              f" - space-folded cells {self.folded:,} (pin {APP_SPACE_FOLD_PIN:,})")
        print(f"  paired {len(self.pairs):,} - ours-only {len(self.ours_only)} - "
              f"feed-only {len(self.feed_only)} (all inside the versification class)")
        for k in ("transplanted", "count_differs", "versification", "ours_only", "strict_fail"):
            print(f"  {k:28} {t[k]:7,}")
        print("  strict_fail by reason: " + " - ".join(f"{r} {self.reasons[r]:,}" for r in APP_REASONS))
        print(f"  of transplanted: english changed {t['english_changed']:,} - "
              f"greek_pos/bracket_id changed {t['greek_pos_or_bracket_changed']:,} - "
              f"italic + italic_words from OLD on every verse (held, sec 9.44)")
        print(f"  merge_pairs (sec 9.73): {t['merge_pairs']:,} pairs in {t['merge_pair_verses']:,} "
              f"verses - OLD english + english_head kept on both words of each pair")
        print(f"  edge_splits (sec 9.75): {t['edge_splits']:,} cells in {t['edge_split_verses']:,} "
              f"verses - feed cell cut where the blank word's old English sits at its end")
        if out_dir:
            out_dir = Path(out_dir).expanduser()
            out_dir.mkdir(parents=True, exist_ok=True)
            p = out_dir / f"strict_fail_{stamp}.tsv"
            with open(p, "w", encoding="utf-8", newline="\n") as f:
                f.write("book\tchapter\tverse\tfirst_diff_pos\tours_strongs\tfeed_strongs\treason\n")
                for r in self.strict_fail:
                    f.write("\t".join(str(x) for x in r) + "\n")
            print(f"  strict_fail list: {len(self.strict_fail):,} rows -> {p}")
            from audit_abp_app_vs_surface import BOOK_ORDER
            rank = {b: i for i, b in enumerate(BOOK_ORDER)}
            q = out_dir / f"eligible_{stamp}.tsv"
            with open(q, "w", encoding="utf-8", newline="\n") as f:
                f.write("book\tchapter\tverse\teligible\treason\n")
                for k in sorted(self.verdict, key=lambda k: (rank.get(k[0], 99), k[1], k[2])):
                    r = self.verdict[k]
                    f.write(f"{k[0]}\t{k[1]}\t{k[2]}\t{0 if r else 1}\t{r}\n")
            print(f"  eligible list (sec 9.48, for B): {len(self.verdict):,} verses, "
                  f"{sum(1 for r in self.verdict.values() if not r):,} eligible -> {q}")
            m = out_dir / f"merge_pairs_{stamp}.tsv"
            with open(m, "w", encoding="utf-8", newline="\n") as f:
                f.write("\t".join(MERGE_PAIR_HEADER) + "\n")
                for r in self.merge_members:
                    f.write("\t".join(str(x) for x in r) + "\n")
            print(f"  merge-pair list (sec 9.73): {len(self.merge_members):,} rows -> {m}")
            e = out_dir / f"edge_splits_{stamp}.tsv"
            with open(e, "w", encoding="utf-8", newline="\n") as f:
                f.write("\t".join(EDGE_SPLIT_HEADER) + "\n")
                for r in self.edge_members:
                    f.write("\t".join(str(x) for x in r) + "\n")
            print(f"  edge-split list (sec 9.75): {len(self.edge_members):,} rows -> {e}")
            if self.record_cells:
                self.write_cells(out_dir / f"cells_{stamp}.tsv", rank)

    CELL_HEADER = ("book", "chapter", "verse", "position", "column", "before", "after")

    def write_cells(self, path, rank):
        """The step-4 A dry-run output (DESIGN §9.139 (1) / §9.142 (4)): one row per changed cell,
        before = the OLD set (the ABP build of src's text), after = what A writes; values with
        repr() as eu_words_delta writes them. Prints the counts the block checks."""
        rows = sorted(self.cell_members, key=lambda r: (rank.get(r[0], 99), r[1], r[2], r[3], r[4]))
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write("\t".join(self.CELL_HEADER) + "\n")
            for r in rows:
                f.write("\t".join([str(x) for x in r[:5]] + [repr(r[5]), repr(r[6])]) + "\n")
        by_col = collections.Counter(r[4] for r in rows)
        eng_v = {r[:3] for r in rows if r[4] == "english"}
        gb_v = {r[:3] for r in rows if r[4] in ("greek_pos", "bracket_id")}
        t = self.tally
        print(f"  cells list (step 4, sec 9.139 / 9.142): {len(rows):,} rows -> {path}")
        print("  cells by column: " + " - ".join(f"{c} {by_col[c]:,}" for c in
                                                  ("english", "english_head", "greek_pos", "bracket_id")))
        print(f"  cells check: verses with an english cell {len(eng_v):,} = english changed "
              f"{t['english_changed']:,}: {'yes' if len(eng_v) == t['english_changed'] else 'NO'}")
        key3 = lambda k: (rank.get(k[0], 99), k[1], k[2])      # noqa: E731
        raw_only = sorted(self.gb_raw_verses - gb_v, key=key3)
        list_only = sorted(gb_v - self.gb_raw_verses, key=key3)
        name = lambda ks: (": " + ", ".join(f"{b} {c}:{v}" for b, c, v in ks)) if ks else ""   # noqa: E731
        print(f"  cells check: verses with a greek_pos or bracket cell {len(gb_v):,} - greek_pos/bracket_id "
              f"changed (raw build values) {t['greek_pos_or_bracket_changed']:,} - listed and not counted "
              f"{len(list_only)}{name(list_only)} - counted and not listed (only a bracket number, or a "
              f"greek_pos the insert blanks, changed) {len(raw_only)}{name(raw_only)}")

    def check_merge_pairs(self, mode, frozen=APP_MERGE_PAIRS, edge_frozen=APP_EDGE_SPLITS):
        """Print both frozen-list check lines (sec 9.73 merge pairs, sec 9.75 edge splits);
        mode 'build' raises FeedError on a miss in either."""
        print("  " + _check_merge_pairs(self.merge_members, frozen, mode))
        print("  " + _check_merge_pairs(self.edge_members, edge_frozen, mode, label="edge-split"))


def _load_census_keys(path):
    import csv as _csv
    from abp_app_feed import verify_sidecar
    verify_sidecar(path)
    with open(path, encoding="utf-8", newline="") as f:
        return [(r["book"], int(r["chapter"]), int(r["verse"]))
                for r in _csv.DictReader(f, delimiter="\t", quoting=_csv.QUOTE_NONE)]


def _pronoun_sources():
    """(rahlfs, tagnt) exactly as run() loads them; None where the files are absent."""
    rahlfs = RahlfsLXX(RAHLFS_DIR) if RahlfsLXX and RAHLFS_DIR.is_dir() else None
    tagnt = (TAGNTSource([str(p) for p in TAGNT_FILES])
             if TAGNTSource and all(p.is_file() for p in TAGNT_FILES) else None)
    return rahlfs, tagnt


def _pronoun_corrections(abbrev, chapter, verse, abp_words, rahlfs, tagnt, flag_log):
    """-> (corrected abp_words, corrs or None) — the same selection run() makes."""
    src = bnum = None
    if rahlfs and rahlfs.booknum(abbrev):
        src, bnum = rahlfs, rahlfs.booknum(abbrev)
    elif tagnt and tagnt.booknum(abbrev):
        src, bnum = tagnt, tagnt.booknum(abbrev)
    if not src:
        return abp_words, None
    corrs = correct_verse([w[1] for w in abp_words], src.verse(bnum, chapter, verse),
                          [w[0] for w in abp_words])
    return apply_pronoun_corrections(abp_words, corrs, flag_log, f"{abbrev} {chapter}:{verse}"), corrs


def app_dry_run(app, verse_keys=None, bh_index=None, lex=None, ren=None, names=None,
                rahlfs=None, tagnt=None):
    """Run the per-verse transplant over every abp_texts verse WITHOUT writing anything.
    verse_keys = the copy's verse keys (None = every abp_texts verse, local run)."""
    bh_index = bh_index or {}
    skipped = 0
    for abbrev, chapter, verse, raw_words in iter_verses(*_abp_sources()):
        key = (abbrev, chapter, verse)
        if verse_keys is not None and key not in verse_keys:
            skipped += 1
            continue
        slug = ABBREV_TO_SLUG.get(abbrev)
        bh_rows = bh_index.get((slug, chapter, verse), []) if slug else []
        words, corrs = _pronoun_corrections(abbrev, chapter, verse, raw_words, rahlfs, tagnt, [])
        old_refused: list = []
        old_rows = build_verse_words(words, bh_rows, lex, ren=ren, article_refusals=[],
                                     names=names, pn_star_refusals=[], split_refusals=old_refused)
        app.apply(key, raw_words, corrs, old_rows, bh_rows, lex, ren=ren, names=names,
                  old_refused=old_refused)
    return skipped


# ── Run / test ────────────────────────────────────────────────────────────────

def _prefix_base(w):
    """Restore the 'G' on strongs_base, and drop orphan greek_pos, at INSERT.

    Module-level + pure so it can be unit-tested (tests/test_build_invariants.py):
    these are the two guards that historically broke a rebuild.

    (1) The ABP source is Greek-only; the parser strips the 'G' so internal
    lex/BH matching can compare bare numbers. The DB invariant, however, is
    that words.strongs_base is fully G-prefixed (e.g. 'G2206') — a BARE base
    makes the lexicon join shave a *digit* and resolve the wrong lemma (the
    592k regression). The bare `strongs` column (idx 3) is intentionally left
    as-is (frontend renders it as G{strongs}). '*' (proper-noun placeholder)
    and '' (no strongs) pass through untouched.

    (2) greek_pos (idx 5) is an ABP reorder number meaningful only WITHIN a
    bracket. bh_lookup can hand one to a NON-bracket word (bracket_id, idx 6,
    is None); that orphan number renders as a stray superscript in the corpus
    view. Null it for non-bracket words.
    """
    w = list(w)
    if len(w) > 4 and w[4] and w[4][0].isdigit():
        w[4] = "G" + w[4]
    if len(w) > 6 and w[6] is None:
        w[5] = None
    return tuple(w)


def run(bible_db: str, scrape_db: str, app: "AppTransplant" = None, app_out: str = None) -> None:
    scrape = sqlite3.connect(scrape_db)

    cols = {r[1] for r in scrape.execute("PRAGMA table_info(bh_words)")}
    if "greek_pos" not in cols:
        print("ERROR: bh_words missing greek_pos — re-scrape first.")
        scrape.close()
        sys.exit(1)

    bh_wc = scrape.execute("SELECT COUNT(*) FROM bh_words").fetchone()[0]
    print(f"BH words: {bh_wc:,}")

    target = bible_db + ".new"
    print(
        "\nThis rebuilds the words table from ABP text + BH metadata.\n"
        f"  SAFE BY DESIGN: it builds into a COPY ({target}); the live {bible_db} is\n"
        "  NEVER touched. You swap the copy in by hand at the end (one reversible move),\n"
        "  so a crash or a bad rebuild can only ever damage the throwaway copy.\n"
    )
    ans = input("Type 'rebuild' to confirm: ").strip()
    if ans != "rebuild":
        print("Aborted.")
        scrape.close()
        return

    # Build into a throwaway copy, NEVER the live file. The copy is a CONSISTENT
    # online snapshot of the live db (folds in the WAL), not a raw cp that could tear.
    # Everything below — the DELETE FROM words included — runs on this copy only.
    for sidecar in (target, target + "-wal", target + "-shm"):
        if Path(sidecar).exists():
            Path(sidecar).unlink()
    print(f"Snapshotting live {bible_db} → {target} …")
    _live = sqlite3.connect(f"file:{bible_db}?mode=ro", uri=True)
    main = sqlite3.connect(target)
    try:
        _live.backup(main)
    finally:
        _live.close()
    print("Snapshot done — the live db is untouched from here on.")

    main_cols = {r[1] for r in main.execute("PRAGMA table_info(words)")}
    for col in ("italic_words", "smcap_words", "morph", "lemma"):
        if col not in main_cols:
            main.execute(f"ALTER TABLE words ADD COLUMN {col} TEXT")
            main.commit()

    verse_map = {(b, c, v): vid for vid, b, c, v in main.execute(
        "SELECT id, book, chapter, verse FROM verses"
    )}
    print(f"ABP verse map: {len(verse_map):,}")

    print("Loading lexicon …")
    lex = load_lexicon(main)
    print(f"Lexicon entries: {len(lex):,}")

    print("Loading BH index …")
    bh_index = load_bh_verse_index(scrape)
    print(f"BH verse keys: {len(bh_index):,}\n")

    print("Building ruling-10 attestation map (article-slot pass) …")
    ren = build_attestation_map()
    print(f"  attested numbers: {len(ren):,}\n")
    article_refusals: list = []
    article_writes = 0

    print("Loading pinned TIPNR name roster (PN-star pass, lane ②) …")
    names = load_name_roster()
    print(f"  roster tokens: {len(names):,}\n")
    pn_star_refusals: list = []
    pn_star_writes = collections.Counter()      # per class, per DECISION

    rahlfs = None
    if RahlfsLXX and RAHLFS_DIR.is_dir():
        print("Loading Rahlfs-1935 for pronoun correction …")
        rahlfs = RahlfsLXX(RAHLFS_DIR)
        print("  Rahlfs loaded.\n")
    else:
        print("⚠️  Rahlfs dir not found — OT pronoun correction SKIPPED.\n")
    tagnt = None
    if TAGNTSource and all(p.is_file() for p in TAGNT_FILES):
        print("Loading TAGNT for NT pronoun correction …")
        tagnt = TAGNTSource([str(p) for p in TAGNT_FILES])
        print("  TAGNT loaded.\n")
    else:
        print("⚠️  TAGNT files not found — NT pronoun correction SKIPPED.\n")
    flag_log = []

    print("Clearing words table …")
    main.execute("DELETE FROM words")
    main.commit()

    inserted = skipped = 0

    for abbrev, chapter, verse, abp_words in iter_verses(*_abp_sources()):
        verse_id = verse_map.get((abbrev, chapter, verse))
        if not verse_id:
            skipped += 1
            continue

        slug      = ABBREV_TO_SLUG.get(abbrev)
        bh_rows   = bh_index.get((slug, chapter, verse), []) if slug else []

        raw_words = abp_words       # pre-correction words — the app transplant's spine
        corrs = None
        src = bnum = None
        if rahlfs and rahlfs.booknum(abbrev):           # OT → Rahlfs
            src, bnum = rahlfs, rahlfs.booknum(abbrev)
        elif tagnt and tagnt.booknum(abbrev):           # NT → TAGNT
            src, bnum = tagnt, tagnt.booknum(abbrev)
        if src:
            corrs = correct_verse([w[1] for w in abp_words],
                                  src.verse(bnum, chapter, verse),
                                  [w[0] for w in abp_words])
            abp_words = apply_pronoun_corrections(
                abp_words, corrs, flag_log, f"{abbrev} {chapter}:{verse}")

        verse_log: list = []
        star_log: list = []
        old_refused: list = []      # DESIGN 9.302: the split refusals in the OLD build
        word_rows = build_verse_words(abp_words, bh_rows, lex,
                                      ren=ren, article_refusals=verse_log,
                                      names=names, pn_star_refusals=star_log,
                                      split_refusals=old_refused)
        if app is not None:         # derivation A: compose OLD + FEED sets, or keep OLD
            word_rows = app.apply((abbrev, chapter, verse), raw_words, corrs, word_rows,
                                  bh_rows, lex, ren=ren, names=names, old_refused=old_refused)
        for entry in verse_log:
            if entry[3] == "WRITTEN":
                article_writes += 1
            else:
                article_refusals.append((abbrev, chapter, verse) + entry)
        for entry in star_log:
            if entry[4] == "WRITTEN":
                pn_star_writes[entry[0]] += 1
            else:
                pn_star_refusals.append((abbrev, chapter, verse) + entry)

        main.executemany(
            "INSERT INTO words"
            " (verse_id, position, english, english_head, strongs, strongs_base,"
            "  greek_pos, bracket_id, italic, italic_words, smcap_words, morph, lemma)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [(verse_id, *_prefix_base(w)) for w in word_rows],
        )
        inserted += len(word_rows)

        if inserted % 50_000 == 0:
            main.commit()
            print(f"  {inserted:,} words inserted …", flush=True)

    main.commit()

    # §9.73: a real app-feed build must reproduce the frozen merge-pair list exactly — checked
    # here, before any later step touches the copy. A miss is a STOP, never a warning.
    if app is not None:
        from abp_app_feed import FeedError
        try:
            app.check_merge_pairs("build")
        except FeedError as e:
            main.close()
            print(f"STOP: {e}\n  The copy {target} is unfinished - do not use it.")
            sys.exit(1)

    # Fill the 5 ABP words that carry a blank "G." number (Zec 9:11 etc.) — splits the merged
    # slot back out and assigns the right Strong's. Bounded + guarded; no-op if unavailable.
    if apply_blank_strongs_fills:
        n_fill = apply_blank_strongs_fills(main, apply=True, log=lambda _m: None)
        main.commit()
        print(f"  Filled {n_fill} blank-Strong's word(s) (Zec 9:11 class).")

    # Split subject names merged onto their verb back onto their own '*' slot, so the
    # name is clickable and import_tipnr (run next) resolves it. Same fix as the
    # standalone fix_pn_subject_merge.py. Needs the tipnr roster (present after a
    # copy-first rebuild); silent no-op if it's missing. Bracketed cases are skipped.
    if apply_pn_subject_split:
        try:
            n_pn = apply_pn_subject_split(main, apply=True, log=lambda *_a: None)
            main.commit()
            print(f"  Split {n_pn:,} merged subject-name(s) — run import_tipnr next to resolve them.")
        except Exception as e:                       # e.g. no tipnr table on a first-ever build
            print(f"  (subject-name split skipped: {e})")

    # AFTER the split: re-clean english_head so a split verb whose gloss ends in a
    # translator-added word doesn't keep that added word as its search label. The
    # pre-insert _strip_italic_heads pass ran before the split, so this closes the
    # ordering gap and makes a rebuild self-heal (only PN-split cells change; the bulk
    # was already cleaned, so it stays byte-identical there).
    if apply_italic_heads:
        try:
            n_ih = len(apply_italic_heads(main, apply=True, log=lambda *_a: None))
            main.commit()
            print(f"  Re-cleaned {n_ih} italic head label(s) after the subject-name split.")
        except Exception as e:
            print(f"  (italic-head re-clean skipped: {e})")

    main.close()
    scrape.close()

    if flag_log:
        Path("pronoun_review.tsv").write_text("\n".join(flag_log), encoding="utf-8")
        print(f"\n  Flagged {len(flag_log):,} pronoun slots for review → pronoun_review.tsv")

    print(f"\n── Results ─────────────────────────────────────────────")
    print(f"  Words inserted: {inserted:,}")
    print(f"  Verses skipped: {skipped:,}")
    reasons = collections.Counter(e[6] for e in article_refusals)
    print(f"  Article-slot pass (ruling 10): {article_writes:,} written, "
          f"{len(article_refusals):,} refusals "
          f"({', '.join('%s %d' % (k, n) for k, n in reasons.most_common())})")
    star_reasons = collections.Counter(
        "%s/%s" % (e[3], e[7]) for e in pn_star_refusals)
    print(f"  PN-star pass (lane 2): "
          f"A {pn_star_writes['A']:,} + B {pn_star_writes['B']:,} written "
          f"(per DECISION — the sizing plan also prints per SLOT), "
          f"{len(pn_star_refusals):,} refusals "
          f"({', '.join('%s %d' % (k, n) for k, n in star_reasons.most_common())})")
    if app is not None:
        app.report(app_out)
    print(f"\n  Built into: {target}   (live {bible_db} untouched)")
    print(f"\n  NEXT — run the dependent builders against the COPY, then swap it in.")
    print(f"  This rebuild CLEARED is_pn / proper-noun Strong's, so import_tipnr is required:")
    print(f"      python3 scripts/import_tipnr.py {target}")
    print(f"      python3 scripts/build_rendering_norm.py {target}   # english_head_norm for the Word-study number-fold")
    print(f"      # + the rest of the /rebuild-words checklist (dotted, two-ending, word_gloss)")
    print(f"      python3 scripts/audit_split_flip.py {target}     # must read 0")
    print(f"\n  BEFORE the swap, on THIS COPY {target}: /rebuild-words 8b, then step 9 (abp_surface")
    print(f"  rebuild + both backfills + translit), 9a restore_surface_fill.py (step 9 drops the")
    print(f"  2026-10-25 fill; 9a puts it back) and 9b the health floor. Never step 9 on the live")
    print(f"  {bible_db} (docs/handoffs/CHARTER_rebuild_trap_fix.md §9).")
    print(f"\n  Then swap it in — REVERSIBLE, one mv undoes it:")
    print(f"      mv {bible_db} {bible_db}.bak-$(date +%F) && rm -f {bible_db}-wal {bible_db}-shm \\")
    print(f"        && mv {target} {bible_db} && bash ~/bible-db/scripts/deploy.sh  # API reload + sweep, never bare touch (G2 rule)")


def run_test(scrape_db: str, book_abbrev: str = "Gen", chapter: int = 1,
             verse: int = None, bible_db: str = None) -> None:
    scrape   = sqlite3.connect(scrape_db)
    bh_index = load_bh_verse_index(scrape)
    scrape.close()

    lex = None
    if bible_db and Path(bible_db).exists():
        conn = sqlite3.connect(bible_db)
        lex  = load_lexicon(conn)
        conn.close()
        print(f"Lexicon: {len(lex):,} entries\n")

    rahlfs = None
    if RahlfsLXX and RAHLFS_DIR.is_dir():
        rahlfs = RahlfsLXX(RAHLFS_DIR)
        print("Rahlfs: loaded for OT pronoun correction\n")
    tagnt = None
    if TAGNTSource and all(p.is_file() for p in TAGNT_FILES):
        tagnt = TAGNTSource([str(p) for p in TAGNT_FILES])
        print("TAGNT: loaded for NT pronoun correction\n")
    flag_log = []

    print("Building ruling-10 attestation map (article-slot pass) …")
    test_ren = build_attestation_map()
    print(f"  attested numbers: {len(test_ren):,}\n")
    test_names = load_name_roster()

    slug   = ABBREV_TO_SLUG.get(book_abbrev, book_abbrev.lower())
    verses = {}
    for abbrev, ch, vs, words in iter_verses(*_abp_sources()):
        if abbrev == book_abbrev and ch == chapter:
            verses[vs] = words

    if not verses:
        print(f"No ABP data for {book_abbrev} {chapter}.")
        return

    print(f"=== {book_abbrev} {chapter} ===\n")
    for vs in sorted(verses):
        if verse is not None and vs != verse:
            continue
        abp_words = verses[vs]
        bh_rows   = bh_index.get((slug, chapter, vs), [])
        src = bnum = None
        if rahlfs and rahlfs.booknum(book_abbrev):       # OT → Rahlfs
            src, bnum = rahlfs, rahlfs.booknum(book_abbrev)
        elif tagnt and tagnt.booknum(book_abbrev):       # NT → TAGNT
            src, bnum = tagnt, tagnt.booknum(book_abbrev)
        if src:
            corrs = correct_verse([w[1] for w in abp_words],
                                  src.verse(bnum, chapter, vs),
                                  [w[0] for w in abp_words])
            abp_words = apply_pronoun_corrections(
                abp_words, corrs, flag_log, f"{book_abbrev} {chapter}:{vs}")
        word_rows = build_verse_words(abp_words, bh_rows, lex, ren=test_ren,
                                      names=test_names)

        print(f"{book_abbrev} {chapter}:{vs}")
        for (p, eng, head, sn, sb, gpos, bid, italic, iw, sw, morph, lemma) in word_rows:
            flags = ""
            if bid  is not None: flags += f"  bid={bid}"
            if gpos is not None: flags += f"  gpos={gpos}"
            if iw:               flags += f"  iw={iw!r}"
            if morph:            flags += f"  m={morph}"
            if lemma:            flags += f"  lem={lemma}"
            print(
                f"  [{p:2}] {str(sn or '-'):12}  "
                f"eng={str(eng):22}  head={str(head):15}  italic={italic}{flags}"
            )
        print()


# DESIGN 9.302 (2): no words rebuild between the split-refusal change landing and the live
# write that brings live to the same rows (lane B's pins). A full build STOPS while this is
# set; dry runs, --test and the reads still run. Cleared in B's pin commit, by ruling.
REBUILD_HOLD = ("DESIGN 9.302: the split helper-word refusal changed what a rebuild writes; "
                "live gets the same rows by lane B first, and B's pin commit clears this hold")


def main():
    import argparse
    parser = argparse.ArgumentParser(
        description="Rebuild words table from ABP text files + BH scrape metadata"
    )
    parser.add_argument("bible_db",  nargs="?", default="bible.db")
    parser.add_argument("scrape_db", nargs="?", default="bh_scrape.db")
    parser.add_argument("--test",    action="store_true")
    parser.add_argument("--book",    default="Gen")
    parser.add_argument("--chapter", type=int, default=1)
    parser.add_argument("--verse",   type=int, default=None)
    # Derivation A — app-feed English transplant (edition-upgrade DESIGN §9.17–§9.47)
    parser.add_argument("--app-feed", action="store_true",
                        help="build with the app edition's English (composes OLD + FEED row sets)")
    parser.add_argument("--count-differs", default=str(APP_COUNT_DIFFERS),
                        help="frozen chunk-level count-differs file (+ .sha256)")
    parser.add_argument("--dry-run", metavar="COPY_DB",
                        help="app-feed dry run against a db COPY, opened read-only; writes no db")
    parser.add_argument("--dry-run-nodb", action="store_true",
                        help="LOCAL app-feed dry run: no db, lexicon/attestation map/names/BibleHub OFF")
    parser.add_argument("--out", default="~/edition_upgrade_runs",
                        help="directory for strict_fail_<date>.tsv")
    parser.add_argument("--gen-count-differs", metavar="FILE",
                        help="write the chunk-level count-differs keys from the frozen feed + abp_texts")
    parser.add_argument("--cells", action="store_true",
                        help="with --dry-run / --dry-run-nodb only: also write cells_<date>.tsv, one row per "
                             "changed english / english_head / greek_pos / bracket_id (rank) cell (step 4)")
    args = parser.parse_args()
    if args.cells and args.dry_run is None and not args.dry_run_nodb:
        sys.exit("ERROR: --cells works only with --dry-run or --dry-run-nodb")

    if args.gen_count_differs or args.dry_run is not None or args.dry_run_nodb or args.app_feed:
        from abp_app_feed import FeedError
        try:
            src_texts = abp_source_texts()
            if args.gen_count_differs:
                app = AppTransplant(src_texts, count_differs=None)
                app.write_count_differs(args.gen_count_differs)
                print(f"chunk-level count-differs: {len(app.count_differs):,} verses "
                      f"-> {args.gen_count_differs}")
                return
            app = AppTransplant(src_texts, count_differs=args.count_differs, record_cells=args.cells)
            if args.dry_run is not None:
                # <COPY_DB> is mandatory, no default — it must never fall through to live.
                if not args.dry_run or not Path(args.dry_run).is_file():
                    sys.exit(f"ERROR: --dry-run needs an existing copy db path, got {args.dry_run!r}")
                con = sqlite3.connect(f"file:{args.dry_run}?mode=ro", uri=True)
                keys = {(b, c, v) for b, c, v in con.execute("SELECT book, chapter, verse FROM verses")}
                lex = load_lexicon(con)
                con.close()
                scrape = sqlite3.connect(f"file:{args.scrape_db}?mode=ro", uri=True)
                bh_index = load_bh_verse_index(scrape)
                scrape.close()
                rahlfs, tagnt = _pronoun_sources()
                skipped = app_dry_run(app, keys, bh_index, lex, build_attestation_map(),
                                      load_name_roster(), rahlfs, tagnt)
                print(f"DRY RUN against {args.dry_run} (read-only) - scrape {args.scrape_db} - "
                      f"Rahlfs {'on' if rahlfs else 'OFF'} - TAGNT {'on' if tagnt else 'OFF'} - "
                      f"verses not in the copy {skipped}")
                app.report(args.out)
                app.check_merge_pairs("dry")
                return
            if args.dry_run_nodb:
                rahlfs, tagnt = _pronoun_sources()
                app_dry_run(app, None, None, None, None, None, rahlfs, tagnt)
                print("LOCAL DRY RUN - no db: lexicon, attestation map, names, BibleHub OFF - "
                      f"Rahlfs {'on' if rahlfs else 'OFF'} - TAGNT {'on' if tagnt else 'OFF'}. "
                      "NOT the build's figures.")
                app.report(args.out)
                app.check_merge_pairs("nodb")
                return
        except FeedError as e:
            print(f"STOP: {e}")
            sys.exit(1)
        if args.test:
            sys.exit("ERROR: --app-feed does not combine with --test")

    if args.test:
        if not Path(args.scrape_db).exists():
            print(f"ERROR: {args.scrape_db} not found.")
            sys.exit(1)
        bible_db = args.bible_db if Path(args.bible_db).exists() else None
        run_test(args.scrape_db, args.book, args.chapter, args.verse, bible_db)
    else:
        if REBUILD_HOLD:
            print(f"STOP: words rebuild on hold - {REBUILD_HOLD}. Nothing written.")
            sys.exit(1)
        for path in (args.bible_db, args.scrape_db):
            if not Path(path).exists():
                print(f"ERROR: {path} not found.")
                sys.exit(1)
        print(f"bible.db:  {args.bible_db}")
        print(f"scrape db: {args.scrape_db}\n")
        if args.app_feed:
            run(args.bible_db, args.scrape_db, app=app, app_out=args.out)
        else:
            run(args.bible_db, args.scrape_db)


if __name__ == "__main__":
    main()
