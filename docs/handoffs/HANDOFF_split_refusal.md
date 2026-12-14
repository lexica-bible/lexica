# HANDOFF — the split refusal (the Mat 25:21 find): lane A landed, lane B STOPPED on a finding

**UPDATE 2026-12-14 (04:30Z): §9.313 CLEARED `block_sr_restart.sh` (d1733f3d); NOT YET RUN.** The site was reported down
the same evening: it was JP's browser that had hung, the site answered every check from outside at 04:30Z (PA's logs not
read, nothing restarted). Order for JP: restart block -> the proof runs about 50 minutes in the background -> `exit=` in
`~/edition_upgrade_runs/sr_proof_run2.out` -> pack + result line to CC -> the tidy block again (figures from the proof's
own 8b.3 log, §9.312 (3)).

**UPDATE 2026-12-13 (17:15Z): the tidy block ran DONE (16:52Z); the proof started 16:56:59Z and was CUT OFF at about
16:58Z, no RESULT line.** It passed every early check, the kjv read on live (351,193 rows, sha256 dc94bba8…), the copy
(all figures as expected, home 7,933,752 KB before) and the first label gate, then stopped inside the first digest of
the copy (`before.dig` empty, nothing in the folder changed since). Nothing was written to the copy or to live, and
the chain never ran (so the two lists are still the repo's). Likely cause: PA restarted the console (one came back
with a fresh prompt at 17:03; a PA console only sees its own processes). The copy (441,468 KB) is still on PA and must
go before a re-run (home bound). Drafted `drafts/SPLIT_DOUBLES/block_sr_restart.sh`: removes that one copy, keeps the
logs as `sr_proof_20261210_cut1`, starts the cleared proof from its file (sha checked) in the background, so a long
paste or a bad display no longer matters. Tested against made-up folders; sent to the ruling chat, NOT cleared.

**UPDATE 2026-12-13 (before the 16:52Z run): §9.312 CLEARED the corrected `block_sr_tidy.sh` (1597ed8e), now and once more after the
proof.** Order for JP: tidy -> DONE -> block_sr_proof.sh unchanged -> output + pack to CC. Neither has run yet.

**UPDATE 2026-12-13 (03:29Z): the tidy block ran and STOPPED, nothing changed: hot 113 lines, numonly 996.** Cause
confirmed on PA: exactly those two tracked files differ. CC's 68 was the wrong log line: "HOT rows 68" counts
name+verse pairs after hand rulings (`build_entity_binding.py:429`); the file gets one line per word (`:208,441`) =
the sum of the two "multi same-name (HOT hand-check)" lines, 111 + 2 = 113. Block corrected 68 -> 113 (one line of
words, one check), re-tested in a throwaway clone; back to the ruling chat, the corrected block is NOT cleared yet.
**For the run after the proof, take the hot figure from those two lines, not from "HOT rows".**

**UPDATE 2026-12-13 (later): §9.311 CLEARED `block_sr_tidy.sh`, now and once more after the proof.** Order for JP: tidy ->
DONE -> block_sr_proof.sh unchanged -> output + pack to CC. After the proof read its 8b.3 binding log: if the HOT /
number-only counts are not 68 / 996, change only those two figures (and the words naming the 12/8 chain) in the tidy
block, then JP runs it before the re-freeze block. Report the kjv_strongs line on the rebuilt copy. On a STOP partway
the copies stay until the ruling chat has read it.

**UPDATE 2026-12-13: the copy proof STOPPED at its early checks (02:57Z, "uncommitted changes on PA; nothing done";
no copy, no `started` mark, so the same block can be pasted again).** Likely cause, PA's own list not yet seen: the
12/8 redraw's chain. `build_entity_binding.py:437-443` (8b.3) rewrites two TRACKED files, `scripts/pn_binding_hot.txt`
+ `pn_binding_numonly.txt`, on every run; its 12/8 log says 68 / 996, the repo has 110 / 1,200, and no block put them
back (the trap is written down in HANDOFF_rebuild_trap_fix.md:127; CC missed it). No build or proof step reads them.
Put-back block `drafts/SPLIT_DOUBLES/block_sr_tidy.sh` (a write to PA's checkout, no database; STOPs unless exactly
those two files differ with those counts; saves them first), tested in a throwaway clone: sent to the ruling chat,
NOT cleared. **The proof's own chain will rewrite both again: run the put-back after it too, before the re-freeze.**

