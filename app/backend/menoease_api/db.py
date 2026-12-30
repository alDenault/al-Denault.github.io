"""SQLite helpers. Each demo sandbox (one per browser) gets its own database file, so visitors never see
each other's changes and "Reset demo" simply re-creates the file from the synthetic seed."""
import os
import pathlib
import re
import sqlite3
import uuid

from . import seed

SCHEMA = pathlib.Path(__file__).with_name("schema.sql").read_text()
DATA_DIR = pathlib.Path(os.environ.get("MENOEASE_DATA_DIR", pathlib.Path(__file__).resolve().parent.parent / "sandboxes"))
SESSION_RE = re.compile(r"^[a-f0-9]{32}$")
# Bump when schema.sql changes. A sandbox file built by an older version (for example one left over from before
# accounts existed) is rebuilt from the seed on first use instead of failing with "no such table".
SCHEMA_VERSION = 3                                       # 3: no clinician persona


def _path(session_id: str) -> pathlib.Path:
    if not SESSION_RE.match(session_id or ""):
        raise ValueError("bad session id")
    return DATA_DIR / f"{session_id}.db"


def connect(session_id: str) -> sqlite3.Connection:
    path = _path(session_id)
    if not path.exists():
        create(session_id)
    conn = sqlite3.connect(path, check_same_thread=False)   # FastAPI may close it from another worker thread
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def create(session_id: str | None = None, persona: str | None = None) -> str:
    """Create (or re-create) a sandbox database seeded with the synthetic persona."""
    session_id = session_id or uuid.uuid4().hex
    DATA_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = _path(session_id)
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    conn = sqlite3.connect(tmp)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    seed.seed(conn)
    if persona:                                   # swap Diane's records for a synthetic persona's
        _persona_module().load_persona(conn, persona)
    from .demo_history import seed_history        # synthetic earlier chats, from the logs as they are right now
    seed_history(conn, seed.today())
    if path.exists():                             # reset / persona switch / rebuild: keep accounts people made
        try:
            _carry_over(conn, path)
        except sqlite3.DatabaseError:
            conn.rollback()                       # unreadable old file: start clean rather than fail
    conn.commit()
    conn.close()
    os.chmod(tmp, 0o600)                                   # health data: readable by the server's OS user only
    os.replace(tmp, path)
    return session_id


def _cols(conn, schema, table):
    return [r[1] for r in conn.execute(f"PRAGMA {schema}.table_info({table})")]


def _copy(conn, table, where, args=(), remap=None, new_id=False):
    """Copy rows of old.<table> matching `where` into main.<table>. remap: {column: {old: new}}.
    With new_id the integer id is re-assigned; returns {old id: new id}."""
    cols = [c for c in _cols(conn, "main", table) if c in set(_cols(conn, "old", table))]
    if not cols:
        return {}
    ids = {}
    for row in conn.execute(f"SELECT {', '.join(cols)} FROM old.{table} WHERE {where}", args).fetchall():
        vals = dict(zip(cols, row))
        for col, mapping in (remap or {}).items():
            if col in vals and vals[col] is not None:
                if vals[col] not in mapping:
                    break                                    # points at something that was not carried over
                vals[col] = mapping[vals[col]]
        else:
            old_id = vals.pop("id") if new_id else None
            keys = list(vals)
            cur = conn.execute(f"INSERT OR IGNORE INTO main.{table}({', '.join(keys)}) VALUES ({', '.join('?' * len(keys))})",
                               [vals[k] for k in keys])
            if new_id and cur.rowcount:
                ids[old_id] = cur.lastrowid
    return ids


