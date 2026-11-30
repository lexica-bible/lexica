set +H
L=~/edition_upgrade_runs/nd_removal_$(date -u +%Y%m%d).log
if [ -e "$L" ]; then echo "NDREMOVE RESULT: STOP - log already exists (already ran? kept as is): $L"; else
( set -uo pipefail
export TZ=UTC LC_ALL=C GIT_OPTIONAL_LOCKS=0
echo "NDREMOVE - removes the three superseded 11/27 fill files (DESIGN 9.299): each sha checked first; fixed paths, no wildcard - PA HEAD $(git -C ~/bible-db log -1 --format=%h) - $(date -u +%FT%TZ)"
F1=~/bible-db/tests/fixtures/rebuild_trap/abp_surface_fill_20261127.tsv
R1=~/bible-db/tests/fixtures/rebuild_trap/restore_report_20261127.tsv
P1=~/abp_surface_prefill_20261127.db
X1=a0777ea9a85fe0b6b5b28a40edd012af1cbe753d650c869899cb9283baf142f0   # the 11/27 frozen fill (DESIGN 9.286)
XR=a15bd77e3d1481fb40cc68a2fb4cc9e1ae6ee67511b21ed533f14d5148e12d2f   # the 11/27 report (DESIGN 9.284)
XP=c739a168a067e290f341ea84c58cf606b1f2393d0e4ed245cdebb2560b7b2ec7   # the 11/27 pre-fill table (DESIGN 9.284-9.290)
h() { cut -d' ' -f1 <<< "$(sha256sum < "$1")"; }
t=$(date -u +%H%M); if [ "$((10#$t))" -ge 1130 ] && [ "$((10#$t))" -lt 1430 ]; then echo "NDREMOVE RESULT: STOP - too near the 13:30 UTC nightly (11:30-14:30); nothing removed"; exit 1; fi
# --- the new pinned set must be in place before anything old goes ---
for f in ~/bible-db/tests/fixtures/rebuild_trap/abp_surface_fill_20261129.tsv ~/bible-db/tests/fixtures/rebuild_trap/restore_report_20261129.tsv ~/abp_surface_prefill_20261129.db; do
  [ -s "$f" ] || { echo "NDREMOVE RESULT: STOP - the new pinned file is missing: $f; nothing removed"; exit 1; }
done
echo "the 11/29 frozen file, report and pre-fill table: present"
# --- every sha first; any miss is STOP and nothing is removed ---
for x in "$F1:$X1" "$R1:$XR" "$P1:$XP"; do
  f=${x%%:*}; want=${x##*:}
  [ -s "$f" ] || { echo "NDREMOVE RESULT: STOP - missing or empty: $f; nothing removed"; exit 1; }
  k=$(h "$f"); [ "$k" = "$want" ] || { echo "NDREMOVE RESULT: STOP - $f is not the pinned file ($k); nothing removed"; exit 1; }
  echo "  $f: $(stat -c %s "$f") bytes, sha256 = $want"
done
for x in "$F1.sha256:$X1" "$R1.sha256:$XR"; do
  f=${x%%:*}; want=${x##*:}
  [ -s "$f" ] && [ "$(cut -d' ' -f1 "$f")" = "$want" ] || { echo "NDREMOVE RESULT: STOP - $f is missing or does not name $want; nothing removed"; exit 1; }
  echo "  $f: names $want"
done
for x in -journal -wal -shm; do [ -e "$P1$x" ] && echo "  side file beside the pre-fill table (printed, not removed): $P1$x"; done
dk0=$(cut -f1 <<< "$(du -sk ~ 2>/dev/null)"); echo "home in use before: $dk0 KB"
# --- the removal: five fixed paths ---
rm -- ~/bible-db/tests/fixtures/rebuild_trap/abp_surface_fill_20261127.tsv ~/bible-db/tests/fixtures/rebuild_trap/abp_surface_fill_20261127.tsv.sha256 \
      ~/bible-db/tests/fixtures/rebuild_trap/restore_report_20261127.tsv ~/bible-db/tests/fixtures/rebuild_trap/restore_report_20261127.tsv.sha256 \
      ~/abp_surface_prefill_20261127.db; rr=$?
echo "rm exit $rr (expect 0)"
left=""; for f in "$F1" "$F1.sha256" "$R1" "$R1.sha256" "$P1"; do [ -e "$f" ] && left="$left $f"; done
echo "still there: ${left:- none}"
echo "fixture folder now:"; ls -la ~/bible-db/tests/fixtures/rebuild_trap | grep -v "^total"
echo "home in use after: $(cut -f1 <<< "$(du -sk ~ 2>/dev/null)") KB (before $dk0 KB)"
[ "$rr" = 0 ] && [ -z "$left" ] || { echo "NDREMOVE RESULT: STOP - not every file was removed (lines above)"; exit 1; }
echo "NDREMOVE RESULT: DONE - the 11/27 fill, the 11/27 report (each + .sha256) and the 11/27 pre-fill table removed"
) 2>&1 | tee "$L"; echo "exit=${PIPESTATUS[0]}"; fi
