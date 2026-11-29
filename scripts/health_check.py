#!/usr/bin/env python3
"""
health_check.py — READ-ONLY data-quality scan for bible.db.

Runs a battery of sanity checks over words / lexicon / bdb / metaV and prints a
report. Never writes. Run it anytime, especially after a words rebuild or import.
Each check is OK (0 / informational) or WARN (non-zero where zero is expected).

Usage:
  python3 scripts/health_check.py bible.db
  python3 scripts/health_check.py bible.db --email                 # mail the report
  python3 scripts/health_check.py bible.db --email --only-warn     # mail only if not clean
  python3 scripts/health_check.py bible.db --email --email-to=you@example.com

The email path is for a nightly PythonAnywhere scheduled task. SMTP creds + the
recipient (OWNER_EMAIL) come from a repo-root .env (a cron run has no WSGI env), or
pass --email-to=. See mailer.py.
"""
import os
import sqlite3
import sys

DB = next((a for a in sys.argv[1:] if not a.startswith("--")), "bible.db")
EMAIL = "--email" in sys.argv
ONLY_WARN = "--only-warn" in sys.argv
EMAIL_TO = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--email-to=")), None)
# --backup-controls: prove the backup damage detections fire, then exit — never
# opens the real db (":memory:" placeholder so no stray bible.db gets created).
CONTROLS = "--backup-controls" in sys.argv
# timeout=60: right after a deploy each site worker's warm-up writes the AI cache, which held
# the 5 s default wait past its limit and read as false "database is locked" (ops.md).
conn = sqlite3.connect(":memory:" if CONTROLS else DB, timeout=60)
conn.row_factory = sqlite3.Row

results = []


def check(label, sql, args=(), expect_zero=True, note=""):
    try:
        n = conn.execute(sql, args).fetchone()[0]
    except Exception as e:
        results.append(("ERR ", label, "-", str(e)[:60]))
        return
    status = "OK  " if (n == 0 or not expect_zero) else "WARN"
    results.append((status, label, n, note))


# ── words integrity ──────────────────────────────────────────────────────────
check("bare (unprefixed) strongs_base  [INVARIANT]",
      "SELECT count(*) FROM words WHERE strongs_base GLOB '[0-9]*'")

check("exact-duplicate word rows",
      """SELECT COALESCE(sum(c-1),0) FROM (
           SELECT count(*) c FROM words GROUP BY verse_id, position,
             COALESCE(strongs_base,''), COALESCE(english,''),
             COALESCE(greek_pos,-1), COALESCE(bracket_id,-1) HAVING c>1)""")

check("same (verse,position) with DIFFERENT data  [misalignment]",
      """SELECT count(*) FROM (
           SELECT verse_id, position FROM words
           GROUP BY verse_id, position
           HAVING count(DISTINCT COALESCE(strongs_base,'')||'|'||COALESCE(english,'')) > 1)""")

# RE-DECLARED 2026-08-05 (lane-② ride): 190 non-contiguous brackets are the
# EXPECTED class-B PN-star pairs bridging blank slots (carrier + star with a
# bare G3588-class slot between — TICKET_pn_star_fix.md; structurally proven:
# every bridged cell blank, live-pre-ride count 0, members in the write set;
# the reader groups bracket chips by id regardless of gaps). The check now
# reports the EXCESS over that declared population.
check("fragmented (non-contiguous) brackets beyond the declared 190 (lane-② B-gap class)",
      """SELECT CASE WHEN n > 190 THEN n - 190 ELSE 0 END FROM (
           SELECT count(*) AS n FROM (
             SELECT verse_id,bracket_id FROM words WHERE bracket_id IS NOT NULL
             GROUP BY verse_id,bracket_id
             HAVING (max(position)-min(position)+1)!=count(*)))""")

check("bracketed words missing greek_pos (+gloss)",
      """SELECT count(*) FROM words WHERE bracket_id IS NOT NULL
         AND greek_pos IS NULL AND english IS NOT NULL AND english!=''""")

check("non-bracket words carrying greek_pos  [cosmetic]",
      """SELECT count(*) FROM words WHERE bracket_id IS NULL
         AND greek_pos IS NOT NULL AND english IS NOT NULL AND english!=''""",
      expect_zero=False, note="harmless; prose ignores greek_pos for these")

