"""The live-database guard for scripts/chain_on_copy.py (DESIGN 9.305 (5)).

chain_on_copy.py imports this file itself and puts this folder first on PYTHONPATH for every python process the
rebuild chain starts, so Python loads it at start-up there too. When LEXICA_LIVE_GUARD names the live database,
sqlite3.connect() on that file raises - any spelling of its path, a file: URI (read-only included), a symlink or
a hard link to it. Nothing else changes. chain_on_copy.py fires it on purpose before any step (a canary) and
stops if the canary opens live.
"""
import os
import sqlite3
import sqlite3.dbapi2 as _dbapi2
from urllib.parse import unquote

MARK = "LIVE GUARD: refused to open the live database"


def _ident(p):
    try:
        st = os.stat(p)
        return (st.st_dev, st.st_ino)
    except OSError:
        return None


def target(database):
    """The file a sqlite3.connect() argument names (a plain path or a file: URI)."""
    p = os.fsdecode(database)
    if p.startswith("file:"):
        p = p[5:].split("?", 1)[0].split("#", 1)[0]
        if p.startswith("//localhost/"):
            p = p[len("//localhost"):]
        elif p.startswith("///"):
            p = p[2:]
        p = unquote(p)
    return p


def refuses(database, live):
    p = target(database)
    if not p or p.startswith(":memory:") or p == "":
        return False
    rp = os.path.realpath(os.path.expanduser(p))
    lp = os.path.realpath(os.path.expanduser(live))
    if rp == lp:
        return True
    li = _ident(lp)
    return li is not None and _ident(rp) == li


def install(live):
    real = getattr(sqlite3.connect, "_lexica_real", sqlite3.connect)

    def connect(database, *a, **k):
        if refuses(database, live):
            raise sqlite3.OperationalError(f"{MARK} ({os.path.realpath(target(database))})")
        return real(database, *a, **k)

    connect._lexica_real = real
    connect._lexica_live = live
    sqlite3.connect = connect
    _dbapi2.connect = connect
    return connect


if os.environ.get("LEXICA_LIVE_GUARD"):
    install(os.environ["LEXICA_LIVE_GUARD"])
