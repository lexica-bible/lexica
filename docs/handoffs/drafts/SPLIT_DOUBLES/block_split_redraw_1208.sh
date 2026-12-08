set +H
D=~/edition_upgrade_runs/split_redraw_20261208
Z=~/edition_upgrade_runs/split_redraw_20261208.tgz
if [ -e "$D/started" ]; then echo "REDRAW: STOP - already ran, kept in $D"; else
mkdir -p "$D"
A="$D/redraw_$(date -u +%H%M%S).log"
( set -uo pipefail
  REF=b451c933
  XC=2e8b8b93b2310c06ca2529d967f2567d02c411ecf547894ed97c706b0a585d4c   # chain_on_copy.py (the proof entry point, 9.305 (5))
  XG=5f04a55e4cec36ec438791cab32686ba9e1947f870486f6fa24374b857728284   # live_guard/sitecustomize.py (the live guard)
  XR=88307f79dbbd2482da6891730e490c04ce71d830fba528df3d498eb5cbff940c   # read_split_refusal_redraw_20261203.py (the redraw read)
  XB=03943a744bba686b81019f827c57a4c5999b4386b2ea0fc80079b47073a31aa7   # build_words_from_abp.py, lane A + the order fix (9.304 (1))
  XF=8723e78de7bb68a1a9f21d74d735e707ccc43ae75d644fca154d91d907570d58   # the 12/2 re-proof's refused.tsv (the 177 verses)
  XP=fb6836fe4c2b1e535f34776fa1628c1ddec527d5434fe7989a08a09a5b6ca359   # the 12/2 re-proof's changed_rows.tsv (the 360 rows)
  XHOME_MAX=8000000                                                     # KB: STOP before the copy above this
  CH=scripts/chain_on_copy.py
  GU=scripts/live_guard/sitecustomize.py
  RD=scripts/read_split_refusal_redraw_20261203.py
  B=scripts/build_words_from_abp.py
  REFUSED=~/edition_upgrade_runs/split_laneb_draft_20261201/proof/refused.tsv
  PROOFROWS=~/edition_upgrade_runs/split_laneb_draft_20261201/proof/changed_rows.tsv
  BH=~/bible-db/bh_scrape.db
  LIVE=~/bible-db/bible.db
  C=$D/src.db
  export PYTHONIOENCODING=utf-8 PYTHONDONTWRITEBYTECODE=1 GIT_OPTIONAL_LOCKS=0
  h() { cut -d' ' -f1 <<< "$(sha256sum < "$1")"; }
  echo "GATE REF ${REF} - REDRAW - lane B's after-state from the build + every finish step + 8b + step 11, on a whole-file copy of live; nothing written to live (DESIGN 9.305) - PA HEAD $(git -C ~/bible-db log -1 --format=%h) - $(date -u +%FT%TZ)"
  cd ~/bible-db || { echo "REDRAW: STOP - no ~/bible-db"; exit 1; }
  t=$(date -u +%H%M)
  if [ "$((10#$t))" -ge 830 ] && [ "$((10#$t))" -lt 1430 ]; then echo "REDRAW: STOP - 08:30-14:30 UTC: the run holds two copies and must be clear of the 13:30 nightly; nothing done"; exit 1; fi
  git merge-base --is-ancestor "$REF" HEAD || { echo "REDRAW: STOP - PA does not have $REF (run deploy.sh); nothing done"; exit 1; }
  git diff --quiet "$REF" HEAD -- scripts tests abp_texts cert_manifest.json || { echo "REDRAW: STOP - scripts, tests, abp_texts or the feed manifest changed since $REF; nothing done"; exit 1; }
  [ -z "$(git status --porcelain --untracked-files=no -- scripts tests abp_texts cert_manifest.json)" ] || { echo "REDRAW: STOP - uncommitted changes in scripts/tests/abp_texts/cert_manifest.json on PA; nothing done"; exit 1; }
  for x in "$CH:$XC" "$GU:$XG" "$RD:$XR" "$B:$XB" "$REFUSED:$XF" "$PROOFROWS:$XP"; do
    f=${x%%:*}; want=${x##*:}
    [ -s "$f" ] || { echo "REDRAW: STOP - missing or empty: $f; nothing done"; exit 1; }
    k=$(h "$f"); [ "$k" = "$want" ] || { echo "REDRAW: STOP - $f is not the pinned file ($k); nothing done"; exit 1; }
  done
  [ -s "$BH" ] || { echo "REDRAW: STOP - missing $BH; nothing done"; exit 1; }
  echo "pinned: the entry point, the guard, the redraw read, the build (lane A), the 177-verse file, the 360-row file - all as pinned; bh_scrape.db present"
  [ "$(basename "$C")" = src.db ] || { echo "REDRAW: STOP - the copy path is wrong; nothing done"; exit 1; }
  for x in "$C" "$C.new" "$D/run"; do [ -e "$x" ] && { echo "REDRAW: STOP - $x is already there; nothing done"; exit 1; }; done
  L0="$(stat -c %s "$LIVE") bytes, last write $(TZ=UTC date -r "$LIVE" +%FT%TZ)"; echo "live before: $L0"
  dk0=$(cut -f1 <<< "$(du -sk ~ 2>/dev/null)"); echo "home in use before: $dk0 KB (STOP above $XHOME_MAX KB; the run adds two copies, about 900,000 KB, plus its trail while it runs)"
  [ -n "$dk0" ] && [ "$dk0" -le "$XHOME_MAX" ] || { echo "REDRAW: STOP - home is above the bound (or du gave nothing); nothing done"; exit 1; }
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
print("copy words: %d" % c.execute("SELECT count(*) FROM words").fetchone()[0])
print("copy verses: %d" % c.execute("SELECT count(*) FROM verses").fetchone()[0])
c.close()
print("copy: %d bytes" % os.path.getsize(dst))
PY
  rc=$?; cat "$D/copy.out"; echo "copy exit $rc (expect 0)"
  if [ "$rc" = 0 ] && grep -qx "live journal mode (read): delete" "$D/copy.out" && grep -qx "copy quick_check: ok" "$D/copy.out" \
     && grep -qx "copy words: 626309" "$D/copy.out" && grep -qx "copy verses: 31237" "$D/copy.out"; then
    echo "=== 2 the chain on the copy (build -> 2b -> finish steps -> 8b -> 11; the guard refuses live in every step) - $(date -u +%FT%TZ) ==="
    python3 -u "$CH" --src "$C" --bh "$BH" --out "$D/run" --keep-verses "$REFUSED"; r2=$?
    NP=$(grep -ao "problems the steps reported: [0-9]*" "$A")
    echo "chain exit $r2 (expect 0) - $(date -u +%FT%TZ)"
    if [ "$r2" = 0 ]; then
      echo "=== 3 the redraw read (both copies read-only; writes only in $D/redraw) - $(date -u +%FT%TZ) ==="
      python3 -u "$RD" --src "$C" --built "$D/run/built.db" --trail "$D/run/trail.db" --out "$D/redraw" --refused "$REFUSED" --proof-rows "$PROOFROWS"; r3=$?
      echo "redraw read exit $r3 (expect 0)"
    else r3=9; fi
  else echo "the copy is not as expected (journal mode delete, quick_check ok, words 626309, verses 31237): nothing run on it"; r2=8; r3=9; fi
  echo "=== 4 the copies removed (every outcome; the trail and step logs are the record) - $(date -u +%FT%TZ) ==="
  rm -f -- ~/edition_upgrade_runs/split_redraw_20261208/src.db ~/edition_upgrade_runs/split_redraw_20261208/src.db.new ~/edition_upgrade_runs/split_redraw_20261208/run/built.db
  left=0; for x in "$C" "$C.new" "$D/run/built.db"; do [ -e "$x" ] && left=1; done
  if [ "$left" = 0 ]; then echo "the copies removed: yes"; else echo "the copies removed: NO"; r3=7; fi
  echo "live after: $(stat -c %s "$LIVE") bytes, last write $(TZ=UTC date -r "$LIVE" +%FT%TZ) (before: $L0)"
  echo "home in use after: $(cut -f1 <<< "$(du -sk ~ 2>/dev/null)") KB (before $dk0 KB)"
  ls -la "$D" "$D/run" 2>/dev/null
  if [ "$r2" = 0 ] && [ "$r3" = 0 ]; then echo "REDRAW RESULT: DONE - the chain ran on the copy (${NP:-problems the steps reported: not found}) and the redraw read passed its checks; nothing written to live; outside-177 differences (if any) are listed above as their own items"
  elif [ "$r3" = 7 ]; then echo "REDRAW RESULT: CHECK - a copy could not be removed; log to the ruling chat"; exit 2
  elif [ "$r2" = 0 ] && [ "$r3" = 2 ]; then echo "REDRAW RESULT: CHECK - a redraw-read check failed; nothing written to live; log to the ruling chat"; exit 2
  else echo "REDRAW RESULT: STOP (copy $rc, chain $r2, read $r3) - nothing written to live; log to the ruling chat"; exit 1; fi
) 2>&1 | tee "$A"; echo "exit=${PIPESTATUS[0]}"
left=0; for x in "$D/src.db" "$D/src.db.new" "$D/run/built.db" "$Z"; do [ -e "$x" ] && left=1; done
if [ -e "$D/started" ] && [ "$left" = 0 ]; then tar czf "$Z" -C ~/edition_upgrade_runs split_redraw_20261208 && echo "PACKED: $Z ($(stat -c %s "$Z") bytes)"; fi
fi
