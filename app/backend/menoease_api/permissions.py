"""The single permission filter. Every read of an owner's data by anyone else goes through here: the recipient
views, weekly summaries, visit reports and Care Note previews.

A viewer gets data only when ALL of these hold (checked on every request, on the server):
  1. the request carries a valid session token (main.py -> auth.session_user), so the viewer is a real account;
  2. a share_recipients row links this owner to this viewer (created only by accepting an invite she sent);
  3. that share is 'active' (not paused or stopped), and its expires_at, if set, is still in the future;
  4. for live data, mode is 'live' and the category has an allowed = 1 row (private by default).
Every read is written to access_log with the categories returned; every refused read and every change to a
grant is written to audit_log, which the owner can see in Share -> Activity.
"""
import json

from . import auth

CATEGORIES = ["symptoms", "cycle", "sleep", "heart_rate", "steps", "mood", "notes"]
LABELS = {"symptoms": "Symptoms", "cycle": "Cycle", "sleep": "Sleep", "heart_rate": "Heart rate",
          "steps": "Steps", "mood": "Mood", "notes": "Log notes"}


def share_row(conn, owner_id, viewer_id):
    return conn.execute("SELECT * FROM share_recipients WHERE owner_id=? AND recipient_user_id=?", (owner_id, viewer_id)).fetchone()


def expired(row) -> bool:
    return bool(row["expires_at"]) and row["expires_at"] <= auth.iso(auth.now())


def effective_status(row) -> str | None:
    """'active', 'paused', 'stopped' or 'expired' (None if there is no share)."""
    if row is None:
        return None
    if row["status"] == "active" and expired(row):
        return "expired"
    return row["status"]


def allowed_categories(conn, owner_id, viewer_id) -> set:
    if owner_id == viewer_id:
        return set(CATEGORIES)
    row = share_row(conn, owner_id, viewer_id)
    if effective_status(row) != "active" or row["mode"] != "live":
        return set()
    return {r[0] for r in conn.execute(
        "SELECT category FROM share_permissions WHERE recipient_id=? AND allowed=1", (row["id"],))}


def filter_entry(entry: dict, allowed: set) -> dict:
    """Keep only the fields of a log entry that the viewer may see."""
    out = {"date": entry["date"]}
    if "symptoms" in allowed:
        out["symptoms"] = [{k: s[k] for k in ("name", "short", "severity", "episodes")} for s in entry["symptoms"]]
    if "mood" in allowed:
        out["mood"] = entry["mood"]
    if "sleep" in allowed:
        out["sleep_quality"] = entry["sleep_quality"]
    if "cycle" in allowed:
        out["period_flow"] = entry["period_flow"]
    if "notes" in allowed and entry.get("note"):
        out["note"] = entry["note"]
    return out


def filter_day(day: dict, allowed: set) -> dict:
    """Keep only the allowed fields of a calendar day."""
    out = {"date": day["date"], "future": day["future"]}
    shown = False
    if "symptoms" in allowed:
        out["intensity"] = day["intensity"]
        shown |= day["logged"]
    if "mood" in allowed:
        out["mood"] = day["mood"]
        shown |= day["mood"] is not None
    if "cycle" in allowed:
        out["period_flow"] = day["period_flow"]
        shown |= day["logged"]
    if "sleep" in allowed:
        out["sleep_minutes"] = day["sleep_minutes"]
        shown |= day["sleep_minutes"] is not None
    if "heart_rate" in allowed:
        out["resting_hr"] = day["resting_hr"]
    if "steps" in allowed:
        out["steps"] = day["steps"]
    out["has_data"] = shown
    return out


def log_access(conn, owner_id, viewer_id, view: str, allowed: set):
    row = share_row(conn, owner_id, viewer_id)
    if row is not None:
        conn.execute("INSERT INTO access_log(recipient_id, view, categories) VALUES (?,?,?)",
                     (row["id"], view, json.dumps(sorted(allowed))))
        conn.commit()


def audit(conn, owner_id, actor_id, action: str, **detail):
    conn.execute("INSERT INTO audit_log(owner_id, actor_id, action, detail) VALUES (?,?,?,?)",
                 (owner_id, actor_id, action, json.dumps(detail, sort_keys=True)))
    conn.commit()
