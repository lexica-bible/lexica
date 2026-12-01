set +H
D=~/edition_upgrade_runs/split_laneb_draft_20261201
Z=~/edition_upgrade_runs/split_laneb_draft_20261201.tgz
if [ -e "$Z" ]; then echo "LANEB DRAFT: STOP - already ran and packed: $Z (kept as is)"; else
mkdir -p "$D"
A="$D/read_$(date -u +%H%M%S).log"
( set -uo pipefail
  REF=4dd2ca89
  XB=03943a744bba686b81019f827c57a4c5999b4386b2ea0fc80079b47073a31aa7   # build_words_from_abp.py, lane A + the in-order fix
  XP1=aba1e2f71c9e7327cb2b0a3b097850f423b4cc24b8c5fc45431038ba4c0a2583  # read_split_refusal_20261201.py (lane-A proof)
  XP2=895f052747be9a017549f6f8b3f5e100f3f202df4facf7eb683994dc190e0c13  # read_split_refusal_draft_20261201.py (B's rows file)
  B=scripts/build_words_from_abp.py
  P1=scripts/read_split_refusal_20261201.py
  P2=scripts/read_split_refusal_draft_20261201.py
  PRIOR=~/edition_upgrade_runs/split_moves_20261130/out/moves_bad.tsv     # the 12/1 read's (sha checked by P1)
  REFUSED=~/edition_upgrade_runs/split_refusal_20261201/out/refused.tsv   # the first lane-A proof's (sha checked by P2)
  BH=~/bible-db/bh_scrape.db
  LIVE=~/bible-db/bible.db
  export PYTHONIOENCODING=utf-8 PYTHONDONTWRITEBYTECODE=1 GIT_OPTIONAL_LOCKS=0
  h() { cut -d' ' -f1 <<< "$(sha256sum < "$1")"; }
  echo "LANEB DRAFT - (1) the lane-A proof re-run on the fixed build (a partial refusal keeps the phrase in order); (2) only if it passes, lane B's rows file from live + the build with BibleHub on (DESIGN 9.302-9.303); read-only, nothing written to any database - REF $REF - PA HEAD $(git -C ~/bible-db log -1 --format=%h) - $(date -u +%FT%TZ)"
  cd ~/bible-db || { echo "LANEB DRAFT: STOP - no ~/bible-db"; exit 1; }
  t=$(date -u +%H%M)
  if [ "$((10#$t))" -ge 1130 ] && [ "$((10#$t))" -lt 1430 ]; then echo "LANEB DRAFT: STOP - too near the 13:30 UTC nightly (11:30-14:30); nothing read"; exit 1; fi
  git merge-base --is-ancestor "$REF" HEAD || { echo "LANEB DRAFT: STOP - PA does not have $REF (run deploy.sh)"; exit 1; }
  git diff --quiet "$REF" HEAD -- scripts tests abp_texts cert_manifest.json || { echo "LANEB DRAFT: STOP - scripts, tests, abp_texts or the feed manifest changed since $REF"; exit 1; }
  [ -z "$(git status --porcelain --untracked-files=no -- scripts tests abp_texts cert_manifest.json)" ] || { echo "LANEB DRAFT: STOP - uncommitted changes in scripts/tests/abp_texts/cert_manifest.json on PA"; exit 1; }
  for x in "$B:$XB" "$P1:$XP1" "$P2:$XP2"; do
    f=${x%%:*}; want=${x##*:}
    [ -s "$f" ] || { echo "LANEB DRAFT: STOP - missing or empty: $f"; exit 1; }
    k=$(h "$f"); [ "$k" = "$want" ] || { echo "LANEB DRAFT: STOP - $f is not the reviewed file ($k)"; exit 1; }
  done
  for f in "$PRIOR" "$REFUSED" "$BH"; do [ -s "$f" ] || { echo "LANEB DRAFT: STOP - missing or empty: $f"; exit 1; }; done
  echo "build and both programs as pinned; the 12/1 file, the first proof's refused.tsv and bh_scrape.db present; live: $(stat -c %s "$LIVE") bytes, last write $(TZ=UTC date -r "$LIVE" +%FT%TZ)"
  echo "=== (1) the lane-A proof re-run (opens live read-only; writes only in $D/proof) - $(date -u +%FT%TZ) ==="
  python3 -u "$P1" --out "$D/proof" --prior "$PRIOR"; r1=$?
  echo "proof exit $r1 (expect 0)"
  [ "$r1" = 0 ] || { echo "LANEB DRAFT RESULT: CHECK - the proof did not pass (exit $r1); the draft not run; nothing written; log to the ruling chat"; exit 2; }
  echo "=== (2) lane B's draft (opens live and bh_scrape.db read-only; writes only in $D/draft) - $(date -u +%FT%TZ) ==="
  python3 -u "$P2" --out "$D/draft" --refused "$REFUSED" --bh "$BH"; r2=$?
  echo "draft exit $r2 (expect 0)"
  echo "live after: $(stat -c %s "$LIVE") bytes, last write $(TZ=UTC date -r "$LIVE" +%FT%TZ)"
  case $r2 in
    0) echo "LANEB DRAFT RESULT: DONE - the proof and the draft passed every check; nothing written to any database";;
    2) echo "LANEB DRAFT RESULT: CHECK - a draft check failed; nothing written; log to the ruling chat"; exit 2;;
    *) echo "LANEB DRAFT RESULT: STOP (exit $r2) - nothing written; log to the ruling chat"; exit 1;;
  esac
) 2>&1 | tee "$A"; echo "exit=${PIPESTATUS[0]}"
if [ -s "$D/proof/counts.tsv" ]; then tar czf "$Z" -C ~/edition_upgrade_runs split_laneb_draft_20261201 && echo "PACKED: $Z ($(stat -c %s "$Z") bytes)"; else echo "not packed: the reads wrote no files"; fi
fi
