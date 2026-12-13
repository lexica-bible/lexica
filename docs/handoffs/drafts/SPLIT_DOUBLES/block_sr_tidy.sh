set +H
D=~/edition_upgrade_runs/sr_tidy_$(date -u +%Y%m%d_%H%M%S)
mkdir -p "$D"
( set -uo pipefail
  H=scripts/pn_binding_hot.txt       # rewritten by every run of build_entity_binding.py (8b.3), dry run included
  N=scripts/pn_binding_numonly.txt   # the same
  echo "SR TIDY - put back the two tracked lists the rebuild chain rewrote; no database is opened - $(date -u +%FT%TZ)"
  cd ~/bible-db || { echo "SR TIDY RESULT: STOP - no ~/bible-db"; exit 1; }
  echo "PA HEAD $(git log -1 --format=%h); tracked files changed on PA, whole repo:"
  git status --porcelain --untracked-files=no | sed 's/^/  /'
  st() { git status --porcelain --untracked-files=no -- scripts tests abp_texts cert_manifest.json docs/handoffs/drafts/SPLIT_DOUBLES; }
  S=$(st) || { echo "SR TIDY RESULT: STOP - git status failed; nothing changed"; exit 1; }
  [ "$S" = " M $H"$'\n'" M $N" ] || { echo "SR TIDY RESULT: STOP - the changed files are not exactly the two lists; nothing changed"; exit 1; }
  nh=$(wc -l < "$H"); nn=$(wc -l < "$N"); echo "lines now: hot $nh, numonly $nn (the 12/8 chain wrote 113 and 996; the repo has 110 and 1200)"
  [ "$nh" = 113 ] && [ "$nn" = 996 ] || { echo "SR TIDY RESULT: STOP - not the 12/8 chain's counts; nothing changed"; exit 1; }
  cp "$H" "$N" "$D/" && cmp -s "$H" "$D/pn_binding_hot.txt" && cmp -s "$N" "$D/pn_binding_numonly.txt" || { echo "SR TIDY RESULT: STOP - the two files were not saved; nothing changed"; exit 1; }
  echo "saved as they were in $D"
  git checkout -- "$H" "$N" || { echo "SR TIDY RESULT: STOP - git could not put them back"; exit 1; }
  S=$(st) || { echo "SR TIDY RESULT: STOP - git status failed after the put-back"; exit 1; }
  [ -z "$S" ] && [ "$(wc -l < "$H")" = 110 ] && [ "$(wc -l < "$N")" = 1200 ] || { echo "SR TIDY RESULT: STOP - still not the repo's files: $S"; exit 1; }
  echo "SR TIDY RESULT: DONE - both lists are the repo's again (110 and 1200 lines); nothing else changed in the paths the proof checks"
) 2>&1 | tee "$D/tidy.log"; echo "exit=${PIPESTATUS[0]}"
