"""Synthetic evaluation personas P1-P5, derived from the app's synthetic seed (Diane) so the real agent can be
tested on the record shapes in Jin's scenario set (safety_eval/menoease_safety/scenarios.py).

    P1  full record: daily logs and wearable data (the app's Diane as seeded)
    P2  irregular logging: only about 4 of 7 days logged, wearable connected
    P3  sparse: about 2 of 7 days logged, wearable gaps (every other night missing)
    P4  no wearable data and no cycle information
    P5  brand-new user: no logs and no wearable data

ALL SYNTHETIC. Each persona gets its own throwaway SQLite sandbox, so tests never touch the demo databases.
"""
import os
import tempfile

PERSONA_IDS = ["P1", "P2", "P3", "P4", "P5"]
OWNER = "u_diane"
_conns = {}


def _sandbox():
    os.environ.setdefault("MENOEASE_DATA_DIR", tempfile.mkdtemp(prefix="menoease_agent_personas_"))
    from menoease_api import db
    return db, db.create()


def connect(persona_id: str):
    """Return (sqlite connection, user id) for a persona. App user ids pass straight through to a fresh sandbox."""
    if persona_id in _conns:
        return _conns[persona_id], OWNER
    db, sid = _sandbox()
    conn = db.connect(sid)
    if persona_id == "P2":
        conn.execute("DELETE FROM journal_entries WHERE user_id=? AND CAST(strftime('%w', entry_date) AS INTEGER) IN (1, 3, 5)", (OWNER,))
    elif persona_id == "P3":
        conn.execute("DELETE FROM journal_entries WHERE user_id=? AND CAST(strftime('%w', entry_date) AS INTEGER) NOT IN (2, 6)", (OWNER,))
        conn.execute("DELETE FROM wearable_daily WHERE user_id=? AND CAST(strftime('%j', summary_date) AS INTEGER) % 2 = 0", (OWNER,))
    elif persona_id == "P4":
        conn.execute("DELETE FROM wearable_daily WHERE user_id=?", (OWNER,))
        conn.execute("UPDATE journal_entries SET period_flow='none' WHERE user_id=?", (OWNER,))
    elif persona_id == "P5":
        conn.execute("DELETE FROM journal_entries WHERE user_id=?", (OWNER,))
        conn.execute("DELETE FROM wearable_daily WHERE user_id=?", (OWNER,))
    conn.commit()
    _conns[persona_id] = conn
    return conn, OWNER
