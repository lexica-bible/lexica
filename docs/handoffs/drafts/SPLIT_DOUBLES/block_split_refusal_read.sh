set +H
D=~/edition_upgrade_runs/split_refusal_20261201
Z=~/edition_upgrade_runs/split_refusal_20261201.tgz
if [ -e "$Z" ]; then echo "SPLITREFUSAL READ: STOP - already ran and packed: $Z (kept as is)"; else
mkdir -p "$D"
A="$D/read_$(date -u +%H%M%S).log"
( set -uo pipefail
  REF=e59da770
  XP=df51e2c11c44d7b26136a1c5f058da674f9852068a003bc25e0626c26d83b54a   # read_split_refusal_20261201.py
  XB=7ccfeb2718777976de53245e86f8dffe0fe13c95b8711d0c663af0065b83b06b   # build_words_from_abp.py with the refusal (lane A)
  B=scripts/build_words_from_abp.py
  PRIOR=~/edition_upgrade_runs/split_moves_20261130/out/moves_bad.tsv   # the 12/1 read's (sha checked by the program)
  P=scripts/read_split_refusal_20261201.py
  LIVE=~/bible-db/bible.db
  export PYTHONIOENCODING=utf-8 PYTHONDONTWRITEBYTECODE=1 GIT_OPTIONAL_LOCKS=0
  h() { cut -d' ' -f1 <<< "$(sha256sum < "$1")"; }
  echo "SPLITREFUSAL READ - lane A's proof: the build with the split helper-word refusal against the build without it, every verse, and both against live (DESIGN 9.302 (1)-(3)); read-only, nothing written to any database - REF $REF - PA HEAD $(git -C ~/bible-db log -1 --format=%h) - $(date -u +%FT%TZ)"
  cd ~/bible-db || { echo "SPLITREFUSAL READ: STOP - no ~/bible-db"; exit 1; }
  t=$(date -u +%H%M)
  if [ "$((10#$t))" -ge 1130 ] && [ "$((10#$t))" -lt 1430 ]; then echo "SPLITREFUSAL READ: STOP - too near the 13:30 UTC nightly (11:30-14:30); nothing read"; exit 1; fi
  git merge-base --is-ancestor "$REF" HEAD || { echo "SPLITREFUSAL READ: STOP - PA does not have $REF (run deploy.sh)"; exit 1; }
  git diff --quiet "$REF" HEAD -- scripts tests abp_texts cert_manifest.json || { echo "SPLITREFUSAL READ: STOP - scripts, tests, abp_texts or the feed manifest changed since $REF"; exit 1; }
  [ -z "$(git status --porcelain --untracked-files=no -- scripts tests abp_texts cert_manifest.json)" ] || { echo "SPLITREFUSAL READ: STOP - uncommitted changes in scripts/tests/abp_texts/cert_manifest.json on PA"; exit 1; }
  [ -s "$P" ] || { echo "SPLITREFUSAL READ: STOP - missing or empty: $P"; exit 1; }
  k=$(h "$P"); [ "$k" = "$XP" ] || { echo "SPLITREFUSAL READ: STOP - $P is not the reviewed file ($k)"; exit 1; }
  k=$(h "$B"); [ "$k" = "$XB" ] || { echo "SPLITREFUSAL READ: STOP - $B is not lane A's build ($k)"; exit 1; }
  [ -s "$PRIOR" ] || { echo "SPLITREFUSAL READ: STOP - the 12/1 read's moves_bad.tsv is not at $PRIOR"; exit 1; }
  echo "program and build as pinned; the 12/1 file present; live: $(stat -c %s "$LIVE") bytes, last write $(TZ=UTC date -r "$LIVE" +%FT%TZ)"
  echo "=== the read (opens live read-only; writes only refused.tsv, changed_rows.tsv and counts.tsv in $D/out) - $(date -u +%FT%TZ) ==="
  python3 -u "$P" --out "$D/out" --prior "$PRIOR"; r=$?
  echo "live after: $(stat -c %s "$LIVE") bytes, last write $(TZ=UTC date -r "$LIVE" +%FT%TZ)"
  case $r in
    0) echo "SPLITREFUSAL READ RESULT: DONE - every check passed; nothing written to any database";;
    2) echo "SPLITREFUSAL READ RESULT: CHECK - a check failed; nothing written; log to the ruling chat"; exit 2;;
    *) echo "SPLITREFUSAL READ RESULT: STOP (exit $r) - nothing written; log to the ruling chat"; exit 1;;
  esac
) 2>&1 | tee "$A"; echo "exit=${PIPESTATUS[0]}"
if [ -s "$D/out/counts.tsv" ]; then tar czf "$Z" -C ~/edition_upgrade_runs split_refusal_20261201 && echo "PACKED: $Z ($(stat -c %s "$Z") bytes)"; else echo "not packed: the read wrote no files"; fi
fi
