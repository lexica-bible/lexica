set +H
D=~/edition_upgrade_runs/sr_proof_20261210
Z=~/edition_upgrade_runs/sr_proof_20261210.tgz
if [ -e "$D/started" ]; then echo "SR PROOF: STOP - already ran, kept in $D"; else
mkdir -p "$D"
A="$D/proof_$(date -u +%H%M%S).log"
( set -uo pipefail
  REF=b94cf5fe
  XP=b2206e291960eb55e1b526308cc3294aa8fbde343df6ca7ef2333b417456f00b   # apply_split_refusal_20261210.py (lane B's write program)
  XT=c35b21340df450bd648cf10ad6d01b7b587fe54d49c85029b89c2717894ee36e   # split_doubles_proof_20261126.py (save / compare --plan 20261210)
  XC=2e8b8b93b2310c06ca2529d967f2567d02c411ecf547894ed97c706b0a585d4c   # chain_on_copy.py (the proof entry point, 9.305 (5))
  XG=5f04a55e4cec36ec438791cab32686ba9e1947f870486f6fa24374b857728284   # live_guard/sitecustomize.py (the live guard)
  XB=03943a744bba686b81019f827c57a4c5999b4386b2ea0fc80079b47073a31aa7   # build_words_from_abp.py, lane A + the order fix (9.304 (1)), REBUILD_HOLD set
  XRS=7b9fc9d5e815614239ab14d9dfce2fc1245ab049d4fc65a9e2a072c3d3ba6bc9  # restore_surface_fill.py (its pins: the 11/29 fill, base 391,147)
  XF=9a890abb13e90effe69e9d1f361c5bca55821b08407b166ec979d8016b927ace   # the frozen fill, 11/29 (9.297)
  XPF=3f4dfce012b1506feca3bb1391105019d3a4f6baaf2350af23742a85e6e4a507  # the 11/29 pre-fill (builder) table, 391,147
  XRF=8723e78de7bb68a1a9f21d74d735e707ccc43ae75d644fca154d91d907570d58  # the 12/2 re-proof's refused.tsv (the chain's --keep-verses)
  XROWS=9f0ac741e1ca98f8b5201b3ec250b2247ad10f55a2b09b6a9278c30e8c8d1d5e # the rows file (9.309 (3)): repo copy = the redraw's own
  XOUT=077cf6e126426b4460ecb16c4530d3f89680df2d6f3f79df175e870ccc63d5c4 # the redraw's outside.tsv (19 cells): repo copy = the redraw's own
  XHOME_MAX=8000000                                                     # KB: STOP before the copy above this (as 9.306 (b))
  P=scripts/apply_split_refusal_20261210.py
  T=scripts/split_doubles_proof_20261126.py
  CH=scripts/chain_on_copy.py
  GU=scripts/live_guard/sitecustomize.py
  BW=scripts/build_words_from_abp.py
  RS=scripts/restore_surface_fill.py
  FILL=tests/fixtures/rebuild_trap/abp_surface_fill_20261129.tsv
  ROWS=docs/handoffs/drafts/SPLIT_DOUBLES/rows_split_refusal_redraw.tsv
  OUT=docs/handoffs/drafts/SPLIT_DOUBLES/outside_split_redraw_20261208.tsv
  RROWS=~/edition_upgrade_runs/split_redraw_20261208/redraw/rows_split_refusal_redraw.tsv
  ROUT=~/edition_upgrade_runs/split_redraw_20261208/redraw/outside.tsv
  REFUSED=~/edition_upgrade_runs/split_laneb_draft_20261201/proof/refused.tsv
  PF=~/abp_surface_prefill_20261129.db
  LEX=abp_helps/analytical_lexicon.tsv
  BH=~/bible-db/bh_scrape.db
  NOTES=~/bible-db/notes.db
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
  gate13() { L=$(led "$1"); echo "(13) $2: $L"; [ "$L" = "ledger rows: SPLIT-DOUBLE 1024, SPLIT-DOUBLE-2 396; active 1826" ] || { echo "SR PROOF RESULT: STOP - (13) the label counts are not 1024 / 396 / 1826 at: $2 (copies kept)"; exit 1; }; }
  dig() { python3 -u "$P" digest --db "$1" | grep '^DIGEST' > "$2" && [ "$(wc -l < "$2")" = 5 ] && sed 's/^/  /' "$2"; }
  same() { grep -qE "inside +the plan's verses: same [0-9,]+ / only new 0 / only old 0 / differs 0" "$1" \
           && grep -qE "outside the plan's verses: same [0-9,]+ / only new 0 / only old 0 / differs 0" "$1"; }
  FL=""
  echo "GATE REF ${REF} - SR PROOF - the split refusal's lane B write on a whole-file copy only (DESIGN 9.304 (10)-(14), 9.309 (3)-(6)); nothing written to live - PA HEAD $(git -C ~/bible-db log -1 --format=%h) - $(date -u +%FT%TZ)"
  cd ~/bible-db || { echo "SR PROOF: STOP - no ~/bible-db"; exit 1; }
  t=$(date -u +%H%M)
  if [ "$((10#$t))" -ge 830 ] && [ "$((10#$t))" -lt 1430 ]; then echo "SR PROOF: STOP - 08:30-14:30 UTC: the run holds two copies and must be clear of the 13:30 nightly; nothing done"; exit 1; fi
  git merge-base --is-ancestor "$REF" HEAD || { echo "SR PROOF: STOP - PA does not have $REF (run deploy.sh); nothing done"; exit 1; }
  git diff --quiet "$REF" HEAD -- scripts tests abp_texts cert_manifest.json "$ROWS" "$OUT" || { echo "SR PROOF: STOP - scripts, tests, abp_texts, the feed manifest or the rows files changed since $REF; nothing done"; exit 1; }
  [ -z "$(git status --porcelain --untracked-files=no -- scripts tests abp_texts cert_manifest.json docs/handoffs/drafts/SPLIT_DOUBLES)" ] || { echo "SR PROOF: STOP - uncommitted changes on PA; nothing done"; exit 1; }
  for x in "$P:$XP" "$T:$XT" "$CH:$XC" "$GU:$XG" "$BW:$XB" "$RS:$XRS" "$FILL:$XF" "$PF:$XPF" "$REFUSED:$XRF" "$ROWS:$XROWS" "$RROWS:$XROWS" "$OUT:$XOUT" "$ROUT:$XOUT"; do
    f=${x%%:*}; want=${x##*:}
    [ -s "$f" ] || { echo "SR PROOF: STOP - missing or empty: $f; nothing done"; exit 1; }
    k=$(h "$f"); [ "$k" = "$want" ] || { echo "SR PROOF: STOP - $f is not the pinned file ($k); nothing done"; exit 1; }
  done
  [ -s "$LEX" ] && [ -s "$BH" ] && [ -s "$NOTES" ] || { echo "SR PROOF: STOP - missing $LEX, $BH or $NOTES; nothing done"; exit 1; }
  grep -qx "SURFACE_FLOOR = 394382" scripts/health_check.py || { echo "SR PROOF: STOP - the health floor is not 394382; nothing done"; exit 1; }
  echo "pinned: the program, the proof tool, the entry point, the guard, the build (lane A, hold set), the restore, the 11/29 fill and pre-fill table, the 177-verse file; the rows file and outside.tsv = the redraw's own: all as pinned; lexicon file, bh_scrape.db, notes.db present; floor 394382"
  [ "$(basename "$C")" = proof.db ] && [ "$C" != "$LIVE" ] || { echo "SR PROOF: STOP - the copy path is wrong; nothing done"; exit 1; }
  for x in "$C" "$C.new" "$D/run"; do [ -e "$x" ] && { echo "SR PROOF: STOP - $x is already there; nothing done"; exit 1; }; done
  L0="$(stat -c %s "$LIVE") bytes, last write $(TZ=UTC date -r "$LIVE" +%FT%TZ)"; echo "live before: $L0"
  dk0=$(cut -f1 <<< "$(du -sk ~ 2>/dev/null)"); echo "home in use before: $dk0 KB (STOP above $XHOME_MAX KB; two copies about 900,000 KB, three saved form tables about 60,000 more)"
  [ -n "$dk0" ] && [ "$dk0" -le "$XHOME_MAX" ] || { echo "SR PROOF: STOP - home is above the bound (or du gave nothing); nothing done"; exit 1; }
  : > "$D/started"
  echo "=== 0 (6) kjv_strongs on LIVE (read-only) - $(date -u +%FT%TZ) ==="
  python3 -u "$P" kjv --db "$LIVE" | tee "$D/kjv_live_before.out" | grep '^kjv_strongs' || { echo "SR PROOF RESULT: STOP - kjv_strongs not read on live"; exit 1; }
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
for t in ("words", "verses", "abp_surface"):
    print("copy %s: %d" % (t, c.execute("SELECT count(*) FROM %s" % t).fetchone()[0]))
c.close()
print("copy: %d bytes" % os.path.getsize(dst))
PY
  rc=$?; cat "$D/copy.out"; echo "copy exit $rc (expect 0)"
  [ "$rc" = 0 ] && grep -qx "live journal mode (read): delete" "$D/copy.out" && grep -qx "copy quick_check: ok" "$D/copy.out" \
    && grep -qx "copy words: 626309" "$D/copy.out" && grep -qx "copy verses: 31237" "$D/copy.out" && grep -qx "copy abp_surface: 394382" "$D/copy.out" \
    || { echo "SR PROOF RESULT: STOP at the copy (kept in $D); log to the ruling chat"; exit 1; }
  gate13 "$C" "the copy, before the write"
  echo "the copy before the write:"; dig "$C" "$D/before.dig" || { echo "SR PROOF RESULT: STOP - digest (copy kept)"; exit 1; }
  cmp -s <(grep kjv_strongs "$D/before.dig" | cut -d' ' -f3,4) <(grep -o '[0-9,]* rows, sha256 [0-9a-f]*' "$D/kjv_live_before.out" | sed 's/,//g; s/ rows, sha256//') \
    && echo "(6) kjv_strongs: the copy = live (rows and sha256)" || { echo "SR PROOF RESULT: STOP - kjv_strongs on the copy is not live's (copy kept)"; exit 1; }
  echo "=== 2 the write, on the COPY only (check / apply / after with --db) - $(date -u +%FT%TZ) ==="
  for m in check apply after; do
    python3 -u "$P" "$m" --db "$C" --notes "$NOTES" || { echo "SR PROOF RESULT: STOP at $m on the copy (kept in $D); log to the ruling chat"; exit 1; }
    gate13 "$C" "after $m"
  done
  echo "the written copy:"; dig "$C" "$D/written.dig" || { echo "SR PROOF RESULT: STOP - digest (copy kept)"; exit 1; }
  echo "=== 3 the way back, on the COPY: undo, then check reads every before-value again - $(date -u +%FT%TZ) ==="
  python3 -u "$P" undo --db "$C" && python3 -u "$P" check --db "$C" --notes "$NOTES" > "$D/check_after_undo.out" 2>&1 \
    || { tail -n 20 "$D/check_after_undo.out" 2>/dev/null; echo "SR PROOF RESULT: STOP at the way back (copy kept)"; exit 1; }
  tail -n 2 "$D/check_after_undo.out"; gate13 "$C" "after undo"
  dig "$C" "$D/undone.dig" >/dev/null && cmp -s "$D/undone.dig" "$D/before.dig" || { diff "$D/before.dig" "$D/undone.dig"; echo "SR PROOF RESULT: STOP - after undo the copy is not the starting copy (copy kept)"; exit 1; }
  echo "after undo, words / abp_surface / abp_corrections / verses / kjv_strongs = the starting copy, byte for byte: yes"
  echo "=== 4 the write again, on the COPY; it must give the same written copy - $(date -u +%FT%TZ) ==="
  python3 -u "$P" apply --db "$C" && python3 -u "$P" after --db "$C" --notes "$NOTES" > "$D/after2.out" 2>&1 \
    || { tail -n 20 "$D/after2.out" 2>/dev/null; echo "SR PROOF RESULT: STOP at the second write (copy kept)"; exit 1; }
  tail -n 2 "$D/after2.out"; gate13 "$C" "after the second write"
  dig "$C" "$D/written2.dig" >/dev/null && cmp -s "$D/written2.dig" "$D/written.dig" || { diff "$D/written.dig" "$D/written2.dig"; echo "SR PROOF RESULT: STOP - the second write did not give the same copy (copy kept)"; exit 1; }
  echo "the second write = the first, every table, byte for byte: yes"
  python3 -u "$T" save "$C" "$D/written.db" || { echo "SR PROOF RESULT: STOP at saving the written form table (copy kept)"; exit 1; }
  echo "=== 5 (12) the whole rebuild chain on the WRITTEN copy (build -> 2b -> finish steps -> 8b -> 11; the guard refuses live in every step) - $(date -u +%FT%TZ) ==="
  python3 -u "$CH" --src "$C" --bh "$BH" --out "$D/run" --keep-verses "$REFUSED" > "$D/chain.out" 2>&1; r5=$?
  grep -E "^\[[0-9]+\]|problems the steps reported|^  - |CHAIN ON COPY RESULT|REBUILD_HOLD|guard fired|built copy at the end" "$D/chain.out"
  echo "chain exit $r5 (expect 0) - $(date -u +%FT%TZ)"
  [ "$r5" = 0 ] && [ -s "$D/run/built.db" ] || { echo "SR PROOF RESULT: STOP - the chain did not run to its end (copies kept; chain.out)"; exit 1; }
  grep -qx "problems the steps reported: 0" "$D/chain.out" && echo "  step problems 0 (the redraw had 1, the Job 22:8 skip; re-keyed, it no longer skips): yes" || { echo "  step problems 0: NO (listed above)"; FL="$FL chain-problems"; }
  gate13 "$D/run/built.db" "the chain's output"
  echo "=== 6 (12) build-equal, every words and verses column: the chain's output against the written copy (both read-only) - $(date -u +%FT%TZ) ==="
  python3 -u "$P" chaincompare --db "$C" --built "$D/run/built.db" --outside "$OUT" | tee "$D/chaincompare.out"; r6=${PIPESTATUS[0]}
  echo "chaincompare exit $r6 (expect 0)"; [ "$r6" = 0 ] || FL="$FL build-equal"
  rm -f -- ~/edition_upgrade_runs/sr_proof_20261210/run/built.db ~/edition_upgrade_runs/sr_proof_20261210/proof.db.new
  [ ! -e "$D/run/built.db" ] && echo "the chain's copy removed: yes" || { echo "SR PROOF RESULT: CHECK - the chain's copy could not be removed"; exit 1; }
  echo "=== 7 (12) rebuild-words step 9's builders, on the WRITTEN copy - $(date -u +%FT%TZ) ==="
  python3 -u scripts/build_abp_surface.py "$C" --bh "$BH" > "$D/s9_build.out" 2>&1; r=$?; tail -4 "$D/s9_build.out"; echo "build_abp_surface exit $r; table $(n "$C") - $(date -u +%T)"
  [ "$r" = 0 ] || { echo "SR PROOF RESULT: STOP in step 9 (copy kept)"; exit 1; }
  python3 -u scripts/backfill_abp_surface.py "$C" --bh "$BH" --apply > "$D/s9_backfill.out" 2>&1; r=$?; tail -4 "$D/s9_backfill.out"; echo "backfill_abp_surface exit $r; table $(n "$C") - $(date -u +%T)"
  [ "$r" = 0 ] || { echo "SR PROOF RESULT: STOP in step 9 (copy kept)"; exit 1; }
  python3 -u scripts/backfill_pn_surface.py "$C" --bh "$BH" --apply > "$D/s9_pn.out" 2>&1; r=$?; tail -4 "$D/s9_pn.out"; echo "backfill_pn_surface exit $r; table $(n "$C") - $(date -u +%T)"
  [ "$r" = 0 ] || { echo "SR PROOF RESULT: STOP in step 9 (copy kept)"; exit 1; }
  python3 -u scripts/build_abp_translit.py "$C" > "$D/s9_translit.out" 2>&1; r=$?; tail -3 "$D/s9_translit.out"; echo "build_abp_translit exit $r - $(date -u +%T)"
  [ "$r" = 0 ] || { echo "SR PROOF RESULT: STOP in step 9 (copy kept)"; exit 1; }
  NB=$(n "$C"); echo "NEW BUILDER BASE: $NB (the 11/29 base was 391,147)"
  gate13 "$C" "after step 9"
  python3 -u "$T" save "$C" "$D/builder.db" || { echo "SR PROOF RESULT: STOP at saving the builder table (copy kept)"; exit 1; }
  echo "=== 8 the new builder table against the 11/29 pre-fill table (read-only): outside B's verses it must be the same ==="
  python3 -u "$T" compare "$D/builder.db" "$PF" --verses "$C" --plan 20261210 --out "$D/builder_vs_prefill.tsv" | tee "$D/builder_vs_prefill.out" \
    || { echo "SR PROOF RESULT: STOP at the compare (copy kept)"; exit 1; }
  grep -qE "outside the plan's verses: same [0-9,]+ / only new 0 / only old 0 / differs 0" "$D/builder_vs_prefill.out" && echo "  outside B's verses the builders give the 11/29 table: yes" || { echo "  outside B's verses the builders give the 11/29 table: NO"; FL="$FL builder-outside"; }
  echo "=== 9 (12) 9a: restore DRY RUN of the 11/29 frozen fill on the written copy's builder table (writes only its report) - $(date -u +%FT%TZ) ==="
  python3 -u "$RS" "$C" --snapshot "$FILL" --lexicon "$LEX" --base "$NB" --report "$D/restore_dry.tsv" > "$D/restore_dry.out" 2>&1; r9=$?
  sed -n '/^SUMMARY/,$p' "$D/restore_dry.out"; echo "restore dry run exit $r9 (0 = every slot placed, 1 = slots listed as unplaced; both a measurement)"
  grep -q "RESULT: DRY RUN COMPLETE" "$D/restore_dry.out" || { echo "SR PROOF RESULT: STOP - the dry run did not complete (copy kept)"; exit 1; }
  echo "=== 10 (12) each of the 327 form lines: rebuilt by step 9 + the 9a placements? (read-only) ==="
  python3 -u "$P" forms --written "$D/written.db" --builder "$C" --report "$D/restore_dry.tsv" | tee "$D/forms.out"; r10=${PIPESTATUS[0]}
  echo "forms exit $r10 (0 = every form line rebuilt, 2 = some not, listed; 1 = stopped)"; [ "$r10" = 1 ] && { echo "SR PROOF RESULT: STOP at the forms read (copy kept)"; exit 1; }
  if [ "$r9" = 0 ]; then
    echo "=== 11 every fill slot places: RESTORE --apply of the 11/29 fill on the copy, then the restored table against the written table, every slot - $(date -u +%FT%TZ) ==="
    python3 -u "$RS" "$C" --snapshot "$FILL" --lexicon "$LEX" --base "$NB" --report "$D/restore_apply.tsv" --apply > "$D/restore_apply.out" 2>&1; r=$?
    sed -n '/^SUMMARY/,$p' "$D/restore_apply.out"; echo "restore --apply exit $r (expect 0)"
    if [ "$r" = 0 ] && python3 -u "$T" save "$C" "$D/r2.db" && python3 -u "$T" compare "$D/r2.db" "$D/written.db" --verses "$C" --plan 20261210 --out "$D/r2_vs_written.tsv" | tee "$D/r2_vs_written.out" && same "$D/r2_vs_written.out"; then
      echo "(12) step 9 + 9a on the written copy give back the written form table, every slot: yes - no re-freeze owed"
    else echo "(12) step 9 + 9a give back the written table: NO (listed)"; FL="$FL restore"; fi
  else
    echo "=== 11 not run: the dry run leaves slots unplaced (listed above) - the re-freeze is owed, its own block (the 198's path: proof -> re-freeze -> live -> pins -> 1a) ==="
  fi
  gate13 "$C" "the end"
  echo "=== 12 (6) kjv_strongs on LIVE again, and live unchanged (read-only) - $(date -u +%FT%TZ) ==="
  python3 -u "$P" kjv --db "$LIVE" | grep '^kjv_strongs' | tee "$D/kjv_live_after.txt"
  grep '^kjv_strongs' "$D/kjv_live_before.out" | cmp -s - "$D/kjv_live_after.txt" && echo "(6) kjv_strongs on live before = after: yes" || { echo "(6) kjv_strongs on live before = after: NO"; FL="$FL kjv-live"; }
  L1="$(stat -c %s "$LIVE") bytes, last write $(TZ=UTC date -r "$LIVE" +%FT%TZ)"; echo "live after: $L1 (before: $L0)"
  echo "=== 13 the copies removed (the digests, saved form tables, report, step outputs and trail are kept) ==="
  rm -f -- ~/edition_upgrade_runs/sr_proof_20261210/proof.db ~/edition_upgrade_runs/sr_proof_20261210/r2.db
  [ ! -e "$C" ] && [ ! -e "$D/run/built.db" ] && echo "the copies removed: yes" || { echo "SR PROOF RESULT: CHECK - measured, but a copy could not be removed"; exit 1; }
  ls -la "$D" | grep -v "^total"
  echo "home in use after: $(cut -f1 <<< "$(du -sk ~ 2>/dev/null)") KB (before $dk0 KB)"
  if [ -n "$FL" ]; then echo "SR PROOF RESULT: CHECK -$FL (lines above) - measured on a copy; nothing written to live; log to the ruling chat"; exit 2; fi
  echo "SR PROOF RESULT: DONE - the write, its way back and a second write on a copy; build-equal under the whole chain; step 9 + 9a measured; nothing written to live"
) 2>&1 | tee "$A"; echo "exit=${PIPESTATUS[0]}"
left=0; for x in "$D/proof.db" "$D/run/built.db" "$Z"; do [ -e "$x" ] && left=1; done
if [ -e "$D/started" ] && [ "$left" = 0 ]; then tar czf "$Z" -C ~/edition_upgrade_runs sr_proof_20261210 && echo "PACKED: $Z ($(stat -c %s "$Z") bytes)"; fi
fi
