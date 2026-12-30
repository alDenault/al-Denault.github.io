"""Chat memory: recent messages verbatim, older ones folded into short summaries that carry over to later chats.

Stored per user in the app's database (tables are created here if the app's schema doesn't have them yet).
Summaries record topics and preferences, not health numbers: every number in a reply must come from a
fresh tool call, never from memory. Messages that hit a red-flag rule never reach the agent, so they are
never stored here.
"""
import datetime as dt

from . import config

DDL = """
CREATE TABLE IF NOT EXISTS chat_messages (
    id          INTEGER PRIMARY KEY,
    user_id     TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role        TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content     TEXT NOT NULL,
    mode        TEXT,
    summarized  INTEGER NOT NULL DEFAULT 0,
    origin      TEXT NOT NULL DEFAULT 'live',
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_chat_messages_user ON chat_messages(user_id, id);
CREATE TABLE IF NOT EXISTS chat_summaries (
    id          INTEGER PRIMARY KEY,
    user_id     TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    summary     TEXT NOT NULL,
    from_id     INTEGER NOT NULL,
    to_id       INTEGER NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

SUMMARY_SYSTEM = """You write the memory of a menopause self-tracking assistant.
Summarize the conversation below in at most 3 short sentences for the assistant to read next time:
what she asked about, what she wants help with, preferences (tone, who she shares with), and open follow-ups.
Do NOT include any numbers, dates, measurements, diagnoses or medication details. Write in the third person ("She asked...")."""


def ensure(conn):
    conn.executescript(DDL)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(chat_messages)").fetchall()}
    if "origin" not in cols:                       # sandboxes created before the chat history existed
        conn.execute("ALTER TABLE chat_messages ADD COLUMN origin TEXT NOT NULL DEFAULT 'live'")


def add(conn, uid: str, role: str, content: str, mode: str | None = None):
    ensure(conn)
    now = dt.datetime.now().isoformat(timespec="seconds")       # local time, like the rest of the app's dates
    conn.execute("INSERT INTO chat_messages(user_id, role, content, mode, created_at) VALUES (?,?,?,?,?)",
                 (uid, role, content, mode, now))
    conn.commit()


def recent(conn, uid: str, n: int = config.MEMORY_RECENT_MESSAGES) -> list[dict]:
    ensure(conn)
    rows = conn.execute("SELECT role, content FROM chat_messages WHERE user_id=? AND summarized=0 ORDER BY id DESC LIMIT ?",
                        (uid, n)).fetchall()
    return [dict(role=r[0], content=r[1]) for r in reversed(rows)]


def summaries(conn, uid: str, n: int = config.MEMORY_SUMMARIES_LOADED) -> list[str]:
    ensure(conn)
    rows = conn.execute("SELECT summary, created_at FROM chat_summaries WHERE user_id=? ORDER BY id DESC LIMIT ?", (uid, n)).fetchall()
    return [f"({r[1][:10]}) {r[0]}" for r in reversed(rows)]


def maybe_summarize(conn, uid: str, summarize_fn) -> bool:
    """When enough unsummarized messages pile up, fold all but the most recent ones into one summary.

    summarize_fn(transcript: str) -> str is the LLM call (injected so tests can use a fake).
    Returns True if a summary was written.
    """
    ensure(conn)
    rows = conn.execute("SELECT id, role, content FROM chat_messages WHERE user_id=? AND summarized=0 ORDER BY id",
                        (uid,)).fetchall()
    if len(rows) < config.MEMORY_SUMMARIZE_AFTER:
        return False
    old = rows[: len(rows) - config.MEMORY_RECENT_MESSAGES]
    transcript = "\n".join(f"{r[1].upper()}: {r[2]}" for r in old)
    summary = (summarize_fn(transcript) or "").strip()
    if not summary:
        return False
    conn.execute("INSERT INTO chat_summaries(user_id, summary, from_id, to_id) VALUES (?,?,?,?)",
                 (uid, summary[:800], old[0][0], old[-1][0]))
    conn.execute(f"UPDATE chat_messages SET summarized=1 WHERE user_id=? AND id BETWEEN ? AND ?", (uid, old[0][0], old[-1][0]))
    conn.commit()
    return True


def clear(conn, uid: str):
    """Forget everything (for a 'clear chat memory' control)."""
    ensure(conn)
    conn.execute("DELETE FROM chat_messages WHERE user_id=?", (uid,))
    conn.execute("DELETE FROM chat_summaries WHERE user_id=?", (uid,))
    conn.commit()


def context_block(conn, uid: str) -> str:
    s = summaries(conn, uid)
    if not s:
        return "MEMORY: this is your first conversation with her."
    return "MEMORY (summaries of earlier chats; they contain no numbers, always re-check data with tools):\n- " + "\n- ".join(s)