check("PN placeholder ('*') missing is_pn flag",
      "SELECT count(*) FROM words WHERE strongs_base='*' AND COALESCE(is_pn,0)=0")

check("english with leftover bracket chars [ or ]",
      "SELECT count(*) FROM words WHERE english LIKE '%[%' OR english LIKE '%]%'")

check("english starting with a stray digit  [parse leak]",
      # Rev 13:18 is exempt: ABP renders the number of the beast (666) as the Greek
      # numeral split into the words "600", "60", "6" — legit content, not a parse leak.
      """SELECT count(*) FROM words WHERE english GLOB '[0-9]*'
           AND verse_id NOT IN (
             SELECT id FROM verses WHERE book='Rev' AND chapter=13 AND verse=18)""")

# ── strongs range / lexicon coverage ─────────────────────────────────────────
# NOTE: proper nouns excluded — TIPNR assigns valid EXTENDED numbers (G9xxx/H9xxx)
# to names not in classic Strong's. Only non-PN out-of-range numbers are bad.
check("G-number out of range (>5624), non-PN  [bad Greek strongs]",
      """SELECT count(*) FROM words WHERE strongs_base LIKE 'G%'
         AND CAST(substr(strongs_base,2) AS INT) > 5624
         AND COALESCE(is_pn,0)=0 AND COALESCE(strongs,'')!='*'""")

check("H-number out of range (>8674), non-PN  [bad Hebrew strongs]",
      """SELECT count(*) FROM words WHERE strongs_base LIKE 'H%'
         AND CAST(substr(strongs_base,2) AS INT) > 8674
         AND COALESCE(is_pn,0)=0 AND COALESCE(strongs,'')!='*'""")

check("proper-noun EXTENDED strongs (TIPNR G9xxx/H9xxx)  [expected]",
      """SELECT count(*) FROM words
         WHERE (COALESCE(is_pn,0)=1 OR strongs='*')
         AND ((strongs_base LIKE 'G%' AND CAST(substr(strongs_base,2) AS INT) > 5624)
           OR (strongs_base LIKE 'H%' AND CAST(substr(strongs_base,2) AS INT) > 8674))""",
      expect_zero=False, note="legit STEPBible extended numbers for names")

check("distinct G-bases with NO lexicon gloss",
      """SELECT count(*) FROM (SELECT DISTINCT strongs_base FROM words
           WHERE strongs_base LIKE 'G%')
         WHERE substr(strongs_base,2) NOT IN (SELECT strongs FROM lexicon)""",
      expect_zero=False, note="some legit: LXX-only / dotted-variant bases")

check("distinct H-bases with NO bdb entry",
      """SELECT count(*) FROM (SELECT DISTINCT strongs_base FROM words
           WHERE strongs_base LIKE 'H%')
         WHERE strongs_base NOT IN (SELECT strongs_id FROM bdb)""",
      expect_zero=False)

