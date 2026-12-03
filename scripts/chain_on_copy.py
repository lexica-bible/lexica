#!/usr/bin/env python3
"""chain_on_copy.py - the whole words-rebuild chain on a throwaway COPY of live, for a proof (DESIGN 9.305 (5)).

On the copy only, in /rebuild-words order: step 2 the build (build_words_from_abp.run, app feed, as `--app-feed`
runs it) -> 2b prose (dry run, then apply) -> step 3 every step of finish_rebuild.sh, one at a time (the list is
read from finish_rebuild.sh itself and must equal FINISH_STEPS, or nothing runs) -> 8b.0, 8b.1, 8b.2 (dry run,
then apply), 8b.2a, 8b.3's two builders -> step 11 (build_rendering_norm: english_head_norm is a words column).
Not run: 8b.3's gates (they guard a swap; nothing here is swapped), steps 9-12 except 11 (abp_surface and side
tables, none of them a words or verses.text cell), the gates 4-7 and the swap.

After the copy is read, and after every step, it records which words rows and which verses rows that step
changed (trail.db: the step, the key, the row as that step left it, compressed), so a later read can name the step
that made each difference. At the end, keys OUTSIDE the --keep-verses verses whose row ends exactly as the copy had
it are dropped from the trail (they are no difference; the build empties english_head_norm and step 11 refills it,
so without this the trail would hold every words row twice); keys inside those verses are all kept.

THE HOLD stays: REBUILD_HOLD is still set in build_words_from_abp.main(); this calls run() on the copy, never main().
IT CANNOT REACH LIVE:
  - --src must be an existing file that is not live (dryrun_rekey_fill.is_live: not named bible.db, not the live
    path, not a link to it); the build writes <src>.new, moved to <out>/built.db; every step is given that path;
  - the guard scripts/live_guard/sitecustomize.py is loaded in this process and, through PYTHONPATH, in every python
    process the chain starts: sqlite3.connect() on the live file raises. Before any step it is fired on purpose in
    this process, in python3 and in the 8b.0 interpreter (a read-only open of live); a canary that opens live = STOP.
Nothing is deleted here; the block removes the copies.

  python3 -u scripts/chain_on_copy.py --src COPY --bh BH_SCRAPE --out DIR --keep-verses TSV [--live ~/bible-db/bible.db]

Exit 0 = the chain ran to its end (problems a step reported are listed; the RESULT line counts them);
2 = a step the chain cannot go past failed (build, prose, 8b.0-8b.2a, step 11); 1 = refused, nothing ran.
"""
import argparse
import builtins
import glob
import importlib.util
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
GUARD_DIR = HERE / "live_guard"
LIVE = Path.home() / "bible-db" / "bible.db"
VENV_PY = Path.home() / ".virtualenvs" / "bible-env" / "bin" / "python"
FINISH = HERE / "finish_rebuild.sh"

# finish_rebuild.sh's `run python3 scripts/<step> "${DB}" <args>` lines, in its order (checked against the file).
FINISH_STEPS = [
    ("import_tipnr.py", []),
    ("fix_subject_reorder.py", []),
    ("fix_mat25_37.py", []),
    ("fix_supplied_attach.py", []),
    ("fix_theos_filler_tags.py", ["--apply"]),
    ("fix_split_merges.py", ["--apply"]),
    ("fix_kyrios_mistags.py", ["--apply"]),
    ("fix_merge_misses.py", ["--apply"]),
    ("fix_idios_own.py", []),
    ("dedup_words.py", []),
    ("fix_bracket_punct.py", []),
    ("apply_abp_corrections.py", ["--apply", "--only", "verses"]),
    ("fix_emdash.py", ["--apply"]),
    ("fix_split_flip.py", ["--apply"]),
    ("apply_abp_corrections.py", ["--apply", "--only", "words"]),
]
_RUN = re.compile(r'^\s*run python3 scripts/(\S+)\s+"\$\{DB\}"\s*(.*?)\s*$')


class Stop(Exception):
    pass