def _carry_over(conn, old_path):
    """Copy accounts made by sign-up (users.is_synthetic = 0) and their own data from the old sandbox file into the
    freshly seeded one, so "Reset demo", a persona switch or a schema rebuild never deletes someone's account.
    Sign-in sessions are not carried over: a reset still signs everyone out."""
    conn.commit()
    conn.execute("ATTACH DATABASE ? AS old", (str(old_path),))
    try:
        if "is_synthetic" not in _cols(conn, "old", "users") or "email" not in _cols(conn, "old", "credentials"):
            return
        # skip an account whose email the new seed already uses
        taken = {r[0].lower() for r in conn.execute("SELECT email FROM main.credentials")}
        keep = [r[0] for r in conn.execute("SELECT u.id, c.email FROM old.users u JOIN old.credentials c ON c.user_id = u.id "
                                           "WHERE u.is_synthetic = 0").fetchall() if r[1].lower() not in taken]
        if not keep:
            return
        users = {u: u for u in keep}
        q = f"IN ({', '.join('?' * len(keep))})"
        _copy(conn, "users", f"id {q}", keep)
        for t in ("credentials", "consents", "profiles", "wearable_daily"):
            _copy(conn, t, f"user_id {q}", keep)
        entries = _copy(conn, "journal_entries", f"user_id {q}", keep, new_id=True)
        if entries:
            eq = f"IN ({', '.join('?' * len(entries))})"
            for t in ("entry_symptoms", "entry_triggers"):
                _copy(conn, t, f"entry_id {eq}", list(entries), remap={"entry_id": entries})
        _copy(conn, "care_notes", f"owner_id {q}", keep, new_id=True)
        msgs = _copy(conn, "chat_messages", f"user_id {q}", keep, new_id=True)
        _copy(conn, "chat_summaries", f"user_id {q}", keep, new_id=True, remap={"from_id": msgs, "to_id": msgs})
        invites = _copy(conn, "invites", f"owner_id {q}", keep, new_id=True, remap={"accepted_by": users})
        shares = _copy(conn, "share_recipients", f"owner_id {q} AND recipient_user_id {q}", keep + keep, new_id=True,
                       remap={"invite_id": invites})
        if shares:
            sq = f"IN ({', '.join('?' * len(shares))})"
            _copy(conn, "share_permissions", f"recipient_id {sq}", list(shares), remap={"recipient_id": shares})
        _copy(conn, "audit_log", f"owner_id {q}", keep, new_id=True)
    finally:
        conn.commit()
        conn.execute("DETACH DATABASE old")


def _persona_module():
    import sys
    folder = str(pathlib.Path(__file__).resolve().parents[3] / "data" / "synthetic")
    if folder not in sys.path:
        sys.path.insert(0, folder)
    import load_personas
    return load_personas


def personas() -> list:
    """Choices for the demo's persona picker. 'diane' is the original demo data."""
    first = dict(id="diane", label="Diane, 49 (original demo)",
                 blurb="The demo story: hot flushes and night sweats worsening over three weeks.")
    return [first] + [dict(id=k, **v) for k, v in _persona_module().CATALOG.items()]


def exists(session_id: str) -> bool:
    try:
        path = _path(session_id)
    except ValueError:
        return False
    if not path.exists():
        return False
    try:
        c = sqlite3.connect(path)
        version = c.execute("PRAGMA user_version").fetchone()[0]
        c.close()
    except sqlite3.DatabaseError:
        version = -1                                     # unreadable file: rebuild it
    if version != SCHEMA_VERSION:
        create(session_id)
    return True


def sandboxes_with_email(email: str, skip: str | None = None, limit: int = 500) -> list[str]:
    """Other sandbox files (newest first) that hold an account made by sign-up with this email. Lets someone sign in
    from a browser, tab or address whose demo copy is not the one they signed up in."""
    if not DATA_DIR.exists():
        return []
    files = sorted(DATA_DIR.glob("*.db"), key=lambda p: p.stat().st_mtime, reverse=True)[:limit]
    found = []
    for f in files:
        sid = f.stem
        if sid == skip or not SESSION_RE.match(sid):
            continue
        try:
            c = sqlite3.connect(f"file:{f}?mode=ro", uri=True)
            hit = c.execute("SELECT 1 FROM credentials cr JOIN users u ON u.id = cr.user_id "
                            "WHERE cr.email = ? AND u.is_synthetic = 0", (email,)).fetchone()
            c.close()
        except sqlite3.DatabaseError:
            continue
        if hit:
            found.append(sid)
    return found
