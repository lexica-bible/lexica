set +H
D=~/edition_upgrade_runs/nd_apply_20261129
Z=~/edition_upgrade_runs/nd_apply_20261129.tgz
if [ -e "$D/started" ]; then echo "ND APPLY: STOP - already ran, kept in $D"; else
mkdir -p "$D"
A="$D/apply_$(date -u +%H%M%S).log"
( set -uo pipefail
  REF=e00a2e0f
  XP=1ce46b4c50014c4c5da54fb94402147d500eb86954b8c125a99a4f27a5049c6d   # apply_split_doubles_20261128.py (9.293; run on two copies, 9.295 / the re-freeze)
  XH=e4d066e3436ee0a722a0915a62a180a1a085d65c24af9f02c6a71e5cea0d7c3c   # health_check.py with the floor at 394382 (as 9.281 (b))
  P=scripts/apply_split_doubles_20261128.py
  H=scripts/health_check.py
  LIVE=~/bible-db/bible.db
  export PYTHONIOENCODING=utf-8 PYTHONDONTWRITEBYTECODE=1 GIT_OPTIONAL_LOCKS=0
  h() { cut -d' ' -f1 <<< "$(sha256sum < "$1")"; }
  echo "ND APPLY - the not-detected split words write on LIVE (DESIGN 9.292-9.295; the visible change as 9.287) - REF $REF - PA HEAD $(git -C ~/bible-db log -1 --format=%h) - $(date -u +%FT%TZ)"
  cd ~/bible-db || { echo "ND APPLY: STOP - no ~/bible-db"; exit 1; }
  t=$(date -u +%H%M)
  if [ "$((10#$t))" -ge 1130 ] && [ "$((10#$t))" -lt 1430 ]; then echo "ND APPLY: STOP - too near the 13:30 UTC nightly (11:30-14:30); nothing written"; exit 1; fi
  git merge-base --is-ancestor "$REF" HEAD || { echo "ND APPLY: STOP - PA does not have $REF (run deploy.sh); nothing written"; exit 1; }
  git diff --quiet "$REF" HEAD -- scripts tests docs/handoffs/drafts/SPLIT_DOUBLES/rows_split_not_detected_20261128.tsv || { echo "ND APPLY: STOP - scripts, tests or the rows file changed since $REF; nothing written"; exit 1; }
  [ -z "$(git status --porcelain --untracked-files=no -- scripts tests)" ] || { echo "ND APPLY: STOP - uncommitted changes in scripts/tests on PA; nothing written"; exit 1; }
  for x in "$P:$XP" "$H:$XH"; do
    f=${x%%:*}; want=${x##*:}
    [ -s "$f" ] || { echo "ND APPLY: STOP - missing or empty: $f; nothing written"; exit 1; }
    k=$(h "$f"); [ "$k" = "$want" ] || { echo "ND APPLY: STOP - $f is not the pinned file ($k); nothing written"; exit 1; }
  done
  grep -qx "SURFACE_FLOOR = 394382" "$H" || { echo "ND APPLY: STOP - the health floor on PA is not 394382; nothing written"; exit 1; }
  echo "pinned files: program and health check as pinned; health floor 394382"
  echo "live: $(stat -c %s "$LIVE") bytes, last write $(TZ=UTC date -r "$LIVE" +%FT%TZ); home in use: $(cut -f1 <<< "$(du -sk ~ 2>/dev/null)") KB"
  echo "=== 1 CHECK on live (read-only) - $(date -u +%FT%TZ) ==="
  python3 -u "$P" check || { echo "ND APPLY RESULT: STOP at check - nothing written"; exit 1; }
  : > "$D/started"
  echo "=== 2 APPLY on live (one all-or-nothing step: 198 rows' number cells, 396 correction rows, 176 forms off, 5 on) - $(date -u +%FT%TZ) ==="
  python3 -u "$P" apply || { echo "ND APPLY RESULT: STOP at apply - nothing saved; log to the ruling chat"; exit 1; }
  echo "=== 3 AFTER on live (read-only) - $(date -u +%FT%TZ) ==="
  python3 -u "$P" after || { echo "ND APPLY RESULT: CHECK - written, the after-read is not clean; run nothing else, log to the ruling chat. Way back: cd ~/bible-db && python3 $P undo"; exit 1; }
  echo "way back, if ruled: cd ~/bible-db && python3 $P undo"
  echo "=== 4 the health floor on live (read-only scan; backup and disk checks skipped) - $(date -u +%FT%TZ) ==="
  python3 -u "$H" "$LIVE" --no-backup-check --no-disk-check > "$D/health.out" 2>&1; r=$?
  grep "abp_surface rows BELOW floor" "$D/health.out"; tail -n 2 "$D/health.out"; echo "health_check exit $r"
  grep -qE "\[OK  \] abp_surface rows BELOW floor 394382.*: 0" "$D/health.out" || { echo "ND APPLY RESULT: CHECK - written and read back clean, but the floor line is not OK at 0 (health.out kept); log to the ruling chat"; exit 1; }
  echo "live after: $(stat -c %s "$LIVE") bytes, last write $(TZ=UTC date -r "$LIVE" +%FT%TZ)"
  echo "ND APPLY RESULT: DONE - written on live and read back; abp_surface 394,382; floor OK; the pins move in the next commit"
) 2>&1 | tee "$A"; echo "exit=${PIPESTATUS[0]}"
if [ -e "$D/started" ] && [ -z "$(ls "$Z" 2>/dev/null)" ]; then tar czf "$Z" -C ~/edition_upgrade_runs nd_apply_20261129 && echo "PACKED: $Z ($(stat -c %s "$Z") bytes)"; fi
fi
