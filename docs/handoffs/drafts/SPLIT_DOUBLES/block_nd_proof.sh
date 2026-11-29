set +H
D=~/edition_upgrade_runs/nd_proof_20261129
Z=~/edition_upgrade_runs/nd_proof_20261129.tgz
if [ -e "$D/started" ]; then echo "ND PROOF: STOP - already ran, kept in $D"; else
mkdir -p "$D"
A="$D/proof_$(date -u +%H%M%S).log"
( set -uo pipefail
  REF=4d0a952f
  XP=1ce46b4c50014c4c5da54fb94402147d500eb86954b8c125a99a4f27a5049c6d   # apply_split_doubles_20261128.py (9.293 (5))
  XT=50ee048df3232e88d94f792b7f713446c2ab3ffc7ae44d9da687b6384ccc1cff   # split_doubles_proof_20261126.py (save / compare --plan / restore)
  XF=a0777ea9a85fe0b6b5b28a40edd012af1cbe753d650c869899cb9283baf142f0   # the frozen fill, 11/27 (9.286, 9.290)
  XB4=c739a168a067e290f341ea84c58cf606b1f2393d0e4ed245cdebb2560b7b2ec7  # the 11/27 pre-fill table, 391,142 (9.290)
  XHOME_MAX=8300000                                                     # KB: STOP before the copy above this
  P=scripts/apply_split_doubles_20261128.py
  T=scripts/split_doubles_proof_20261126.py
  FILL=tests/fixtures/rebuild_trap/abp_surface_fill_20261127.tsv
  LEX=abp_helps/analytical_lexicon.tsv
  PF=~/abp_surface_prefill_20261127.db
  BH=~/bible-db/bh_scrape.db
  LIVE=~/bible-db/bible.db
  C=$D/proof.db
  export PYTHONIOENCODING=utf-8 PYTHONDONTWRITEBYTECODE=1 GIT_OPTIONAL_LOCKS=0
  h() { cut -d' ' -f1 <<< "$(sha256sum < "$1")"; }
  n() { python3 -c "import sqlite3,sys; print(sqlite3.connect('file:'+sys.argv[1]+'?mode=ro', uri=True).execute('SELECT count(*) FROM abp_surface').fetchone()[0])" "$1"; }
  led() { python3 -c "
import sqlite3, sys
c = sqlite3.connect('file:' + sys.argv[1] + '?mode=ro', uri=True)
g = dict(c.execute(\"SELECT ledger_ref, count(*) FROM abp_corrections WHERE ledger_ref IN ('SPLIT-DOUBLE', 'SPLIT-DOUBLE-2') GROUP BY ledger_ref\"))
a = c.execute(\"SELECT count(*) FROM abp_corrections WHERE status='active' AND applied_at='ingest'\").fetchone()[0]
print('ledger rows: SPLIT-DOUBLE %d, SPLIT-DOUBLE-2 %d; active %d' % (g.get('SPLIT-DOUBLE', 0), g.get('SPLIT-DOUBLE-2', 0), a))
" "$1"; }
  ledis() { L=$(led "$C"); echo "$L"; [ "$L" = "ledger rows: SPLIT-DOUBLE 1024, SPLIT-DOUBLE-2 $1; active $2" ] || { echo "ND PROOF RESULT: STOP - ledger counts not as expected (1024 / $1 / $2) (copy kept)"; exit 1; }; }
  same() { grep -qE "inside +the plan's verses: same [0-9,]+ / only new 0 / only old 0 / differs 0" "$1" \
           && grep -qE "outside the plan's verses: same [0-9,]+ / only new 0 / only old 0 / differs 0" "$1"; }
  cmp2() { python3 -u "$T" compare "$1" "$2" --verses "$C" --plan 20261128 --out "$3.tsv" | tee "$3.out" && same "$3.out"; }
  echo "ND PROOF - the not-detected split words on a whole-file copy only, nothing written to live - REF $REF - PA HEAD $(git -C ~/bible-db log -1 --format=%h) - $(date -u +%FT%TZ)"
  cd ~/bible-db || { echo "ND PROOF: STOP - no ~/bible-db"; exit 1; }
  t=$(date -u +%H%M)
  if [ "$((10#$t))" -ge 1130 ] && [ "$((10#$t))" -lt 1430 ]; then echo "ND PROOF: STOP - too near the 13:30 UTC nightly (11:30-14:30); nothing done"; exit 1; fi
  git merge-base --is-ancestor "$REF" HEAD || { echo "ND PROOF: STOP - PA does not have $REF (run deploy.sh); nothing done"; exit 1; }
  git diff --quiet "$REF" HEAD -- scripts tests docs/handoffs/drafts/SPLIT_DOUBLES/rows_split_not_detected_20261128.tsv || { echo "ND PROOF: STOP - scripts, tests or the rows file changed since $REF; nothing done"; exit 1; }
  [ -z "$(git status --porcelain --untracked-files=no -- scripts tests)" ] || { echo "ND PROOF: STOP - uncommitted changes in scripts/tests on PA; nothing done"; exit 1; }
  for x in "$P:$XP" "$T:$XT" "$FILL:$XF" "$PF:$XB4"; do
    f=${x%%:*}; want=${x##*:}
    [ -s "$f" ] || { echo "ND PROOF: STOP - missing or empty: $f; nothing done"; exit 1; }
    k=$(h "$f"); [ "$k" = "$want" ] || { echo "ND PROOF: STOP - $f is not the pinned file ($k); nothing done"; exit 1; }
  done
  [ -s "$LEX" ] && [ -s "$BH" ] || { echo "ND PROOF: STOP - missing $LEX or $BH; nothing done"; exit 1; }
  echo "pinned files: program, proof tool, frozen fill 11/27, pre-fill table 11/27: all as pinned; lexicon file and bh_scrape.db present"
  [ "$(basename "$C")" = proof.db ] && [ "$C" != "$LIVE" ] || { echo "ND PROOF: STOP - the copy path is wrong; nothing done"; exit 1; }
  dk0=$(cut -f1 <<< "$(du -sk ~ 2>/dev/null)"); echo "home in use before: $dk0 KB (STOP above $XHOME_MAX KB; the copy adds about 442,000 KB, the saved tables about 120,000 more while they exist)"
  [ -n "$dk0" ] && [ "$dk0" -le "$XHOME_MAX" ] || { echo "ND PROOF: STOP - home is above the bound (or du gave nothing); nothing done"; exit 1; }
  : > "$D/started"
  echo "=== 1 a whole-file copy of live (sqlite backup; live opened read-only) - $(date -u +%FT%TZ) ==="
  python3 - "$LIVE" "$C" > "$D/copy.out" 2>&1 <<'PY'
import os, sqlite3, sys
sys.path[0] == "" and sys.path.pop(0)
live, dst = sys.argv[1], sys.argv[2]
s = sqlite3.connect("file:%s?mode=ro" % live, uri=True, timeout=60)
print("live journal mode (read): %s" % s.execute("PRAGMA journal_mode").fetchone()[0])
d = sqlite3.connect(dst)
s.backup(d)
d.execute("PRAGMA journal_mode=DELETE")
d.close()
s.close()
c = sqlite3.connect("file:%s?mode=ro" % dst, uri=True)
print("copy quick_check: %s" % c.execute("PRAGMA quick_check").fetchone()[0])
print("copy abp_surface: %d" % c.execute("SELECT count(*) FROM abp_surface").fetchone()[0])
c.close()
print("copy: %d bytes" % os.path.getsize(dst))
PY
  rc=$?; cat "$D/copy.out"; echo "copy exit $rc (expect 0)"
  [ "$rc" = 0 ] && grep -qx "live journal mode (read): delete" "$D/copy.out" && grep -qx "copy quick_check: ok" "$D/copy.out" \
    && grep -qx "copy abp_surface: 394553" "$D/copy.out" || { echo "ND PROOF RESULT: STOP at the copy (kept in $D); log to the ruling chat"; exit 1; }
  ledis 0 1430
  python3 -u "$T" save "$C" "$D/before.db" || { echo "ND PROOF RESULT: STOP at saving the starting table (copy kept)"; exit 1; }
  echo "=== 2 the write, on the COPY only (check / apply / after with --db) - $(date -u +%FT%TZ) ==="
  for m in check apply after; do
    python3 -u "$P" "$m" --db "$C" || { echo "ND PROOF RESULT: STOP at $m on the copy (kept in $D); log to the ruling chat"; exit 1; }
  done
  ledis 396 1826
  python3 -u "$T" save "$C" "$D/written.db" || { echo "ND PROOF RESULT: STOP at saving the written table (copy kept)"; exit 1; }
  echo "=== 3 the way back, on the COPY: undo, then check reads every before-value again - $(date -u +%FT%TZ) ==="
  python3 -u "$P" undo --db "$C" && python3 -u "$P" check --db "$C" > "$D/check_after_undo.out" 2>&1 \
    || { tail -n 20 "$D/check_after_undo.out" 2>/dev/null; echo "ND PROOF RESULT: STOP at the way back (copy kept)"; exit 1; }
  tail -n 2 "$D/check_after_undo.out"
  ledis 0 1430
  python3 -u "$T" save "$C" "$D/undone.db" && cmp2 "$D/undone.db" "$D/before.db" "$D/undone_vs_before" \
    || { echo "ND PROOF RESULT: STOP - after undo the table is not the starting table (copy kept)"; exit 1; }
  echo "after undo, abp_surface = the starting table, every slot: yes"
  echo "=== 4 the write again, on the COPY; it must give the same written table - $(date -u +%FT%TZ) ==="
  python3 -u "$P" apply --db "$C" && python3 -u "$P" after --db "$C" > "$D/after2.out" 2>&1 \
    || { tail -n 20 "$D/after2.out" 2>/dev/null; echo "ND PROOF RESULT: STOP at the second write (copy kept)"; exit 1; }
  tail -n 2 "$D/after2.out"
  ledis 396 1826
  python3 -u "$T" save "$C" "$D/written2.db" && cmp2 "$D/written2.db" "$D/written.db" "$D/written2_vs_written" \
    || { echo "ND PROOF RESULT: STOP - the second write did not give the same table (copy kept)"; exit 1; }
  echo "the second write = the first, every slot: yes"
  rm -- ~/edition_upgrade_runs/nd_proof_20261129/before.db ~/edition_upgrade_runs/nd_proof_20261129/undone.db ~/edition_upgrade_runs/nd_proof_20261129/written2.db \
    && echo "the three check tables removed (written.db kept for the re-freeze)"
  echo "=== 5 rebuild-words step 9's builders, on the COPY only - $(date -u +%FT%TZ) ==="
  python3 -u scripts/build_abp_surface.py "$C" --bh "$BH" > "$D/s9_build.out" 2>&1; r=$?; tail -4 "$D/s9_build.out"; echo "build_abp_surface exit $r; table $(n "$C") - $(date -u +%T)"
  [ "$r" = 0 ] || { echo "ND PROOF RESULT: STOP in step 9 (copy kept)"; exit 1; }
  python3 -u scripts/backfill_abp_surface.py "$C" --bh "$BH" --apply > "$D/s9_backfill.out" 2>&1; r=$?; tail -4 "$D/s9_backfill.out"; echo "backfill_abp_surface exit $r; table $(n "$C") - $(date -u +%T)"
  [ "$r" = 0 ] || { echo "ND PROOF RESULT: STOP in step 9 (copy kept)"; exit 1; }
  python3 -u scripts/backfill_pn_surface.py "$C" --bh "$BH" --apply > "$D/s9_pn.out" 2>&1; r=$?; tail -4 "$D/s9_pn.out"; echo "backfill_pn_surface exit $r; table $(n "$C") - $(date -u +%T)"
  [ "$r" = 0 ] || { echo "ND PROOF RESULT: STOP in step 9 (copy kept)"; exit 1; }
  python3 -u scripts/build_abp_translit.py "$C" > "$D/s9_translit.out" 2>&1; r=$?; tail -3 "$D/s9_translit.out"; echo "build_abp_translit exit $r - $(date -u +%T)"
  [ "$r" = 0 ] || { echo "ND PROOF RESULT: STOP in step 9 (copy kept)"; exit 1; }
  NB=$(n "$C"); echo "NEW BUILDER BASE: $NB (the 11/27 base was 391,142)"
  ledis 396 1826
  echo "=== 6 the new builder table, saved (the candidate pre-fill table) ==="
  python3 -u "$T" save "$C" "$D/builder.db" || { echo "ND PROOF RESULT: STOP at saving the builder table (copy kept)"; exit 1; }
  echo "=== 7 the new builder table against the 11/27 pre-fill table (read-only) ==="
  python3 -u "$T" compare "$D/builder.db" "$PF" --verses "$C" --plan 20261128 --out "$D/builder_vs_prefill.tsv" || { echo "ND PROOF RESULT: STOP at the compare (copy kept)"; exit 1; }
  echo "=== 8 restore DRY RUN of the 11/27 frozen fill on the copy's builder table (writes only its report) - $(date -u +%FT%TZ) ==="
  python3 -u scripts/restore_surface_fill.py "$C" --snapshot "$FILL" --lexicon "$LEX" --base "$NB" --report "$D/restore_dry.tsv" > "$D/restore_dry.out" 2>&1; r=$?
  sed -n '/^SUMMARY/,$p' "$D/restore_dry.out"; echo "restore dry run exit $r (0 = every slot placed, 1 = slots listed as unplaced; both are a measurement)"
  grep -q "RESULT: DRY RUN COMPLETE" "$D/restore_dry.out" || { echo "ND PROOF RESULT: STOP - the dry run did not complete (copy kept)"; exit 1; }
  echo "every unplaced slot, with its reason, is listed in restore_dry.out and restore_dry.tsv (both packed)"
  echo "=== 9 the copy removed ==="
  rm -- ~/edition_upgrade_runs/nd_proof_20261129/proof.db && [ ! -e "$C" ] && echo "the copy removed: yes" || { echo "ND PROOF RESULT: CHECK - measured, but the copy could not be removed"; exit 1; }
  ls -la "$D" | grep -v "^total"
  echo "home in use after: $(cut -f1 <<< "$(du -sk ~ 2>/dev/null)") KB (before $dk0 KB)"
  echo "ND PROOF RESULT: DONE - measured on a copy; nothing written to live"
) 2>&1 | tee "$A"; echo "exit=${PIPESTATUS[0]}"
if [ -e "$D/started" ] && [ ! -e "$D/proof.db" ] && [ -z "$(ls "$Z" 2>/dev/null)" ]; then tar czf "$Z" -C ~/edition_upgrade_runs nd_proof_20261129 && echo "PACKED: $Z ($(stat -c %s "$Z") bytes)"; fi
fi