**UPDATE 2026-12-12: the copy proof is CLEARED (§9.310); block_sr_proof.sh handed to JP, not yet run.** A STOP or
CHECK, inside not 0, outside not the 19, or any unplaced slot but Mat 25:26 old @15 goes to the ruling chat before
anything else runs. Read by eye: kjv_strongs on the chain's rebuilt copy (printed, not gated). On a STOP the copies
stay on PA (~900,000 KB) and no pack is made. Then: the output with CC's read, then the re-freeze block.

**UPDATE 2026-12-10 (later): B's write program + copy-proof block DRAFTED; sent to the ruling chat. Nothing run.**
- Program `scripts/apply_split_refusal_20261210.py` (b94cf5fe): check / apply / after / undo on the 198's shape,
  plus read-only proof modes digest / kjv / chaincompare / forms. Writes the rows file (now committed at
  `drafts/SPLIT_DOUBLES/rows_split_refusal_redraw.tsv`, same sha 9f0ac741…): 360 words rows (2,420 cells), 327
  form slots, ids 324/325 -> superseded + 2 new EU-Job22:8 rows at @2 = 691 changes. Active stays 1,826; the
  member list changes (new pin `abp_corrections_active_live_20261210.txt`, sha 24e7aaab…, moves AFTER `after`).
  Test `tests/test_split_refusal_write.py` (14) in ci.yml + pre-commit.
