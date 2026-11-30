set +H
D=~/edition_upgrade_runs/pool_cuts_20261130
Z=~/edition_upgrade_runs/pool_cuts_20261130.tgz
if [ -e "$Z" ]; then echo "POOLCUTS READ: STOP - already ran and packed: $Z (kept as is)"; else
mkdir -p "$D"
A="$D/read_$(date -u +%H%M%S).log"
( set -uo pipefail
  REF=19c23d0d
  XP=cd7fcaec5bf14d95aac29001b4ecddf37d96c9e9cb7bcb915cbd75731d8fd9ca   # read_pool_cuts_20261130.py
  P=scripts/read_pool_cuts_20261130.py
  LIVE=~/bible-db/bible.db
  export PYTHONIOENCODING=utf-8 PYTHONDONTWRITEBYTECODE=1 GIT_OPTIONAL_LOCKS=0
  h() { cut -d' ' -f1 <<< "$(sha256sum < "$1")"; }
  echo "POOLCUTS READ - the full count: how live cut every source pool (DESIGN 9.300 (b)); read-only, nothing written to any database - REF $REF - PA HEAD $(git -C ~/bible-db log -1 --format=%h) - $(date -u +%FT%TZ)"
  cd ~/bible-db || { echo "POOLCUTS READ: STOP - no ~/bible-db"; exit 1; }
  t=$(date -u +%H%M)
  if [ "$((10#$t))" -ge 1130 ] && [ "$((10#$t))" -lt 1430 ]; then echo "POOLCUTS READ: STOP - too near the 13:30 UTC nightly (11:30-14:30); nothing read"; exit 1; fi
  git merge-base --is-ancestor "$REF" HEAD || { echo "POOLCUTS READ: STOP - PA does not have $REF (run deploy.sh)"; exit 1; }
  git diff --quiet "$REF" HEAD -- scripts tests abp_texts cert_manifest.json docs/handoffs/drafts/SPLIT_DOUBLES/not_detected_20261125.tsv || { echo "POOLCUTS READ: STOP - scripts, tests, abp_texts, the feed manifest or the input file changed since $REF"; exit 1; }
  [ -z "$(git status --porcelain --untracked-files=no -- scripts tests abp_texts)" ] || { echo "POOLCUTS READ: STOP - uncommitted changes in scripts/tests/abp_texts on PA"; exit 1; }
  [ -s "$P" ] || { echo "POOLCUTS READ: STOP - missing or empty: $P"; exit 1; }
  k=$(h "$P"); [ "$k" = "$XP" ] || { echo "POOLCUTS READ: STOP - $P is not the reviewed file ($k)"; exit 1; }
  echo "program as pinned; live: $(stat -c %s "$LIVE") bytes, last write $(TZ=UTC date -r "$LIVE" +%FT%TZ)"
  echo "=== the read (opens live read-only; writes only counts.tsv, bad.tsv, other.tsv and held9.tsv in $D/out) - $(date -u +%FT%TZ) ==="
  python3 -u "$P" --out "$D/out"; r=$?
  echo "live after: $(stat -c %s "$LIVE") bytes, last write $(TZ=UTC date -r "$LIVE" +%FT%TZ)"
  case $r in
    0) echo "POOLCUTS READ RESULT: DONE - every control passed; nothing written to any database";;
    2) echo "POOLCUTS READ RESULT: CHECK - a control failed; nothing written; log to the ruling chat"; exit 2;;
    *) echo "POOLCUTS READ RESULT: STOP (exit $r) - nothing written; log to the ruling chat"; exit 1;;
  esac
) 2>&1 | tee "$A"; echo "exit=${PIPESTATUS[0]}"
if [ -s "$D/out/counts.tsv" ]; then tar czf "$Z" -C ~/edition_upgrade_runs pool_cuts_20261130 && echo "PACKED: $Z ($(stat -c %s "$Z") bytes)"; else echo "not packed: the read wrote no files"; fi
fi
