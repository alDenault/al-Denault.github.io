"""Accounts, passwords and sessions.

* Passwords: scrypt (memory-hard, Python standard library) with a random 16-byte salt per password. The stored
  string is ``scrypt$n$r$p$salt$hash``, so the cost can be raised later without breaking old hashes.
* Wrong passwords: one generic message for "no such email" and "wrong password" (no account enumeration), and
  5 failures in a row lock the account for 5 minutes.
* Sessions: a random 256-bit bearer token goes to the browser; only its SHA-256 is stored. Sessions expire after
  12 hours, and sign-out (or deleting the account) revokes them on the server.
* Invite tokens use the same random-token + stored-hash pattern (see main.py, /api/invites).
"""
import base64
import datetime as dt
import functools
import hashlib
import hmac
import os
import re
import secrets
import uuid

SESSION_HOURS = 12
MAX_FAILED = 5
LOCK_MINUTES = 5
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[A-Za-z]{2,}$")
COMMON_PASSWORDS = {"password", "password1", "12345678", "123456789", "qwerty123", "iloveyou", "menopause", "letmein123"}
CONSENT_VERSION = "2026-12"

# Synthetic demo personas all share one published demo password (README, testing instructions). It is not a
# secret: it only opens synthetic accounts in a throwaway sandbox. Set MENOEASE_DEMO_LOGIN=0 to turn demo
# sign-in off entirely.
DEMO_PASSWORD = os.environ.get("MENOEASE_DEMO_PASSWORD", "menoease-demo")
DEMO_EMAILS = {"u_diane": "diane@demo.menoease.app", "u_mark": "mark@demo.menoease.app",
               "u_sofia": "sofia@demo.menoease.app"}


def demo_login_enabled() -> bool:
    return os.environ.get("MENOEASE_DEMO_LOGIN", "1") != "0"


# ---------------------------------------------------------------- passwords

N, R, P = 2 ** 14, 8, 1


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    h = hashlib.scrypt(password.encode(), salt=salt, n=N, r=R, p=P, dklen=32)
    return f"scrypt${N}${R}${P}${_b64(salt)}${_b64(h)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, h = stored.split("$")
        if algo != "scrypt":
            return False
        got = hashlib.scrypt(password.encode(), salt=_unb64(salt), n=int(n), r=int(r), p=int(p), dklen=len(_unb64(h)))
        return hmac.compare_digest(got, _unb64(h))
    except (ValueError, TypeError):
        return False


_DUMMY = hash_password("timing-equaliser")   # checked when the email is unknown, so both paths take as long


@functools.lru_cache(maxsize=1)
def demo_password_hash() -> str:
    """One hash per server process for the shared demo password (seeding a sandbox stays fast)."""
    return hash_password(DEMO_PASSWORD)


def password_problem(password: str, email: str = "") -> str | None:
    if len(password) < 10:
        return "Use at least 10 characters."
    if len(password) > 128:
        return "Use at most 128 characters."
    if password.lower() in COMMON_PASSWORDS or password.lower() == email.lower().split("@")[0]:
        return "That password is too easy to guess."
    return None


def normalise_email(email: str) -> str:
    return (email or "").strip().lower()


# ---------------------------------------------------------------- tokens

def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None, microsecond=0)


def iso(t: dt.datetime) -> str:
    return t.isoformat(sep=" ")


# ---------------------------------------------------------------- accounts and sessions

class AuthError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def create_account(conn, email: str, password: str, display_name: str, role: str) -> str:
    email = normalise_email(email)
    if not EMAIL_RE.match(email):
        raise AuthError(400, "Enter a valid email address.")
    problem = password_problem(password, email)
    if problem:
        raise AuthError(400, problem)
    if conn.execute("SELECT 1 FROM credentials WHERE email=?", (email,)).fetchone():
        raise AuthError(409, "An account with this email already exists. Sign in instead.")
    uid = "u_" + uuid.uuid4().hex[:12]
    conn.execute("INSERT INTO users(id, display_name, role, is_synthetic) VALUES (?,?,?,0)", (uid, display_name.strip(), role))
    conn.execute("INSERT INTO credentials(user_id, email, password_hash) VALUES (?,?,?)", (uid, email, hash_password(password)))
    return uid


def check_password(conn, email: str, password: str) -> str:
    """Return the user id, or raise AuthError with one generic message."""
    email = normalise_email(email)
    row = conn.execute("SELECT * FROM credentials WHERE email=?", (email,)).fetchone()
    t = now()
    if row is None:
        verify_password(password, _DUMMY)
        raise AuthError(401, "Email or password is incorrect.")
    if row["locked_until"] and row["locked_until"] > iso(t):
        raise AuthError(429, "Too many wrong passwords. Try again in a few minutes.")
    if not verify_password(password, row["password_hash"]):
        failed = row["failed_attempts"] + 1
        locked = iso(t + dt.timedelta(minutes=LOCK_MINUTES)) if failed >= MAX_FAILED else None
        conn.execute("UPDATE credentials SET failed_attempts=?, locked_until=? WHERE user_id=?",
                     (0 if locked else failed, locked, row["user_id"]))
        conn.commit()
        raise AuthError(401, "Email or password is incorrect.")
    conn.execute("UPDATE credentials SET failed_attempts=0, locked_until=NULL WHERE user_id=?", (row["user_id"],))
    return row["user_id"]


def start_session(conn, user_id: str) -> str:
    token = new_token()
    conn.execute("INSERT INTO auth_sessions(token_hash, user_id, expires_at) VALUES (?,?,?)",
                 (token_hash(token), user_id, iso(now() + dt.timedelta(hours=SESSION_HOURS))))
    conn.commit()
    return token


def session_user(conn, token: str | None) -> str | None:
    if not token:
        return None
    row = conn.execute("SELECT user_id FROM auth_sessions WHERE token_hash=? AND revoked_at IS NULL AND expires_at > ?",
                       (token_hash(token), iso(now()))).fetchone()
    return row[0] if row else None


def end_session(conn, token: str):
    conn.execute("UPDATE auth_sessions SET revoked_at=? WHERE token_hash=?", (iso(now()), token_hash(token)))
    conn.commit()


def record_consents(conn, user_id: str, kinds):
    for k in kinds:
        conn.execute("INSERT OR IGNORE INTO consents(user_id, kind, version) VALUES (?,?,?)", (user_id, k, CONSENT_VERSION))