- Copy-proof block `drafts/SPLIT_DOUBLES/block_sr_proof.sh` (REF b94cf5fe): live read-only (kjv read + the
  backup copy); on the copy: check/apply/after, undo -> back byte for byte, apply again = same; the WHOLE chain
  re-run on the written copy (chain_on_copy.py) vs the written copy (inside 177: 0 cells; outside exactly the
  redraw's 19, `outside_split_redraw_20261208.tsv`); step 9 + 9a dry run + the 327-line forms read; label counts
  gated after every step. Two copies: 08:30-14:30 UTC STOP, home bound 8,000,000 KB (as 9.306 (b)).
- CC's prediction: chain step problems 0 (the Job 22:8 skip gone); build-equal PASS; builder base 391,147; the
  dry run leaves 1 fill slot unplaced (Mat 25:26 old @15 έσπειρα G4687 insert, key-1 English "I" no longer on
  that number) -> forms 326 rebuilt + 1 not -> the re-freeze block is owed next (the 198's path).
- In-session reviewer (one reader, one round): program "no bug"; block CLEAR (live read-only: the kjv read,
  the read-only backup source, stat). Its notes: the 9.306 (b) bound/window need no separate ruling (name the
  source); `_val` on an integer column holding '' would raise a plain error, not a Stop - unreachable, the rows
  file is pinned.
- Next after the ruling: JP runs the block; pack `~/edition_upgrade_runs/sr_proof_20261210.tgz`; then the
  re-freeze block, then the live block, pins, 1a check. HOLD stays (9.309 (8)).

**SUCCESSOR START (2026-12-10, after §9.309).** Rulings only in `DESIGN_q2_build.md` §9 (this lane §9.299-§9.309).
Nothing from B is on live. THE HOLD stays past B's pin commit (§9.309 (8)) until the 19 outside cells are settled.
**Your job: draft B's write program (the 198's path, see "The 198's path" below) + the copy-proof block, get
the reviewer's verdict, and send all three to the ruling chat with §9.309 (6)'s answer. No live write is cleared.**
- The rows file to write from: `rows_split_refusal_redraw.tsv` (2,751 lines, sha 9f0ac741…8d1d5e), on PA in
  `~/edition_upgrade_runs/split_redraw_20261208/redraw/` and locally `abp_helps/split_redraw_x/x1208/…/redraw/`.
  Header table/verse/position/column/before/after/type/how: words 2,420 cells (360 rows), abp_surface 327
  form lines (replaced 167 / leaves 80 / lands 80), abp_corrections 4 lines (ids 324/325 superseded + 2 new EU rows).
- Conditions still owed: (10) after-figures; (12) build-equal on the copy, every column, + 9/9a on a copy carrying
  B's write rebuild exactly the moved forms; (13) SPLIT-DOUBLE 1,024 / -2 396 / active 1,826 gated every step;
  §9.309 (5) the two notes (Mat 8:2 rows 11-12 note 95689a29, Rom 9:20 rows 17-18 note f9b814cc): print each
  note's span text before and after; a change = STOP.
- **§9.309 (6) answer, verified 12/10 (send it with the program):** words has 16 columns: `id` (integer row id,
  renumbered by any rebuild; nothing stores it — only in-query self-joins, views_lexicon.py:339, ai.py:390) + 15
  the trail/read compare (`cols_words` in the trail meta): verse_id, position, english, english_head, strongs,
  strongs_base, greek_pos, bracket_id, italic, italic_words, smcap_words, is_pn, morph, lemma, english_head_norm.
  The read digests ALL 15 per row (`read_split_refusal_redraw_20261203.py:157,176-200`), so every column is
  "compared by the redraw read"; the rows file carries the 9 that differ in the 177 (english 360, strongs 359,
  strongs_base 359, lemma 335, morph 329, english_head 312, english_head_norm 312, italic_words 34, italic 20);
  greek_pos, bracket_id, smcap_words, is_pn are equal to live on all 360 rows. **kjv_strongs is NOT a words
  column:** it is its own table (word_id, strongs_id) keyed to `kjv_words.word_id` (views_kjv.py:104,181;
  apply_kjv_shift_20261123.py:112-114), the KJV's own word list. The build's `DELETE FROM words`
  (build_words_from_abp.py:2930) and B's row moves never touch it. Still to show, per (6): its row count (and a
  digest) on live and on the copy, before and after — put that in the copy-proof block.
- CC's miscount (§9.309 (1)): the Hebrew-to-'*' cells among the 19 are 8, not 7.

**UPDATE 2026-12-10:** the 12/8 re-run (REF b451c933, run 12/10 03:55Z) ran DONE end to end; read PASS.
Words 626,309 at the end; 379 keys differ from live = B's 360 rows (equal to the re-proof's 360, D3 PASS)
+ 19 cells outside the 177, all 19 inside §9.97's 58 identity changes (live's words were set by 8b.2 on 11/6
before 8b.3 re-derived the identity on 11/7; 8b.2 never re-ran) - their own item. ABPTAG 16 equal to live.
1Co 3:8 @10/11 ends equal to live. Report sent to the ruling chat; waiting on the visible after-state ruling.
Pack: `abp_helps/split_redraw_x/x1208/`.

**UPDATE 2026-12-08 (later):** §9.308 accepted the STOP and the fold. Fold landed b451c933 (reviewer CLEAR).
Item (4) list: 12 one-time writes since 11/6, each checked against code + the 12/8 run's corrections log —
all re-applied by the chain (correction rows 1,826 = 139 prose + 1,687 words, all landed but the 2 known
Job 22:8 skips; R2 = the build's own §9.88 rule; SLOT3 = pn_slot_rulings.tsv in 8b.3; REKEY re-derived by 8b.3
per §9.97; KJV tag batches: no chain step writes kjv_strongs; forms: the 11/29 fill in 9a) except ABPTAG, now
folded. Nothing new to report before the re-run. Re-run block `drafts/SPLIT_DOUBLES/block_split_redraw_1208.sh`
(REF b451c933, reviewer CLEAR per §9.308 (6)); the §9.308 (5) removal of the 12/3 and 12/7 folders + tgz runs first.