def finish_steps_in_file(path=FINISH):
    """finish_rebuild.sh's run lines, in order; a `run` line of any other shape stops."""
    out = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or not re.match(r"run\s", s):
            continue
        m = _RUN.match(line)
        if not m:
            raise Stop(f"finish_rebuild.sh has a run line this entry point cannot follow: {s!r}")
        out.append((m.group(1), m.group(2).split()))
    return out


def chain(out, bh, py3="python3", venv=str(VENV_PY)):
    """The steps after the build: (label, interpreter, script, extra args, kind). kind: 'go' = a problem is listed
    and the chain goes on (as finish_rebuild.sh does, and 8b.3's builders, which write no words row);
    'stop' = the chain ends there; 'lane3' = must print LANE-3 STEP: PASS."""
    steps = [(f"3.{i + 1:02d} {s}" + (f" {' '.join(a)}" if a else ""), py3, s, a, "go")
             for i, (s, a) in enumerate(FINISH_STEPS)]
    steps += [
        ("8b.0 dry", venv, "correct_xref_vs_binding.py", ["--rebuild-step", "--out", str(out / "8b0_dry")], "stop"),
        ("8b.0", venv, "correct_xref_vs_binding.py", ["--rebuild-step", "--apply", "--out", str(out / "8b0")], "stop"),
        ("8b.1 dry", py3, "restore_frozen_pn.py", [], "stop"),
        ("8b.1", py3, "restore_frozen_pn.py", ["--apply"], "stop"),
        ("8b.2 dry", py3, "retire_hebrew_identity.py", ["--fresh-rebuild"], "stop"),
        ("8b.2", py3, "retire_hebrew_identity.py", ["--fresh-rebuild", "--apply"], "stop"),
        ("8b.2a", py3, "lane3_rebuild_step.py", [], "lane3"),
        ("8b.3 identity", py3, "build_pn_greek_identity.py", ["--apply", "--bh", str(bh)], "go"),
        ("8b.3 binding", py3, "build_entity_binding.py", ["--apply"], "go"),
        ("11", py3, "build_rendering_norm.py", [], "stop"),
    ]
    return steps


