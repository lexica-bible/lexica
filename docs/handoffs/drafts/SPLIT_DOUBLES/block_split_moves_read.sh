set +H
D=~/edition_upgrade_runs/split_moves_20261130
Z=~/edition_upgrade_runs/split_moves_20261130.tgz
if [ -e "$Z" ]; then echo "SPLITMOVES READ: STOP - already ran and packed: $Z (kept as is)"; else
mkdir -p "$D"
A="$D/read_$(date -u +%H%M%S).log"
( set -uo pipefail
  REF=31348c35
  XP=b01a1b78e35a385409ab8755ffae18b1306a3841fc0cdb5c5a432cf3c6279f86   # read_split_moves_20261130.py
  P=scripts/read_split_moves_20261130.py
  LIVE=~/bible-db/bible.db
  export PYTHONIOENCODING=utf-8 PYTHONDONTWRITEBYTECODE=1 GIT_OPTIONAL_LOCKS=0
  h() { cut -d' ' -f1 <<< "$(sha256sum < "$1")"; }
  echo "SPLITMOVES READ - the mechanism-keyed count: every move the build's _split_compounds makes, judged and laid against live (DESIGN 9.301 (b)); read-only, nothing written to any database - REF $REF - PA HEAD $(git -C ~/bible-db log -1 --format=%h) - $(date -u +%FT%TZ)"
  cd ~/bible-db || { echo "SPLITMOVES READ: STOP - no ~/bible-db"; exit 1; }
  t=$(date -u +%H%M)
  if [ "$((10#$t))" -ge 1130 ] && [ "$((10#$t))" -lt 1430 ]; then echo "SPLITMOVES READ: STOP - too near the 13:30 UTC nightly (11:30-14:30); nothing read"; exit 1; fi
  git merge-base --is-ancestor "$REF" HEAD || { echo "SPLITMOVES READ: STOP - PA does not have $REF (run deploy.sh)"; exit 1; }
  git diff --quiet "$REF" HEAD -- scripts tests abp_texts cert_manifest.json || { echo "SPLITMOVES READ: STOP - scripts, tests, abp_texts or the feed manifest changed since $REF"; exit 1; }
  [ -z "$(git status --porcelain --untracked-files=no -- scripts tests abp_texts)" ] || { echo "SPLITMOVES READ: STOP - uncommitted changes in scripts/tests/abp_texts on PA"; exit 1; }
  [ -s "$P" ] || { echo "SPLITMOVES READ: STOP - missing or empty: $P"; exit 1; }
  k=$(h "$P"); [ "$k" = "$XP" ] || { echo "SPLITMOVES READ: STOP - $P is not the reviewed file ($k)"; exit 1; }
  echo "program as pinned; live: $(stat -c %s "$LIVE") bytes, last write $(TZ=UTC date -r "$LIVE" +%FT%TZ)"
  echo "=== the read (opens live read-only; writes only moves_bad.tsv and counts.tsv in $D/out) - $(date -u +%FT%TZ) ==="
  python3 -u "$P" --out "$D/out"; r=$?
  echo "live after: $(stat -c %s "$LIVE") bytes, last write $(TZ=UTC date -r "$LIVE" +%FT%TZ)"
  case $r in
    0) echo "SPLITMOVES READ RESULT: DONE - every control passed; nothing written to any database";;
    2) echo "SPLITMOVES READ RESULT: CHECK - a control failed; nothing written; log to the ruling chat"; exit 2;;
    *) echo "SPLITMOVES READ RESULT: STOP (exit $r) - nothing written; log to the ruling chat"; exit 1;;
  esac
) 2>&1 | tee "$A"; echo "exit=${PIPESTATUS[0]}"
if [ -s "$D/out/counts.tsv" ]; then tar czf "$Z" -C ~/edition_upgrade_runs split_moves_20261130 && echo "PACKED: $Z ($(stat -c %s "$Z") bytes)"; else echo "not packed: the read wrote no files"; fi
fi