**UPDATE 2026-12-08:** §9.307 re-declared EXPECT; the re-run (folder `split_redraw_20261207`, REF 255e6ec7)
STOPPED again at 8b.2 dry, past the split check: abp-tag row (23928,2) 1Th 1:1 words G4610 vs identity G4609.
Cause: §9.96's 16-row ABPTAG restore was a one-time hand step on live (11/6, between 8b.1 and 8b.2) and was
never folded into the rebuild chain (`restore_frozen_pn.py` skips abp-tag rows by design). All 16 sit at their
11/6 off-record values at the stop. Any fresh rebuild halts here until the fold lands. Waiting on the ruling
chat for the fold (CC's pick: a pinned 16-row file applied in 8b.1, guarded per row). Read not run; home is
now 8,034,668 KB, above the block's 8,000,000 bound. Pack: `abp_helps/split_redraw_x/x1207/`.

**UPDATE 2026-12-07:** §9.305 ruled the redraw (build + whole chain + 8b on a copy, `scripts/chain_on_copy.py`
+ `read_split_refusal_redraw_20261203.py`, block `drafts/SPLIT_DOUBLES/block_split_redraw.sh`); §9.306 cleared it.
The 12/7 run STOPPED (CHECK) at 8b.2 dry: `retire_hebrew_identity.py`'s EXPECT is still the 11/06 split, while
live's identity table is the §9.97 edition split (3,671 / 10,246 / 12,216 / 4,382 / 1,963) since the 11/22 swap -
a stale figure, not lane A. Pack: `abp_helps/split_redraw_x/`. Waiting on the ruling chat (CC's pick: re-declare
EXPECT to §9.97's split, one reader, then re-run the block under a new folder). The text below is the 12/2 state.

**SUCCESSOR START (2026-12-02).** Rulings live ONLY in `DESIGN_q2_build.md` §9 (this lane: §9.299-§9.304).
Nothing from lane B is written to live. **Your first job is to wait for the ruling chat's answer to the
finding below** — do not draft B's write program until it rules.

## Where it stands
- **The defect (§9.300-9.302):** `_split_compounds` hands a helper word ("I", "to", "his", "the") from a
  pooled ABP phrase to a blank neighbour because the word appears in that number's Strong's text, so the verb's
  meaning stays on a pronoun/particle (Mat 25:21: "I" on καθίστημι, "will place you" on σέ). 184 moves by the
  rule; 179 refused, 5 exempt (the later backwards-pairing swap already repairs them).
- **Lane A = the build change, ACCEPTED (§9.303, §9.304):** e59da770 + the in-order fix 4dd2ca89.
  `build_words_from_abp.py` sha 03943a74…. Accepted figures: OFF 17,462 moves, ON 17,281 = 17,462 − 179 − 2
  (2 kept with their phrase: Act 24:23, Psa 81:14); 177 verses / 360 changed rows.
- **THE HOLD IS ON:** `REBUILD_HOLD` in `build_words_from_abp.py` stops every full words build ("STOP: words
  rebuild on hold"); `/rebuild-words` carries the ON HOLD note. It is lifted only by B's pin commit, by ruling
  (§9.302 (2)). Do not lift it for a proof (§9.304 (15)).
- **Lane B = the live write.** Rows file `rows_split_refusal.tsv` (2,482 lines, sha d627c792…) was drawn by
  `scripts/read_split_refusal_draft_20261201.py` and ACCEPTED for the copy proof (§9.304). It sits on PA in
  `~/edition_upgrade_runs/split_laneb_draft_20261201/draft/` and locally in `abp_helps/split_laneb_draft_x/`
  (gitignored). §9.304 set conditions (10)-(15) for the write program and copy proof.

## THE FINDING (12/2) — the rows file is not "build-equal" in 18 verses
- The draft re-ran only the build function (+ the app step, BibleHub on). A real rebuild then runs
  `scripts/finish_rebuild.sh` and /rebuild-words 8b. CC's condition-(4) answer ("a rebuild with A writes the
  same") was never checked against that chain.
- **Confirmed:** finish step 2 `fix_idios_own.py` targets exactly the shape the changed build leaves in the
  "his/their/your own" verses — the phrase on the article G3588, an EMPTY ἴδιος G2398 right next to it — and
  moves the phrase onto ἴδιος. 19 refused moves in 18 verses: 1Co 3:8, 1Co 7:37, 1Th 2:14, 1Th 2:15, 1Th 4:11,
  1Ti 3:12, 2Pe 3:17, Act 1:7, Act 21:6, Act 24:23, Heb 9:12, Jas 1:14, Joh 1:11 (×2), Joh 10:3, Joh 10:4,
  Joh 19:27, Jud 1:6, Mat 25:15. So a rebuild would write 'his own' on ἴδιος, not on the article as the rows
  file says, and the rows file's after-state is the very click-target defect that step repairs.
  (Adjacency confirmed in the rows file, e.g. Joh 1:11 @1 'his own' G3588, @2 blank G2398. Its same-bracket
  test was not checked.)
- **Not checked at all:** the other finish steps over the NEW rows — import_tipnr (is_pn), fix_subject_reorder,
  fix_mat25_37, fix_supplied_attach, fix_theos_filler_tags, fix_split_merges (it has patches in Luk 6:46,
  Mar 11:28 and Mat 1:19, at other positions), fix_kyrios_mistags, fix_merge_misses, dedup_words,
  fix_bracket_punct, the verses corrections, fix_emdash, fix_split_flip, the words corrections — and 8b / lane-3.
- What D2 proved ("live = the OFF build") is only that the chain left the OLD rows alone. It says nothing
  about the new ones.

## What the next step needs (for the ruling chat to choose; CC's pick first)
1. **(CC's pick) Re-draw B's after-state from the build PLUS the finish chain.** The honest oracle is a full
   build + `finish_rebuild.sh` (+ 8b) on a throwaway copy, with A, diffed against live: the diff IS lane B's
   rows. Because of the hold, this needs a proof entry point that runs the build on a copy that can never be
   swapped, with the hold kept in `main()`. That is §9.304 (15)'s question, and it goes to the ruling chat.
2. A cheaper alternative: walk each finish step's pattern over the 360 new rows by hand/script and re-draw.
   This is weaker, because it repeats the "by construction" proof §9.304 (12) rejects.
- Visible-change note for the ruling chat: in the 18 verses the reader would end with 'his own' as one chip
  on ἴδιος (the correct click target), not on the article. That is a different holder from what §9.302
  approved ("one chip on its holder"), so it needs a look.

## Still owed after the redraw (from §9.302-9.304)
(10) the check prints the after-figures (words 626,309 / verses 31,237 / abp_surface 394,382 / active 1,826;
whether the floor moves); (11) the form lines by kind against the forms that change place; (12) build-equal
proved on the copy, every column, and the re-frozen fill restoring the written forms table (the 198's path:
copy proof → restore dry run → re-freeze block → live → pins → 1a check); (13) SPLIT-DOUBLE 1024 /
SPLIT-DOUBLE-2 396 / active 1,826 gated at every step; (14) the notes listing before any write (3 word-spot
notes sit in these verses; a note on a changed row goes to the ruling chat); Job 22:8's EU-Job22:8 re-key
(ids 324/325 superseded + 2 new rows), re-derived from the new after-state.
Then: the 31 held words, then the 3 held from before (Exo 33:3, Eze 28:3, Eze 36:14), each its own item.

## The 198's path (copy this, don't re-derive)
`scripts/apply_split_doubles_20261128.py` (check/apply/after/undo) and the blocks `block_nd_proof.sh` →
`block_nd_refreeze.sh` → `block_nd_apply_live.sh` → `block_nd_check_1129.sh` in `drafts/SPLIT_DOUBLES/`.
B is wider than the 198: it writes english / english_head / italic / italic_words / greek_pos as well as the
Greek-word columns, and it moves forms rather than dropping them.