# ── the guard ───────────────────────────────────────────────────────────────────
def load_guard():
    spec = importlib.util.spec_from_file_location("lexica_live_guard", GUARD_DIR / "sitecustomize.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def child_env(live):
    env = dict(os.environ)
    env["LEXICA_LIVE_GUARD"] = str(live)
    env["PYTHONPATH"] = str(GUARD_DIR) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("NO_CORRECTIONS", None)          # finish_rebuild.sh's default: the corrections run
    return env


CANARY = ("import sqlite3, sys\n"
          "try:\n"
          "    sqlite3.connect('file:' + sys.argv[1] + '?mode=ro', uri=True)\n"
          "except sqlite3.OperationalError as e:\n"
          "    print('REFUSED: %s' % e); sys.exit(0)\n"
          "print('OPENED'); sys.exit(3)\n")


def fire_guard(guard, live, interpreters):
    """The guard must refuse live in this process and in each interpreter the chain uses."""
    guard.install(str(live))
    for form in (str(live), f"file:{live}?mode=ro"):
        try:
            sqlite3.connect(form, uri=form.startswith("file:"))
        except sqlite3.OperationalError as e:
            if guard.MARK not in str(e):
                raise Stop(f"canary (this process, {form}): {e}")
        else:
            raise Stop(f"canary (this process): live OPENED via {form!r} - the guard is not working")
    for py in interpreters:
        p = subprocess.run([py, "-c", CANARY, str(live)], capture_output=True, text=True, env=child_env(live),
                           cwd=str(ROOT))
        if p.returncode != 0 or guard.MARK not in p.stdout:
            raise Stop(f"canary ({py}): exit {p.returncode}, {(p.stdout + p.stderr).strip()[:300]!r}")
    print(f"guard fired on purpose: refused live in this process (path and read-only URI) and in "
          f"{', '.join(interpreters)}")


# ── the trail ───────────────────────────────────────────────────────────────────
def columns(conn, table):
    """Every column but a lone INTEGER PRIMARY KEY (row ids are renumbered by a rebuild)."""
    info = conn.execute(f"PRAGMA table_info({table})").fetchall()
    pks = [r for r in info if r[5]]
    drop = {pks[0][1]} if len(pks) == 1 and (pks[0][2] or "").upper() == "INTEGER" and table == "words" else set()
    return [r[1] for r in info if r[1] not in drop]


_MASK = (1 << 64) - 1


def pack(rows):
    return zlib.compress(json.dumps(rows, ensure_ascii=False).encode("utf-8"))


def unpack(blob):
    return None if blob is None else json.loads(zlib.decompress(blob).decode("utf-8"))


def _signed(h):
    return h - (1 << 64) if h >= (1 << 63) else h


def keep_verse_ids(conn, path):
    """The verse ids of a TSV's `verse` column ('Book C:V'); every one must be in the copy."""
    import csv
    want = set()
    with open(path, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            b, cv = r["verse"].split(" ")
            c, v = cv.split(":")
            want.add((b, int(c), int(v)))
    ids = {(b, c, v): i for i, b, c, v in conn.execute("SELECT id, book, chapter, verse FROM verses")}
    miss = sorted(k for k in want if k not in ids)
    if miss or not want:
        raise Stop(f"--keep-verses: {len(miss)} verse(s) not in the copy {miss[:5]} (or the file names none)")
    return {ids[k] for k in want}


def _sel(table, cols):
    if table == "words":
        return f"SELECT verse_id, position, {', '.join(cols)} FROM words"
    return f"SELECT id, NULL, {', '.join(c for c in cols if c != 'id')} FROM verses"


def digests(conn, table):
    """key -> a digest of its row(s). words key (verse_id, position) - a doubled key sums its rows' digests;
    verses key (id, None). Only digests are held, never the rows (626k words rows)."""
    cols = columns(conn, table)
    d = {}
    for r in conn.execute(_sel(table, cols)):
        k = (r[0], r[1])
        d[k] = (d.get(k, 0) + hash(tuple((x.__class__, x) for x in r[2:]))) & _MASK   # 1 / 1.0 / '1' differ
    return cols, d


def fetch(conn, table, cols, keys):
    """The full row(s) of each key, as lists (rowid order)."""
    out = {}
    if table == "words":
        q = f"SELECT {', '.join(cols)} FROM words WHERE verse_id=? AND position=? ORDER BY rowid"
        for k in keys:
            out[k] = [list(r) for r in conn.execute(q, k)]
    else:
        q = f"SELECT {', '.join(c for c in cols if c != 'id')} FROM verses WHERE id=?"
        for k in keys:
            out[k] = [list(r) for r in conn.execute(q, (k[0],))]
    return out


class Trail:
    def __init__(self, path):
        if Path(path).exists():
            raise Stop(f"{path} exists already")
        self.db = sqlite3.connect(str(path))
        self.db.execute("PRAGMA journal_mode=DELETE")
        self.db.executescript("""CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT);
            CREATE TABLE steps (n INTEGER PRIMARY KEY, label TEXT, rc INTEGER, words_changed INTEGER,
                                verses_changed INTEGER, out TEXT);
            CREATE TABLE trail (n INTEGER, kind TEXT, vid INTEGER, pos INTEGER, rows BLOB);
            CREATE INDEX trail_key ON trail (kind, vid, pos);
            CREATE TABLE base (kind TEXT, vid INTEGER, pos INTEGER, h INTEGER);""")
        self.prev = {}

    def baseline(self, conn):
        for t in ("words", "verses"):
            cols, d = digests(conn, t)
            self.db.execute("INSERT INTO meta VALUES (?,?)", (f"cols_{t}", json.dumps(cols)))
            self.db.executemany("INSERT INTO base VALUES (?,?,?,?)", ((t, k[0], k[1], _signed(h)) for k, h in d.items()))
            self.prev[t] = d
        self.db.execute("INSERT INTO meta VALUES ('baseline_words', ?)", (str(len(self.prev["words"])),))
        self.db.commit()

    def record(self, n, label, rc, conn, out):
        """The keys whose row(s) this step changed (or removed), each stored as the step left it (NULL = gone)."""
        changed = {}
        for t in ("words", "verses"):
            cols, now = digests(conn, t)
            want = json.loads(self.db.execute("SELECT v FROM meta WHERE k=?", (f"cols_{t}",)).fetchone()[0])
            if cols != want:
                raise Stop(f"after {label}: {t} columns are {cols}, the copy had {want}")
            old = self.prev[t]
            ch = [k for k, h in now.items() if old.get(k) != h] + [k for k in old if k not in now]
            rows = fetch(conn, t, cols, [k for k in ch if k in now])
            for k in ch:
                self.db.execute("INSERT INTO trail VALUES (?,?,?,?,?)",
                                (n, t, k[0], k[1], pack(rows[k]) if k in rows else None))
            self.prev[t] = now
            changed[t] = len(ch)
        self.db.execute("INSERT INTO steps VALUES (?,?,?,?,?,?)", (n, label, rc, changed["words"], changed["verses"], out))
        self.db.commit()
        return changed

    def compact(self, keep_vids):
        """Drop the trail of keys outside keep_vids whose row(s) end exactly as the copy had them."""
        drop, kept = [], 0
        for t in ("words", "verses"):
            base = {(v, p): h for v, p, h in self.db.execute("SELECT vid, pos, h FROM base WHERE kind=?", (t,))}
            fin = self.prev[t]
            for v, p in self.db.execute("SELECT DISTINCT vid, pos FROM trail WHERE kind=?", (t,)).fetchall():
                f = fin.get((v, p))
                if v not in keep_vids and base.get((v, p)) == (None if f is None else _signed(f)):
                    drop.append((t, v, p))
                else:
                    kept += 1
            del base
        before = self.db.execute("SELECT count(*) FROM trail").fetchone()[0]
        self.db.executemany("DELETE FROM trail WHERE kind=? AND vid=? AND pos IS ?", drop)
        self.db.execute("DROP TABLE base")
        after = self.db.execute("SELECT count(*) FROM trail").fetchone()[0]
        self.db.execute("INSERT INTO meta VALUES ('compacted', ?)", (json.dumps(
            {"keys_dropped": len(drop), "keys_kept": kept, "rows_before": before, "rows_after": after}),))
        self.db.commit()
        self.db.execute("VACUUM")
        return len(drop), kept, before, after


# ── the steps ───────────────────────────────────────────────────────────────────
class _Tee(io.TextIOBase):
    def __init__(self, *s):
        self.s = s

    def write(self, x):
        for s in self.s:
            s.write(x)
        return len(x)

    def flush(self):
        for s in self.s:
            s.flush()


def run_build(BW, src, bh, out):
    """build_words_from_abp.run() on the copy, app feed on - what `main()` runs for --app-feed, without the hold."""
    from abp_app_feed import FeedError
    app_out = out / "build"
    app_out.mkdir()
    try:
        app = BW.AppTransplant(BW.abp_source_texts(), count_differs=str(BW.APP_COUNT_DIFFERS), record_cells=False)
    except FeedError as e:
        raise Stop(f"the app feed: {e}")
    real_input = builtins.input

    def confirm(prompt=""):
        if "Type 'rebuild'" not in prompt:
            raise Stop(f"the build asked something unexpected: {prompt!r}")
        print(prompt + "rebuild   (typed by chain_on_copy.py; the target is the copy's .new)")
        return "rebuild"

    buf = io.StringIO()
    old_out, cwd = sys.stdout, os.getcwd()
    builtins.input, sys.stdout = confirm, _Tee(sys.stdout, buf)
    os.chdir(out)                            # the build writes pronoun_review.tsv into the current folder
    try:
        BW.run(str(src), str(bh), app=app, app_out=str(app_out))
    except SystemExit as e:
        raise Stop(f"the build stopped (exit {e.code})")
    finally:
        builtins.input, sys.stdout = real_input, old_out
        os.chdir(cwd)
    log = buf.getvalue()
    (out / "steps").mkdir(exist_ok=True)
    (out / "steps" / "02_build.out").write_text(log, encoding="utf-8")
    must = ["Rahlfs loaded.", "TAGNT loaded.", "Verses skipped: 0", "Built into: "]
    miss = [m for m in must if m not in log]
    if miss:
        raise Stop(f"the build's log lacks {miss} (no silent fallback: Rahlfs / TAGNT must load, 0 verses skipped)")
    built = Path(str(src) + ".new")
    if not built.is_file():
        raise Stop(f"no built copy at {built}")
    return built, app_out


def run_step(n, label, py, script, args, db, out, env):
    cmd = [py, str(HERE / script), str(db)] + list(args)
    f = out / "steps" / f"{n:02d}_{re.sub(r'[^A-Za-z0-9.]+', '_', label)}.out"
    t0 = time.time()
    with open(f, "w", encoding="utf-8") as fh:
        p = subprocess.run(cmd, stdout=fh, stderr=subprocess.STDOUT, cwd=str(ROOT), env=env, stdin=subprocess.DEVNULL)
    text = f.read_text(encoding="utf-8", errors="replace")
    return p.returncode, text, f, time.time() - t0


def main(argv=None):
    ap = argparse.ArgumentParser(description="The words-rebuild chain on a copy, for a proof (DESIGN 9.305 (5)).")
    ap.add_argument("--src", required=True, help="a whole-file copy of live, taken read-only")
    ap.add_argument("--bh", required=True, help="bh_scrape.db (read-only)")
    ap.add_argument("--out", required=True, help="an empty run folder; built.db and trail.db go here")
    ap.add_argument("--keep-verses", required=True, help="a TSV with a `verse` column: these verses keep their whole "
                    "trail; elsewhere a key that ends as the copy had it is dropped")
    ap.add_argument("--live", default=str(LIVE), help="the live database the guard refuses")
    ap.add_argument("--py3", default="python3")
    ap.add_argument("--venv-py", default=str(VENV_PY))
    a = ap.parse_args(argv)
    from dryrun_rekey_fill import is_live
    src, out, live, bh = Path(a.src).expanduser(), Path(a.out).expanduser(), Path(a.live).expanduser(), Path(a.bh).expanduser()
    problems = []
    try:
        if not live.is_file():
            raise Stop(f"the live database to guard is not at {live}")
        if not src.is_file() or is_live(str(src), live=str(live)):
            raise Stop(f"--src {src} is missing, is named bible.db, or is the live database")
        if not bh.is_file():
            raise Stop(f"no {bh}")
        if Path(str(src) + ".new").exists() or (out / "built.db").exists() or (out / "trail.db").exists():
            raise Stop("a built copy or trail is already there; the run folder must be fresh")
        if not Path(a.venv_py).is_file():
            raise Stop(f"the 8b.0 interpreter is not at {a.venv_py}")
        want = finish_steps_in_file()
        if want != FINISH_STEPS:
            raise Stop(f"finish_rebuild.sh's steps are not this entry point's list:\n  file {want}\n  here {FINISH_STEPS}")
        print(f"finish_rebuild.sh: {len(want)} run lines, the same as this entry point's list, in order")
        guard = load_guard()
        fire_guard(guard, live, [a.py3, a.venv_py])
        env = child_env(live)
        import build_words_from_abp as BW
        print(f"REBUILD_HOLD still set in build_words_from_abp.main(): {'yes' if BW.REBUILD_HOLD else 'NO'}")
        if not BW.REBUILD_HOLD:
            raise Stop("REBUILD_HOLD is not set - this entry point runs only while the hold is on (DESIGN 9.305 (5))")
    except Stop as e:
        print(f"CHAIN ON COPY RESULT: STOP - {e}. Nothing ran.")
        return 1

    out.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    try:
        try:
            keep = keep_verse_ids(c, a.keep_verses)
        except Stop as e:
            print(f"CHAIN ON COPY RESULT: STOP - {e}. Nothing ran.")
            return 1
        print(f"--keep-verses: {len(keep)} verses keep their whole trail")
        trail = Trail(out / "trail.db")
        trail.baseline(c)
        nw = trail.prev["words"]
        print(f"the copy (read-only): words keys {len(nw):,}; verses {len(trail.prev['verses']):,}")
    finally:
        c.close()
    rc_final = 0
    try:
        print(f"=== 2 the build on the copy (app feed) - {time.strftime('%FT%TZ', time.gmtime())} ===")
        built0, app_out = run_build(BW, src, bh, out)
        built = out / "built.db"
        os.replace(built0, built)
        print(f"built copy: {built}")
        n = 2

        def record(label, rc, f):
            con = sqlite3.connect(f"file:{built}?mode=ro", uri=True)
            try:
                ch = trail.record(n, label, rc, con, str(f))
            finally:
                con.close()
            return ch

        ch = record("2 build", 0, out / "steps" / "02_build.out")
        print(f"[02] 2 build: words rows changed vs the copy {ch['words']:,}; verses {ch['verses']:,}")
        elig = glob.glob(str(app_out / "eligible_*.tsv"))
        if len(elig) != 1:
            raise Stop(f"expected one eligible_*.tsv from the build, found {elig}")
        pre = [("2b prose dry", a.py3, "build_prose_from_app.py",
                ["--eligible", elig[0], "--dry-run"], out / "prose_dry"),
               ("2b prose", a.py3, "build_prose_from_app.py", ["--eligible", elig[0], "--apply"], out / "prose_apply")]
        for label, py, script, args, d in pre:
            n += 1
            d.mkdir()
            cmd = [py, str(HERE / script)] + args + [str(built), "--out", str(d)]
            f = out / "steps" / f"{n:02d}_{label.replace(' ', '_')}.out"
            with open(f, "w", encoding="utf-8") as fh:
                p = subprocess.run(cmd, stdout=fh, stderr=subprocess.STDOUT, cwd=str(ROOT), env=env,
                                   stdin=subprocess.DEVNULL)
            ch = record(label, p.returncode, f)
            tail = f.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-4:]
            print(f"[{n:02d}] {label}: exit {p.returncode}; words {ch['words']:,}; verses {ch['verses']:,}")
            for t in tail:
                print(f"      {t}")
            if p.returncode:
                raise Stop(f"{label} exited {p.returncode}")
        for d in ("8b0_dry", "8b0"):
            (out / d).mkdir()
        for label, py, script, args, kind in chain(out, bh, a.py3, a.venv_py):
            n += 1
            rc, text, f, secs = run_step(n, label, py, script, args, built, out, env)
            ch = record(label, rc, f)
            print(f"[{n:02d}] {label}: exit {rc}; words rows changed {ch['words']:,}; verses {ch['verses']:,}; "
                  f"{secs:.0f}s")
            lines = text.strip().splitlines()
            for t in lines[-4:]:
                print(f"      {t}")
            skips = [ln for ln in lines if "!! SKIP" in ln or "HALT" in ln]
            for s in skips:
                print(f"      >> {s.strip()}")
            if kind == "lane3" and "LANE-3 STEP: PASS" not in text:
                raise Stop(f"{label}: no 'LANE-3 STEP: PASS'")
            if rc:
                problems.append(f"{label} exited {rc}")
                if kind != "go":
                    raise Stop(f"{label} exited {rc}; the chain cannot go past it")
        con = sqlite3.connect(f"file:{built}?mode=ro", uri=True)
        try:
            bare = con.execute("SELECT count(*) FROM words WHERE strongs_base GLOB '[0-9]*'").fetchone()[0]
            w, v = (con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("words", "verses"))
        finally:
            con.close()
        print(f"the built copy at the end: words {w:,}; verses {v:,}; strongs_base without G/H {bare} (must be 0)")
        if bare:
            problems.append(f"strongs_base without G/H: {bare}")
    except Stop as e:
        print(f"CHAIN ON COPY RESULT: CHECK - {e}. Steps recorded so far are in {out / 'trail.db'}.")
        rc_final = 2
    finally:
        try:
            dk, kk, rb, ra = trail.compact(keep)
            print(f"trail: {dk:,} keys outside the kept verses ended as the copy had them and were dropped (no "
                  f"difference); {kk:,} keys kept; trail rows {rb:,} -> {ra:,}")
        except sqlite3.Error as e:
            print(f"trail: not compacted ({e}); it is whole")
        trail.db.close()
    if rc_final:
        return rc_final
    print(f"problems the steps reported: {len(problems)}")
    for p in problems:
        print(f"  - {p}")
    print(f"CHAIN ON COPY RESULT: DONE - the chain ran to its end on the copy; {len(problems)} step problem(s) listed; "
          f"live never opened (guard)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