# ── abp_surface floor (2026-07-11 backfill + 2026-07-27/28 PN passes) ────────
# FLOOR RE-DECLARED 2026-08-05 (lane-② ride): 389,244 = builder rows (346,111 —
# +674 vs the old 345,437: names moved onto their own slots now match printed
# forms) + the pairing-rule backfill (13,183) + the PN printed-Greek passes
# (29,950). Net −165 vs the old 389,409 floor, fully attributed to the moved
# name slots (TICKET_pn_star_fix.md). The guard's purpose is unchanged: a
# build_abp_surface.py re-run WITHOUT both backfills drops the table to ~346k
# and silently reverts the recovered forms — this makes that loud. Raise the
# floor if the count grows.
# FLOOR RAISED 2026-10-25 to 395,003 (rebuild-trap fix, CHARTER_rebuild_trap_fix.md G3, JP ruling
# "Floor = 395,003 exactly"): the builder chain's 391,130 + the 2026-10-25 fill's 3,873 inserts.
# The old 389,244 sat below even the pre-fill table, so a rebuild that dropped the fill passed.
# Control (red first): the pre-fill copy and a rebuilt table without the fill both read shortfall
# 3,873; the table with the fill restored reads 0. Shortfall 3,873 exactly = the fill is missing
# (fix = scripts/restore_surface_fill.py); any other shortfall = a backfill reverted.
# FLOOR RAISED at the edition-upgrade swap (2026-11) to 395,014 (DESIGN 9.120, 9.130 "step 9b CLOSED -
# built's abp_surface holds the floor at 395,014"): the builder chain's 391,141 on the app-edition
# English + the same 3,873 fill inserts. Shortfall 3,873 exactly still = the fill is missing.
# FLOOR RAISED 2026-11-26 to 395,018 (the form-cell lane, DESIGN 9.269-9.272): live went 395,014 -> 395,018
# (6 forms added, 2 removed) and the fill was re-frozen at 4,418 rows = 3,878 inserts + 539 updates + 1
# remove, so a rebuild's 9a gives 391,141 + 3,878 - 1 = 395,018. Raised AFTER the write (live only went up,
# the old floor was never crossed). Shortfall 3,877 exactly (= 3,878 - 1) = the fill is missing.
# FLOOR LOWERED 2026-11-27 to 394,553 (the split double rows lane, DESIGN 9.280-9.286): the write takes live
# 395,018 -> 394,553 (512 rows lose the number; 482 printed forms go with it, 17 move to the kept row). Lowered
# BEFORE the write (DESIGN 9.281 (b)): the check fails only below the floor, so 394,553 holds live before and
# after. The re-frozen fill (abp_surface_fill_20261127.tsv, 3,952 = 3,412 insert + 539 update + 1 remove) on the
# new builder base 391,142 gives 391,142 + 3,412 - 1 = 394,553. Shortfall 3,411 exactly = the fill is missing.
# FLOOR LOWERED 2026-11-29 to 394,382 (the not-detected split words, DESIGN 9.292-9.295): the write takes live
# 394,553 -> 394,382 (198 rows lose the number; 176 printed forms go with it, 5 move to the kept row). Lowered
# BEFORE the write (as DESIGN 9.281 (b)): the check fails only below the floor, so 394,382 holds live before and
# after. The re-frozen fill (abp_surface_fill_20261129.tsv, 3,778 = 3,236 insert + 541 update + 1 remove) on the
# new builder base 391,147 gives 391,147 + 3,236 - 1 = 394,382. Shortfall 3,235 exactly = the fill is missing.
SURFACE_FLOOR = 394382
# --surface-floor=N (DESIGN 9.120, rebuild-words 9b on the edition upgrade's copy): check THIS run
# against a declared floor; the constant itself is re-pinned only in the swap commit.
if "--surface-floor" in sys.argv:                  # the '--surface-floor N' form would be ignored
    sys.exit("health_check: give the floor as --surface-floor=N (one word)")
SURFACE_FLOOR = int(next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--surface-floor=")),
                         SURFACE_FLOOR))
check(f"abp_surface rows BELOW floor {SURFACE_FLOOR}  [fill or a backfill missing?]",
      f"SELECT CASE WHEN count(*) < {SURFACE_FLOOR} THEN {SURFACE_FLOOR} - count(*) ELSE 0 END "
      "FROM abp_surface",
      note="shortfall vs floor; 3235 = the fill is missing (restore_surface_fill.py); "
           "other = backfill_abp_surface.py + backfill_pn_surface.py + build_abp_translit.py")

# ── verses ───────────────────────────────────────────────────────────────────
check("verses with zero words  [parse failure]",
      """SELECT count(*) FROM verses v
         WHERE NOT EXISTS (SELECT 1 FROM words w WHERE w.verse_id=v.id)""",
      expect_zero=False)


