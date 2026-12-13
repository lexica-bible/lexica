set +H
( set -uo pipefail
  D=~/edition_upgrade_runs/sr_proof_20261210
  K=~/edition_upgrade_runs/sr_proof_20261210_cut1
  O=~/edition_upgrade_runs/sr_proof_run2.out
  F=~/bible-db/docs/handoffs/drafts/SPLIT_DOUBLES/block_sr_proof.sh
  no() { echo "SR RESTART RESULT: STOP - $1; nothing removed, nothing started"; exit 1; }
  echo "SR RESTART - remove the cut-off proof's copy, keep its logs, start the cleared proof block from its file - $(date -u +%FT%TZ)"
  t=$(date -u +%H%M); if [ "$((10#$t))" -ge 730 ] && [ "$((10#$t))" -lt 1430 ]; then no "07:30-14:30 UTC, too near the nightly"; fi
  [ "$(sha256sum < "$F" | cut -d' ' -f1)" = 8a490a8a2b7c0ce1faac4d45d6abee1be9952b96ff3c7c6ec6147f9b10fed970 ] || no "the proof file is not the cleared block"
  [ ! -e "$K" ] && [ ! -e "$O" ] || no "already restarted once ($K or $O is there)"
  ls -la "$D"
  [ "$(LC_ALL=C ls -A "$D" | tr '\n' ' ')" = "before.dig copy.out kjv_live_before.out proof.db proof_025745.log proof_165659.log started " ] || no "the folder is not as the 16:56 run left it"
  [ "$(tail -n 1 "$D/proof_165659.log")" = "the copy before the write:" ] && [ ! -s "$D/before.dig" ] || no "the run got further than the first digest"
  [ -z "$(find "$D" -mmin -15)" ] || no "something in the folder changed in the last 15 minutes"
  [ -f "$D/proof.db" ] && [ ! -L "$D/proof.db" ] && [ ! "$D/proof.db" -ef ~/bible-db/bible.db ] || no "proof.db is not a plain copy of its own"
  rm -- ~/edition_upgrade_runs/sr_proof_20261210/proof.db && mv "$D" "$K" && [ ! -e "$D" ] && [ ! -e "$K/proof.db" ] || { echo "SR RESTART RESULT: STOP - the copy or the folder could not be moved out of the way; nothing started"; exit 1; }
  echo "the copy removed, the logs kept in $K:"; ls -A "$K"
  nohup bash "$F" > "$O" 2>&1 < /dev/null &
  echo "SR RESTART RESULT: STARTED - the proof runs in the background of this console; its output goes to $O"
)