# ── backup integrity + freshness (Session 5) ─────────────────────────────────
# The 2026-07-02 corrupt backup proved a freshness-only guard is blind: a copy
# can exist, be recent, and still be damaged. Nightly sweep of EVERY kept backup:
# raw .db copies get PRAGMA quick_check; gzipped ones get a full stream-read
# (gzip's built-in end-to-end checksum fires on any truncation/rot — no temp
# file, no unpack to disk). Freshness reuses the ONE guard in cert_manifest.py.
# Skipped silently when the backup dir doesn't exist (local dev box).
def backup_checks(bdir):
    import gzip
    from pathlib import Path
    bdir = Path(bdir).expanduser()
    if not bdir.is_dir():
        return
    try:
        from cert_manifest import backup_guard_message   # the ONE freshness guard
        msg = backup_guard_message()
        results.append(("WARN" if msg else "OK  ", "backup freshness",
                        1 if msg else 0, msg or "success stamp fresh"))
    except Exception as e:
        results.append(("ERR ", "backup freshness", "-", str(e)[:60]))
    swept = damaged = 0
    for p in sorted(bdir.glob("*.db")):
        try:
            bc = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)
            qc = bc.execute("PRAGMA quick_check").fetchone()[0]
            bc.close()
        except Exception as e:
            qc = f"unreadable: {e}"
        if qc != "ok" and not p.exists():
            continue        # rotation race: the copy was deleted mid-sweep, not damaged
        swept += 1
        if qc != "ok":
            damaged += 1
            results.append(("WARN", f"backup DAMAGED: {p.name}", 1, str(qc)[:60]))
    for p in sorted(bdir.glob("*.db.gz")):
        swept += 1
        try:
            with gzip.open(p, "rb") as f:
                while f.read(1 << 20):
                    pass
        except FileNotFoundError:
            # Rotation race, not damage: the backup job deleted this copy
            # between our directory listing and the read (fired 2026-08-02 —
            # four freshly-rotated esv copies read as DAMAGED). Skip quietly.
            swept -= 1
        except Exception as e:
            damaged += 1
            results.append(("WARN", f"backup DAMAGED (gz): {p.name}", 1, str(e)[:60]))
    results.append(("OK  ", "backups swept (raw quick_check + gz stream-test)",
                    swept, f"{damaged} damaged" if damaged else "all intact"))


# ── Disk-usage guard (reviewer-ruled 2026-07-26, retention policy in ops.md) ──
# The 98%-full incident arrived silently; this makes it a nightly line. Usage =
# du over $HOME (what PA meters); quota from DISK_QUOTA_GB env else the Dev-tier
# default. WARN at 85%; at 95% it is an ERR whose text states the REMEDY, not
# just the number (reviewer condition).
def disk_check(quota_gb=None):
    import subprocess
    home = os.path.expanduser("~")
    try:
        # Default = the account's real quota (JP upgraded PA storage to 10 GB
        # 2026-08-01 after the 5 GB cap broke a build and a nightly backup).
        quota_gb = float(quota_gb or os.environ.get("DISK_QUOTA_GB", 10))
        used = int(subprocess.check_output(
            ["du", "-sb", home], stderr=subprocess.DEVNULL).split()[0])
        pct = used / (quota_gb * 1024**3) * 100
    except Exception as e:
        results.append(("ERR ", "disk usage", "-", str(e)[:60]))
        return
    detail = f"{used / 1024**3:.2f} GB of {quota_gb:.0f} GB ({pct:.0f}%)"
    if pct >= 95:
        results.append(("ERR ", "disk usage CRITICAL", 1,
                        detail + " — apply the retention policy (docs/claude/ops.md): "
                        "compress/delete superseded bible_pre_* fallbacks first"))
    elif pct >= 85:
        results.append(("WARN", "disk usage high", 1,
                        detail + " — retention policy due soon (docs/claude/ops.md)"))
    else:
        results.append(("OK  ", "disk usage", 0, detail))


# ── --backup-controls: the durable proof-of-fire (Session 5) ─────────────────
# The live known positive (the 07-02 corrupt gz) rotates out eventually; this
# mode is the permanent control, same pattern as cert_invariants --controls:
# seed a throwaway dir with an intact + a truncated raw db and an intact + a
# truncated gz, run the sweep on it, require EXACTLY the two damage warns.
def backup_controls():
    import gzip
    import shutil
    import tempfile
    from pathlib import Path
    tmp = Path(tempfile.mkdtemp(prefix="bkctl_"))
    try:
        good = tmp / "good.db"
        c = sqlite3.connect(str(good))
        c.execute("CREATE TABLE t(x)")
        c.execute("INSERT INTO t VALUES(1)")
        c.commit()
        c.close()
        data = good.read_bytes()
        (tmp / "bad.db").write_bytes(data[: len(data) // 2])   # truncated mid-file
        with gzip.open(tmp / "goodz.db.gz", "wb") as fo:
            fo.write(data)
        gz = (tmp / "goodz.db.gz").read_bytes()
        (tmp / "badz.db.gz").write_bytes(gz[:-8])              # gz missing its tail
        before = len(results)
        backup_checks(tmp)
        fired = [r[1] for r in results[before:] if r[0] == "WARN" and "DAMAGED" in r[1]]
        del results[before:]
        ok = (len(fired) == 2
              and any("bad.db" in f for f in fired)
              and any("badz.db.gz" in f for f in fired))
        print("backup-controls:",
              "PASS — truncated raw AND truncated gz both detected, intact copies clean"
              if ok else f"FAIL — fired on: {fired or 'nothing'}")
        return 0 if ok else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if CONTROLS:
    sys.exit(backup_controls())

if "--no-backup-check" not in sys.argv:
    backup_checks(next((a.split("=", 1)[1] for a in sys.argv
                        if a.startswith("--backup-dir=")), "~/db_backups"))

if "--no-disk-check" not in sys.argv:
    disk_check()

# ── print report ─────────────────────────────────────────────────────────────
report_lines = [f"=== bible.db health check: {DB} ===", ""]
for status, label, count, note in results:
    line = f"  [{status}] {label}: {count}"
    if note:
        line += f"   ({note})"
    report_lines.append(line)
warns = sum(1 for s, *_ in results if s == "WARN")
errs = sum(1 for s, *_ in results if s == "ERR ")
report_lines += ["", f"  {warns} warning(s), {errs} error(s)."]
report_text = "\n".join(report_lines)
print("\n" + report_text + "\n")

# ── person/place overlap (metaV) — informational ─────────────────────────────
print("=== person/place name overlap (metaV) ===")
try:
    both = conn.execute(
        """SELECT DISTINCT p.name FROM metav_people p
           JOIN metav_places pl ON pl.name = p.name COLLATE NOCASE
           ORDER BY p.name"""
    ).fetchall()
    print(f"  names that are BOTH a person and a place: {len(both)}")
    if both:
        print("  sample:", ", ".join(r[0] for r in both[:25]))
    # of those overlaps, how many can be disambiguated by the place's strongs_g
    placed = conn.execute(
        """SELECT count(DISTINCT p.name) FROM metav_people p
           JOIN metav_places pl ON pl.name = p.name COLLATE NOCASE
           WHERE pl.strongs_g IS NOT NULL AND pl.strongs_g != ''"""
    ).fetchone()[0]
    print(f"  ...of which the PLACE carries a strongs_g (disambiguable): {placed}")
except Exception as e:
    print("  (metaV overlap query failed:", str(e)[:80], ")")
conn.close()

# ── optional email (for a nightly PythonAnywhere scheduled task) ──────────────
if EMAIL:
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if root not in sys.path:
        sys.path.insert(0, root)
    try:
        from dotenv import load_dotenv
        load_dotenv(os.path.join(root, ".env"))   # a cron run has no WSGI env
    except Exception:
        pass
    from mailer import send_email, mail_configured
    to = EMAIL_TO or os.environ.get("OWNER_EMAIL") or os.environ.get("ESV_OWNER_EMAIL")
    if not to:
        print("  [email] no recipient — pass --email-to=you@example.com or set OWNER_EMAIL")
    elif ONLY_WARN and warns == 0 and errs == 0:
        print("  [email] all clear — not sending (--only-warn)")
    elif not mail_configured():
        print("  [email] SMTP not configured (set SMTP_* in .env / WSGI) — not sending")
    else:
        status = "all clear" if (warns == 0 and errs == 0) else f"{warns} warning(s), {errs} error(s)"
        sent = send_email(to, f"Lexica health check — {status}", report_text)
        print(f"  [email] {'sent to ' + to if sent else 'send FAILED (see log)'}")
