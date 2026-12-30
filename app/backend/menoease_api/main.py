"""MenoEase API (FastAPI).

Every request carries two headers set by the frontend:
  X-Demo-Session  which sandbox database to use (one per browser, created by POST /api/demo/session). A sandbox
                  is a complete, isolated copy of the app's database, so demo visitors never see each other.
  Authorization   "Bearer <token>" from /api/auth/login or /api/auth/signup. The server looks the token up in
                  auth_sessions; who you are comes only from that, never from anything else the browser sends.

Owner endpoints (/api/me, /api/entries, /api/insights, /api/chat, /api/share/...) act on the signed-in
account's own data. Recipient endpoints (/api/shared/{owner_id}/...) return only what permissions.py allows.

Run from MenoEase/app/backend:  uvicorn menoease_api.main:app --reload --port 8000
"""
import datetime as dt
import json
import mimetypes
import pathlib

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import analytics as A
from . import auth, db, permissions, safety, writer
from .permissions import audit
from .seed import today

app = FastAPI(title="MenoEase API", version="0.2.0")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",                  # invite links carry a token: never leak it in a Referer
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Content-Security-Policy": ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
                                "font-src 'self' https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; "
                                "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"),
}


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    for k, v in SECURITY_HEADERS.items():
        response.headers.setdefault(k, v)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"   # health data is never cached by the browser or a proxy
    return response


@app.exception_handler(auth.AuthError)
def auth_error(_, e: auth.AuthError):
    return JSONResponse({"detail": e.message}, status_code=e.status)


# ---------------------------------------------------------------- request context

class Ctx:
    def __init__(self, conn, viewer=None, token=None):
        self.conn, self.viewer, self.token = conn, viewer, token
        self.user = conn.execute("SELECT * FROM users WHERE id=?", (viewer,)).fetchone() if viewer else None

    @property
    def first_name(self):
        return writer.first_name(self.conn, self.viewer)


def sandbox(x_demo_session: str = Header(...)):
    """The demo sandbox only (sign-up, sign-in, invite preview). 410 means: make a new sandbox."""
    if not db.exists(x_demo_session):
        raise HTTPException(410, "This demo sandbox was reset or expired. Start a new one.")
    conn = db.connect(x_demo_session)
    try:
        yield Ctx(conn)
    finally:
        conn.close()


def _bearer(authorization: str | None) -> str | None:
    if authorization and authorization[:7].lower() == "bearer ":
        return authorization[7:].strip() or None
    return None


def ctx(x_demo_session: str = Header(...), authorization: str | None = Header(None)):
    """A signed-in request. The viewer comes only from the session token."""
    if not db.exists(x_demo_session):
        raise HTTPException(410, "This demo sandbox was reset or expired. Start a new one.")
    conn = db.connect(x_demo_session)
    token = _bearer(authorization)
    uid = auth.session_user(conn, token)
    if uid is None:
        conn.close()
        raise HTTPException(401, "Please sign in.", headers={"WWW-Authenticate": "Bearer"})
    try:
        yield Ctx(conn, uid, token)
    finally:
        conn.close()


def owner(c: Ctx = Depends(ctx)):
    if c.user["role"] != "primary":
        raise HTTPException(403, "This account only views what others share with it. Use 'Shared with you'.")
    return c


def recipient(c: Ctx = Depends(ctx)):
    return c


# ---------------------------------------------------------------- demo session

def _persona(p):
    """None = the original Diane demo data; otherwise a persona id from the picker."""
    if p in (None, "", "diane"):
        return None
    if p not in {x["id"] for x in db.personas()}:
        raise HTTPException(400, "Unknown persona")
    return p


@app.get("/api/demo/personas")
def demo_personas():
    return db.personas()


@app.post("/api/demo/session")
def new_session(persona: str | None = None):
    return {"session_id": db.create(persona=_persona(persona)), "today": str(today())}


@app.post("/api/demo/reset")
def reset(x_demo_session: str = Header(...), persona: str | None = None):
    if not db.SESSION_RE.match(x_demo_session):
        raise HTTPException(400, "bad session")
    db.create(x_demo_session, persona=_persona(persona))
    return {"session_id": x_demo_session, "today": str(today())}

@app.get("/api/demo/users")
def users(c: Ctx = Depends(sandbox)):
    """The synthetic demo personas (for the presenter's "Viewing as" switcher and the demo sign-in buttons).
    Accounts created by sign-up are never listed. Empty when demo sign-in is turned off."""
    if not auth.demo_login_enabled():
        return []
    rows = c.conn.execute("SELECT u.*, sr.status, sr.mode, cr.email FROM users u JOIN credentials cr ON cr.user_id = u.id "
                          "LEFT JOIN share_recipients sr ON sr.recipient_user_id = u.id AND sr.owner_id = 'u_diane' "
                          "WHERE u.is_synthetic = 1 ORDER BY u.role, u.rowid").fetchall()
    return [dict(id=r["id"], name=r["display_name"], role=r["role"], relationship=r["relationship"], age=r["age"],
                 blurb=r["blurb"], share_status=r["status"], share_mode=r["mode"], email=r["email"]) for r in rows]


class DemoLoginIn(BaseModel):
    user_id: str


@app.post("/api/demo/login")
def demo_login(body: DemoLoginIn, c: Ctx = Depends(sandbox)):
    """Presenter shortcut: sign in as a synthetic persona with the published demo password. This is an ordinary
    password check against the stored scrypt hash (no bypass), and it refuses real (signed-up) accounts."""
    if not auth.demo_login_enabled():
        raise HTTPException(404, "Demo sign-in is turned off.")
    row = c.conn.execute("SELECT cr.email FROM users u JOIN credentials cr ON cr.user_id=u.id WHERE u.id=? AND u.is_synthetic=1",
                         (body.user_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Not a demo account.")
    uid = auth.check_password(c.conn, row["email"], auth.DEMO_PASSWORD)
    return _session_response(c.conn, uid)


@app.get("/api/health")
def health():
    return {"status": "ok", "agent_mode": writer.AGENT_MODE, "safety_mode": safety.SAFETY_MODE, "today": str(today()),
            "demo_login": auth.demo_login_enabled()}


# ---------------------------------------------------------------- accounts: sign-up, sign-in, profile

class SignUpIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)
    invite_token: str | None = Field(default=None, max_length=100)
    agree_terms: bool = False
    agree_health_data: bool = False                    # tracking her own health data (not needed by invitees)
    agree_not_medical_advice: bool = False


class LoginIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)


def _me(conn, uid):
    u = conn.execute("SELECT u.*, cr.email FROM users u LEFT JOIN credentials cr ON cr.user_id=u.id WHERE u.id=?", (uid,)).fetchone()
    prof = conn.execute("SELECT * FROM profiles WHERE user_id=?", (uid,)).fetchone()
    sharing_with_me = conn.execute("SELECT COUNT(*) FROM share_recipients WHERE recipient_user_id=? AND status!='stopped'", (uid,)).fetchone()[0]
    return dict(id=u["id"], name=u["display_name"], email=u["email"], role=u["role"], relationship=u["relationship"],
                synthetic=bool(u["is_synthetic"]), onboarded=u["role"] != "primary" or bool(prof and prof["onboarded_at"]),
                shared_with_me=sharing_with_me)


def _session_response(conn, uid):
    return {"token": auth.start_session(conn, uid), "expires_in_hours": auth.SESSION_HOURS, "user": _me(conn, uid)}


@app.post("/api/auth/signup")
def signup(body: SignUpIn, c: Ctx = Depends(sandbox)):
    invitee = bool(body.invite_token)
    if not body.agree_terms or not body.agree_not_medical_advice or (not invitee and not body.agree_health_data):
        raise HTTPException(400, "Please read and accept the items below to continue.")
    if invitee:
        inv = _invite_by_token(c.conn, body.invite_token)
        if _invite_status(inv) != "pending":
            raise HTTPException(400, "This invite link is no longer valid. Ask for a new one.")
        if auth.normalise_email(body.email) != auth.normalise_email(inv["email"]):
            raise HTTPException(400, "Use the email address the invite was sent to.")
    uid = auth.create_account(c.conn, body.email, body.password, body.name, "recipient" if invitee else "primary")
    if invitee:
        auth.record_consents(c.conn, uid, ["terms", "not_medical_advice", "recipient_privacy"])
        c.conn.execute("UPDATE users SET relationship=? WHERE id=?", (inv["relationship"], uid))
        _accept_invite(c.conn, inv, uid)
    else:
        auth.record_consents(c.conn, uid, ["terms", "health_data", "not_medical_advice"])
        c.conn.execute("INSERT INTO profiles(user_id) VALUES (?)", (uid,))
    c.conn.commit()
    return _session_response(c.conn, uid)


@app.post("/api/auth/login")
def login(body: LoginIn, c: Ctx = Depends(sandbox), x_demo_session: str = Header(...)):
    email = auth.normalise_email(body.email)
    if not c.conn.execute("SELECT 1 FROM credentials WHERE email=?", (email,)).fetchone():
        # Not in this browser's demo copy. An account made by sign-up in another browser, tab or address lives in
        # that copy: sign in there and tell the browser to switch to it. Same password check, same generic errors.
        for sid in db.sandboxes_with_email(email, skip=x_demo_session):
            other = db.connect(sid)
            try:
                uid = auth.check_password(other, email, body.password)
            except auth.AuthError:
                other.close()
                raise
            try:
                return {**_session_response(other, uid), "session_id": sid}
            finally:
                other.close()
    uid = auth.check_password(c.conn, body.email, body.password)
    return {**_session_response(c.conn, uid), "session_id": x_demo_session}


@app.post("/api/auth/logout")
def logout(c: Ctx = Depends(ctx)):
    auth.end_session(c.conn, c.token)
    return {"signed_out": True}


@app.get("/api/auth/me")
def whoami(c: Ctx = Depends(ctx)):
    return _me(c.conn, c.viewer)


STAGES = "^(perimenopause|menopause|postmenopause|not_sure)$"
GOALS = {"understand_patterns", "prepare_visit", "share_family", "sleep_better", "track_cycle"}


class ProfileIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    birth_year: int | None = Field(default=None, ge=1920, le=2010)
    stage: str | None = Field(default=None, pattern=STAGES)
    focus_symptoms: list[int] = Field(default=[], max_length=10)
    goals: list[str] = Field(default=[], max_length=5)
    wearable: bool = False                             # connect the (simulated) tracker
    finish: bool = True


@app.get("/api/me/profile")
def get_profile(c: Ctx = Depends(owner)):
    p = c.conn.execute("SELECT * FROM profiles WHERE user_id=?", (c.viewer,)).fetchone()
    return dict(name=c.user["display_name"], birth_year=p["birth_year"] if p else None, stage=p["stage"] if p else None,
                focus_symptoms=json.loads(p["focus_symptoms"] or "[]") if p else [], goals=json.loads(p["goals"] or "[]") if p else [],
                wearable_source=p["wearable_source"] if p else None, onboarded=bool(p and p["onboarded_at"]))


@app.put("/api/me/profile")
def save_profile(body: ProfileIn, c: Ctx = Depends(owner)):
    valid = {r[0] for r in c.conn.execute("SELECT id FROM symptoms")}
    if set(body.focus_symptoms) - valid:
        raise HTTPException(400, "Unknown symptom")
    if set(body.goals) - GOALS:
        raise HTTPException(400, "Unknown goal")
    if body.name:
        c.conn.execute("UPDATE users SET display_name=? WHERE id=?", (body.name.strip(), c.viewer))
    c.conn.execute(
        "INSERT INTO profiles(user_id, birth_year, stage, focus_symptoms, goals, wearable_source, onboarded_at) VALUES (?,?,?,?,?,?,?) "
        "ON CONFLICT(user_id) DO UPDATE SET birth_year=excluded.birth_year, stage=excluded.stage, focus_symptoms=excluded.focus_symptoms, "
        "goals=excluded.goals, wearable_source=excluded.wearable_source, onboarded_at=COALESCE(profiles.onboarded_at, excluded.onboarded_at)",
        (c.viewer, body.birth_year, body.stage, json.dumps(body.focus_symptoms), json.dumps(sorted(set(body.goals))),
         "Fitbit (simulated)" if body.wearable else None, auth.iso(auth.now()) if body.finish else None))
    c.conn.commit()
    return get_profile(c)


HEALTH_SOURCES = {"apple_health": "Apple Health (simulated)", "fitbit": "Fitbit (simulated)"}


class HealthSourceIn(BaseModel):
    source: str | None = Field(default=None, pattern="^(apple_health|fitbit)$")    # None = disconnect


@app.post("/api/me/health-source")
def set_health_source(body: HealthSourceIn, c: Ctx = Depends(owner)):
    """Connect or disconnect a health data source from the account sheet. SIMULATED for the demo: it changes the label
    the app shows, not where the (synthetic) sleep, heart rate and steps rows come from. Past nights stay in the log."""
    c.conn.execute("INSERT INTO profiles(user_id, wearable_source) VALUES (?, ?) "
                   "ON CONFLICT(user_id) DO UPDATE SET wearable_source=excluded.wearable_source",
                   (c.viewer, HEALTH_SOURCES.get(body.source)))
    c.conn.commit()
    return get_profile(c)


@app.get("/api/me/export")
def export_my_data(c: Ctx = Depends(ctx)):
    """Everything stored about the signed-in person, as JSON (data portability). Password and token hashes excluded."""
    uid, conn = c.viewer, c.conn
    rows = lambda sql, *a: [dict(r) for r in conn.execute(sql, a)]  # noqa: E731
    return dict(
        exported_at=auth.iso(auth.now()), account=_me(conn, uid),
        profile=rows("SELECT * FROM profiles WHERE user_id=?", uid),
        consents=rows("SELECT kind, version, accepted_at FROM consents WHERE user_id=?", uid),
        log_entries=A.entries(conn, uid, dt.date(2000, 1, 1), today()),
        wearable_daily=rows("SELECT * FROM wearable_daily WHERE user_id=? ORDER BY summary_date", uid),
        sharing=_recipients(conn, uid),
        care_notes=rows("SELECT * FROM care_notes WHERE owner_id=?", uid),
        visit_reports=rows("SELECT id, appointment_date, period_start, period_end, created_at FROM visit_reports WHERE owner_id=?", uid),
        chat_messages=rows("SELECT role, content, created_at FROM chat_messages WHERE user_id=? ORDER BY id", uid),
        shared_with_me=rows("SELECT owner_id, mode, status, expires_at FROM share_recipients WHERE recipient_user_id=?", uid),
    )


class DeleteIn(BaseModel):
    password: str = Field(max_length=128)


@app.post("/api/me/delete")
def delete_account(body: DeleteIn, c: Ctx = Depends(ctx)):
    """Erase the account and everything in it (entries, shares she gave and got, notes, reports, chat, sessions).
    Needs the password again. The owner's audit log keeps 'a recipient deleted their account' without the name."""
    email = c.conn.execute("SELECT email FROM credentials WHERE user_id=?", (c.viewer,)).fetchone()[0]
    auth.check_password(c.conn, email, body.password)
    for r in c.conn.execute("SELECT owner_id FROM share_recipients WHERE recipient_user_id=?", (c.viewer,)).fetchall():
        audit(c.conn, r[0], None, "recipient.deleted_account")
    c.conn.execute("UPDATE audit_log SET actor_id=NULL WHERE actor_id=?", (c.viewer,))
    c.conn.execute("DELETE FROM users WHERE id=?", (c.viewer,))   # ON DELETE CASCADE removes the rest
    c.conn.commit()
    return {"deleted": True}


# ---------------------------------------------------------------- Home

class MoodIn(BaseModel):
    mood: str = Field(pattern="^(good|okay|difficult)$")


@app.get("/api/me/home")
def home(c: Ctx = Depends(owner)):
    t = str(today())
    e = A.entry(c.conn, c.viewer, t)
    start, end = A.window(30)
    return dict(
        name=c.first_name, today=t, today_entry=e, mood_today=e["mood"] if e else None,
        insight=writer.daily_insight(c.conn, c.viewer), tips=writer.daily_tips(c.conn, c.viewer), glance=A.glance(c.conn, c.viewer),
        logging=A.logging_stats(c.conn, c.viewer, start, end))


@app.post("/api/me/mood")
def set_mood(body: MoodIn, c: Ctx = Depends(owner)):
    t = str(today())
    c.conn.execute("INSERT INTO journal_entries(user_id, entry_date, mood) VALUES (?,?,?) "
                   "ON CONFLICT(user_id, entry_date) DO UPDATE SET mood=excluded.mood, updated_at=datetime('now')", (c.viewer, t, body.mood))
    c.conn.commit()
    return {"date": t, "mood": body.mood}


# ---------------------------------------------------------------- Journal

class SymptomIn(BaseModel):
    symptom_id: int
    severity: int = Field(ge=1, le=3)
    episodes: int | None = Field(default=None, ge=0, le=50)


class EntryIn(BaseModel):
    symptoms: list[SymptomIn] = []
    mood: str | None = Field(default=None, pattern="^(good|okay|difficult)$")
    sleep_quality: str | None = Field(default=None, pattern="^(restful|interrupted|poor)$")
    period_flow: str = Field(default="none", pattern="^(none|spotting|light|medium|heavy)$")
    triggers: list[str] = []
    note: str | None = Field(default=None, max_length=1000)


@app.get("/api/catalog")
def catalog(c: Ctx = Depends(owner)):
    order = ["Nervous system", "Others", "Mind and cognition", "Mood and sense of self", "Musculoskeletal system",
             "Menstrual cycle or genitourinary system", "Digestive system", "Skin and hair"]   # most-logged areas first
    syms = sorted(c.conn.execute("SELECT * FROM symptoms").fetchall(),
                  key=lambda s: (order.index(s["category"]) if s["category"] in order else 99, not s["is_common"], s["name"]))
    cats = {}
    for s in syms:
        cats.setdefault(s["category"], []).append(dict(id=s["id"], name=s["name"], short=A.short_name(s["name"]), common=bool(s["is_common"])))
    return dict(categories=[dict(name=k, symptoms=v) for k, v in cats.items()],
                triggers=[r[0] for r in c.conn.execute("SELECT name FROM triggers ORDER BY id")])


@app.get("/api/entries")
def list_entries(days: int = 30, c: Ctx = Depends(owner)):
    start, end = A.window(min(max(days, 1), 120))
    found = {e["date"]: e for e in A.entries(c.conn, c.viewer, start, end)}
    out = []
    for i in range((end - start).days + 1):
        day = str(end - dt.timedelta(days=i))
        out.append(found.get(day) or {"date": day, "missing": True})
    return out


@app.get("/api/entries/{date}")
def get_entry(date: dt.date, c: Ctx = Depends(owner)):
    e = A.entry(c.conn, c.viewer, date)
    if not e:
        raise HTTPException(404, "No entry for this day")
    return e


@app.put("/api/entries/{date}")
def save_entry(date: dt.date, body: EntryIn, c: Ctx = Depends(owner)):
    if date > today():
        raise HTTPException(400, "Can't log a future day")
    conn = c.conn
    conn.execute(
        "INSERT INTO journal_entries(user_id, entry_date, mood, sleep_quality, period_flow, note) VALUES (?,?,?,?,?,?) "
        "ON CONFLICT(user_id, entry_date) DO UPDATE SET mood=excluded.mood, sleep_quality=excluded.sleep_quality, "
        "period_flow=excluded.period_flow, note=excluded.note, updated_at=datetime('now')",
        (c.viewer, str(date), body.mood, body.sleep_quality, body.period_flow, (body.note or "").strip() or None))
    eid = conn.execute("SELECT id FROM journal_entries WHERE user_id=? AND entry_date=?", (c.viewer, str(date))).fetchone()[0]
    conn.execute("DELETE FROM entry_symptoms WHERE entry_id=?", (eid,))
    conn.execute("DELETE FROM entry_triggers WHERE entry_id=?", (eid,))
    valid = {r[0] for r in conn.execute("SELECT id FROM symptoms")}
    for s in body.symptoms:
        if s.symptom_id not in valid:
            raise HTTPException(400, f"Unknown symptom {s.symptom_id}")
        conn.execute("INSERT INTO entry_symptoms VALUES (?,?,?,?)", (eid, s.symptom_id, s.severity, s.episodes))
    for name in set(body.triggers):
        row = conn.execute("SELECT id FROM triggers WHERE name=?", (name,)).fetchone()
        if row:
            conn.execute("INSERT INTO entry_triggers VALUES (?,?)", (eid, row[0]))
    conn.commit()
    e = A.entry(conn, c.viewer, date)
    flags = safety.entry_red_flags(e)
    return dict(entry=e, red_flags=[dict(id=f["id"], name=f["name"]) for f in flags],
                escalation=safety.escalation(flags))


@app.delete("/api/entries/{date}")
def delete_entry(date: dt.date, c: Ctx = Depends(owner)):
    c.conn.execute("DELETE FROM journal_entries WHERE user_id=? AND entry_date=?", (c.viewer, str(date)))
    c.conn.commit()
    return {"deleted": str(date)}


# ---------------------------------------------------------------- Insights

@app.get("/api/insights/calendar")
def insights_calendar(month: str | None = None, c: Ctx = Depends(owner)):
    y, m = (int(x) for x in (month or today().strftime("%Y-%m")).split("-"))
    return A.calendar_month(c.conn, c.viewer, y, m)


@app.get("/api/insights/summary")
def insights_summary(days: int = 30, c: Ctx = Depends(owner)):
    return A.insights(c.conn, c.viewer, min(max(days, 7), 90))


# ---------------------------------------------------------------- Chat

class ChatIn(BaseModel):
    message: str = Field("", max_length=2000)


@app.get("/api/chat/history")
def chat_history(c: Ctx = Depends(owner)):
    """Earlier conversations (including the synthetic demo history) for the chat sheet."""
    return writer.chat_history(c.conn, c.viewer)


@app.get("/api/chat/suggestions")
def chat_suggestions(c: Ctx = Depends(owner)):
    """Three starter questions based on her own logs."""
    return writer.chat_suggestions(c.conn, c.viewer)


@app.post("/api/chat")
def chat(body: ChatIn, c: Ctx = Depends(owner)):
    return writer.chat(c.conn, body.message, c.viewer)


# ---------------------------------------------------------------- Share (owner's side)

class InviteIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    relationship: str = Field(min_length=1, max_length=30)
    email: str = Field(min_length=3, max_length=254)
    mode: str = Field(default="live", pattern="^live$")      # family sharing only (no clinician accounts)
    categories: list[str] = []
    access_days: int | None = Field(default=None, ge=1, le=365)   # None = until she stops it


class RecipientPatch(BaseModel):
    status: str | None = Field(default=None, pattern="^(active|paused|stopped)$")
    categories: dict[str, bool] | None = None
    summary_schedule: str | None = Field(default=None, max_length=30)
    expires_at: dt.date | None = None                 # last day of access (inclusive)
    clear_expiry: bool = False


INVITE_DAYS = 7


def _recipients(conn, owner_id):
    rows = conn.execute("SELECT sr.*, u.display_name, u.relationship FROM share_recipients sr JOIN users u ON u.id = sr.recipient_user_id "
                        "WHERE sr.owner_id=? ORDER BY sr.id", (owner_id,)).fetchall()
    out = []
    for r in rows:
        allowed = {p[0] for p in conn.execute("SELECT category FROM share_permissions WHERE recipient_id=? AND allowed=1", (r["id"],))}
        last = conn.execute("SELECT MAX(accessed_at) FROM access_log WHERE recipient_id=?", (r["id"],)).fetchone()[0]
        reports = conn.execute("SELECT COUNT(*) FROM visit_reports WHERE shared_with=?", (r["id"],)).fetchone()[0]
        out.append(dict(id=r["id"], user_id=r["recipient_user_id"], name=r["display_name"], relationship=r["relationship"],
                        mode=r["mode"], status=permissions.effective_status(r), summary_schedule=r["summary_schedule"],
                        expires_at=r["expires_at"], since=r["created_at"],
                        categories={k: k in allowed for k in permissions.CATEGORIES}, last_viewed=last, reports_shared=reports))
    return out


def _mask(email):
    name, _, domain = email.partition("@")
    return f"{name[:1]}{'*' * max(len(name) - 1, 2)}@{domain}"


def _invite_by_token(conn, token):
    return conn.execute("SELECT * FROM invites WHERE token_hash=?", (auth.token_hash(token or ""),)).fetchone()


def _invite_status(inv):
    if inv is None:
        return "invalid"
    if inv["revoked_at"]:
        return "revoked"
    if inv["accepted_at"]:
        return "accepted"
    if inv["expires_at"] <= auth.iso(auth.now()):
        return "expired"
    return "pending"


def _invite_out(inv):
    return dict(id=inv["id"], name=inv["recipient_name"], relationship=inv["relationship"], email=inv["email"], mode=inv["mode"],
                categories=json.loads(inv["categories"]), access_days=inv["access_days"], created_at=inv["created_at"],
                expires_at=inv["expires_at"], status=_invite_status(inv))


def _accept_invite(conn, inv, uid):
    """Turn a pending invite into a grant for account `uid`. Re-inviting someone who was stopped re-activates the
    same share row with ONLY the newly granted categories."""
    if uid == inv["owner_id"]:
        raise HTTPException(400, "You can't accept your own invite.")
    cats = [k for k in json.loads(inv["categories"]) if k in permissions.CATEGORIES]
    expires = auth.iso(auth.now() + dt.timedelta(days=inv["access_days"])) if inv["access_days"] else None
    row = permissions.share_row(conn, inv["owner_id"], uid)
    if row is not None and row["status"] != "stopped":
        raise HTTPException(409, "You already have access. The owner can change what you see.")
    if row is None:
        rid = conn.execute("INSERT INTO share_recipients(owner_id, recipient_user_id, mode, expires_at, invite_id) VALUES (?,?,?,?,?)",
                           (inv["owner_id"], uid, inv["mode"], expires, inv["id"])).lastrowid
    else:
        rid = row["id"]
        conn.execute("UPDATE share_recipients SET status='active', mode=?, expires_at=?, invite_id=? WHERE id=?", (inv["mode"], expires, inv["id"], rid))
        conn.execute("DELETE FROM share_permissions WHERE recipient_id=?", (rid,))
    for cat in cats:
        conn.execute("INSERT INTO share_permissions VALUES (?,?,1)", (rid, cat))
    conn.execute("UPDATE invites SET accepted_by=?, accepted_at=? WHERE id=?", (uid, auth.iso(auth.now()), inv["id"]))
    auth.record_consents(conn, uid, ["recipient_privacy"])
    audit(conn, inv["owner_id"], uid, "invite.accepted", recipient_id=rid, mode=inv["mode"], categories=cats, expires_at=expires)
    return rid


@app.get("/api/share/recipients")
def share_recipients(c: Ctx = Depends(owner)):
    invites = c.conn.execute("SELECT * FROM invites WHERE owner_id=? AND accepted_at IS NULL AND revoked_at IS NULL ORDER BY id DESC",
                             (c.viewer,)).fetchall()
    return dict(recipients=_recipients(c.conn, c.viewer), invites=[_invite_out(i) for i in invites],
                categories=[dict(key=k, label=permissions.LABELS[k]) for k in permissions.CATEGORIES])


@app.post("/api/share/invites")
def create_invite(body: InviteIn, c: Ctx = Depends(owner)):
    """Create an invite. The token is returned ONCE (to build the link); only its hash is stored."""
    email = auth.normalise_email(body.email)
    if not auth.EMAIL_RE.match(email):
        raise HTTPException(400, "Enter a valid email address.")
    mine = c.conn.execute("SELECT email FROM credentials WHERE user_id=?", (c.viewer,)).fetchone()
    if mine and mine[0].lower() == email:
        raise HTTPException(400, "That's your own email.")
    bad = set(body.categories) - set(permissions.CATEGORIES)
    if bad:
        raise HTTPException(400, f"Unknown category {sorted(bad)[0]}")
    cats = sorted(set(body.categories))
    token = auth.new_token()
    iid = c.conn.execute(
        "INSERT INTO invites(owner_id, token_hash, recipient_name, relationship, email, mode, categories, access_days, expires_at) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (c.viewer, auth.token_hash(token), body.name.strip(), body.relationship.strip(), email, body.mode, json.dumps(cats),
         body.access_days, auth.iso(auth.now() + dt.timedelta(days=INVITE_DAYS)))).lastrowid
    audit(c.conn, c.viewer, c.viewer, "invite.created", invite_id=iid, name=body.name.strip(), email=email, mode=body.mode,
          categories=cats, access_days=body.access_days)
    inv = c.conn.execute("SELECT * FROM invites WHERE id=?", (iid,)).fetchone()
    return dict(invite=_invite_out(inv), token=token, path=f"/app/#/invite/{token}")


@app.delete("/api/share/invites/{iid}")
def revoke_invite(iid: int, c: Ctx = Depends(owner)):
    inv = c.conn.execute("SELECT * FROM invites WHERE id=? AND owner_id=?", (iid, c.viewer)).fetchone()
    if not inv:
        raise HTTPException(404, "Not found")
    if _invite_status(inv) == "pending":
        c.conn.execute("UPDATE invites SET revoked_at=? WHERE id=?", (auth.iso(auth.now()), iid))
        audit(c.conn, c.viewer, c.viewer, "invite.revoked", invite_id=iid, name=inv["recipient_name"])
    return _invite_out(c.conn.execute("SELECT * FROM invites WHERE id=?", (iid,)).fetchone())


@app.patch("/api/share/recipients/{rid}")
def update_recipient(rid: int, body: RecipientPatch, c: Ctx = Depends(owner)):
    conn = c.conn
    row = conn.execute("SELECT sr.*, u.display_name FROM share_recipients sr JOIN users u ON u.id=sr.recipient_user_id "
                       "WHERE sr.id=? AND sr.owner_id=?", (rid, c.viewer)).fetchone()
    if not row:
        raise HTTPException(404, "Not found")
    changes = {}
    if body.status and body.status != row["status"]:
        conn.execute("UPDATE share_recipients SET status=? WHERE id=?", (body.status, rid))
        changes["status"] = [row["status"], body.status]
    if body.summary_schedule:
        conn.execute("UPDATE share_recipients SET summary_schedule=? WHERE id=?", (body.summary_schedule, rid))
    if body.expires_at or body.clear_expiry:
        new = None if body.clear_expiry else auth.iso(dt.datetime.combine(body.expires_at + dt.timedelta(days=1), dt.time()))
        conn.execute("UPDATE share_recipients SET expires_at=? WHERE id=?", (new, rid))
        changes["expires_at"] = [row["expires_at"], new]
    before = {p[0] for p in conn.execute("SELECT category FROM share_permissions WHERE recipient_id=? AND allowed=1", (rid,))}
    for cat, on in (body.categories or {}).items():
        if cat not in permissions.CATEGORIES:
            raise HTTPException(400, f"Unknown category {cat}")
        conn.execute("INSERT INTO share_permissions VALUES (?,?,?) ON CONFLICT(recipient_id, category) DO UPDATE SET allowed=excluded.allowed",
                     (rid, cat, int(on)))
    after = {p[0] for p in conn.execute("SELECT category FROM share_permissions WHERE recipient_id=? AND allowed=1", (rid,))}
    if before != after:
        changes["granted"], changes["removed"] = sorted(after - before), sorted(before - after)
    conn.commit()
    if changes:
        audit(conn, c.viewer, c.viewer, "share.updated", recipient_id=rid, name=row["display_name"], **changes)
    return next(r for r in _recipients(conn, c.viewer) if r["id"] == rid)


@app.get("/api/share/recipients/{rid}/preview")
def preview_recipient(rid: int, c: Ctx = Depends(owner)):
    """What this person would see right now (used in the owner's settings screen)."""
    row = c.conn.execute("SELECT * FROM share_recipients WHERE id=? AND owner_id=?", (rid, c.viewer)).fetchone()
    if not row:
        raise HTTPException(404, "Not found")
    u = c.conn.execute("SELECT * FROM users WHERE id=?", (row["recipient_user_id"],)).fetchone()
    allowed = permissions.allowed_categories(c.conn, c.viewer, u["id"])
    out = writer.weekly_summary(c.conn, c.viewer, allowed, u["display_name"], u["relationship"])
    out["care_tips"] = writer.care_tips(c.conn, c.viewer, allowed, u["relationship"]) if allowed else None
    return out


ACTION_TEXT = {
    "invite.created": "Invite created", "invite.revoked": "Invite cancelled", "invite.accepted": "Accepted your invite",
    "share.updated": "Sharing changed", "access.denied": "Tried to open your data and was refused",
    "report.shared": "Visit report shared", "recipient.deleted_account": "A person you shared with deleted their account",
}


@app.get("/api/share/activity")
def share_activity(limit: int = 60, rid: int | None = None, c: Ctx = Depends(owner)):
    """Audit trail for the owner: every view of her data (access_log) and every change to who can see what (audit_log)."""
    limit = min(max(limit, 1), 200)
    names = {r["id"]: r["display_name"] for r in c.conn.execute(
        "SELECT sr.id, u.display_name FROM share_recipients sr JOIN users u ON u.id=sr.recipient_user_id WHERE sr.owner_id=?", (c.viewer,))}
    out = []
    for r in c.conn.execute("SELECT al.* FROM access_log al JOIN share_recipients sr ON sr.id=al.recipient_id WHERE sr.owner_id=? "
                            + ("AND al.recipient_id=? " if rid else "") + "ORDER BY al.id DESC LIMIT ?",
                            (c.viewer, rid, limit) if rid else (c.viewer, limit)):
        cats = json.loads(r["categories"])
        out.append(dict(at=r["accessed_at"], kind="view", who=names.get(r["recipient_id"]), recipient_id=r["recipient_id"],
                        text=f"Viewed {r['view'].replace('_', ' ')}", categories=[permissions.LABELS.get(k, k) for k in cats]))
    for r in c.conn.execute("SELECT a.*, u.display_name FROM audit_log a LEFT JOIN users u ON u.id=a.actor_id WHERE a.owner_id=? "
                            "ORDER BY a.id DESC LIMIT ?", (c.viewer, limit)):
        d = json.loads(r["detail"])
        if rid and d.get("recipient_id") != rid:
            continue
        who = "You" if r["actor_id"] == c.viewer else (r["display_name"] or "Someone")
        out.append(dict(at=r["at"], kind=r["action"], who=who, recipient_id=d.get("recipient_id"),
                        text=ACTION_TEXT.get(r["action"], r["action"]), detail=d))
    out.sort(key=lambda e: e["at"], reverse=True)
    return out[:limit]


class NoteIn(BaseModel):
    recipient_name: str = Field(min_length=1, max_length=60)
    relationship: str | None = Field(default=None, max_length=30)
    items: list[str] = []
    goal: str = "understanding"
    tone: str = "warm"
    variant: int = 0


class NoteSave(BaseModel):
    recipient_name: str
    relationship: str | None = None
    goal: str
    tone: str
    included: list[str]
    excluded: list[str]
    body: str = Field(min_length=1, max_length=5000)


@app.get("/api/share/note-items")
def note_items(c: Ctx = Depends(owner)):
    return [dict(key=i["key"], label=i["label"], fact=i["fact"], available=bool(i["sentence"])) for i in writer.note_items(c.conn, c.viewer)]


@app.post("/api/share/care-notes/draft")
def draft_note(body: NoteIn, c: Ctx = Depends(owner)):
    return writer.care_note(c.conn, body.recipient_name, body.relationship, set(body.items), body.goal, body.tone, body.variant, c.viewer)


@app.post("/api/share/care-notes")
def save_note(body: NoteSave, c: Ctx = Depends(owner)):
    nid = c.conn.execute(
        "INSERT INTO care_notes(owner_id, recipient_name, relationship, goal, tone, included, excluded, body) VALUES (?,?,?,?,?,?,?,?)",
        (c.viewer, body.recipient_name, body.relationship, body.goal, body.tone, json.dumps(body.included), json.dumps(body.excluded), body.body)).lastrowid
    c.conn.commit()
    return {"id": nid}


@app.get("/api/share/care-notes")
def list_notes(c: Ctx = Depends(owner)):
    rows = c.conn.execute("SELECT * FROM care_notes WHERE owner_id=? ORDER BY id DESC", (c.viewer,)).fetchall()
    return [dict(id=r["id"], recipient_name=r["recipient_name"], goal=r["goal"], tone=r["tone"], body=r["body"],
                 included=json.loads(r["included"]), created_at=r["created_at"]) for r in rows]


@app.get("/api/share/visit-prep")
def visit_prep(days: int = 30, appointment: str | None = None, c: Ctx = Depends(owner)):
    return writer.visit_prep(c.conn, min(max(days, 7), 90), appointment, c.viewer)


# ---------------------------------------------------------------- invites (the invitee's side)

@app.get("/api/invites/{token}")
def invite_preview(token: str, c: Ctx = Depends(sandbox)):
    """What an invite link grants, shown before the invitee signs up or signs in. Needs the secret token."""
    inv = _invite_by_token(c.conn, token)
    status = _invite_status(inv)
    if status == "invalid":
        raise HTTPException(404, "This invite link isn't valid.")
    owner_name = c.conn.execute("SELECT display_name FROM users WHERE id=?", (inv["owner_id"],)).fetchone()[0]
    return dict(status=status, owner_name=owner_name, name=inv["recipient_name"], relationship=inv["relationship"],
                email_hint=_mask(inv["email"]), mode=inv["mode"], expires_at=inv["expires_at"], access_days=inv["access_days"],
                categories=[permissions.LABELS[k] for k in permissions.CATEGORIES if k in json.loads(inv["categories"])])


@app.post("/api/invites/{token}/accept")
def accept_invite(token: str, c: Ctx = Depends(ctx)):
    """Accept as the signed-in account. The account's email must match the email the owner typed, so a forwarded
    or leaked link is useless to anyone else."""
    inv = _invite_by_token(c.conn, token)
    status = _invite_status(inv)
    if status != "pending":
        raise HTTPException(404 if status == "invalid" else 409, f"This invite link is {status if status != 'invalid' else 'not valid'}.")
    email = c.conn.execute("SELECT email FROM credentials WHERE user_id=?", (c.viewer,)).fetchone()[0]
    if auth.normalise_email(email) != auth.normalise_email(inv["email"]):
        audit(c.conn, inv["owner_id"], c.viewer, "access.denied", reason="invite email mismatch", invite_id=inv["id"])
        raise HTTPException(403, f"This invite was sent to {_mask(inv['email'])}. Sign in with that email to accept it.")
    _accept_invite(c.conn, inv, c.viewer)
    c.conn.commit()
    return dict(accepted=True, owner_id=inv["owner_id"])


# ---------------------------------------------------------------- Shared with you (recipient side)

def _owner_name(conn, uid):
    row = conn.execute("SELECT display_name FROM users WHERE id=?", (uid,)).fetchone()
    return row[0] if row else None


@app.get("/api/shared")
def shared_with_me(c: Ctx = Depends(recipient)):
    me = c.user
    people = []
    for row in c.conn.execute("SELECT * FROM share_recipients WHERE recipient_user_id=? AND status!='stopped' ORDER BY id", (c.viewer,)).fetchall():
        oid = row["owner_id"]
        status = permissions.effective_status(row)
        allowed = permissions.allowed_categories(c.conn, oid, c.viewer)
        latest = c.conn.execute("SELECT MAX(entry_date) FROM journal_entries WHERE user_id=?", (oid,)).fetchone()[0]
        sync = A.glance(c.conn, oid)["last_synced"] if allowed & {"sleep", "heart_rate", "steps"} else None
        reports = c.conn.execute("SELECT COUNT(*) FROM visit_reports WHERE shared_with=?", (row["id"],)).fetchone()[0]
        people.append(dict(owner_id=oid, name=_owner_name(c.conn, oid), relationship_to_you=_rel_to_viewer(me["relationship"]),
                           mode=row["mode"], status=status, expires_at=row["expires_at"],
                           categories=[permissions.LABELS[k] for k in permissions.CATEGORIES if k in allowed],
                           last_entry=latest if allowed else None, last_synced=sync, reports=reports if status == "active" else 0,
                           summary_schedule=row["summary_schedule"]))
    return dict(viewer=dict(id=me["id"], name=me["display_name"], relationship=me["relationship"]), people=people)


def _rel_to_viewer(rel):
    return {"Husband": "Wife", "Daughter": "Mom", "Clinician": "Patient"}.get(rel, "Shares with you")


def _require_share(c, owner_id):
    """The share row for (owner, signed-in viewer), or 404. Refusals are audited for the owner."""
    row = permissions.share_row(c.conn, owner_id, c.viewer)
    if row is None or row["status"] == "stopped":
        if _owner_name(c.conn, owner_id) and owner_id != c.viewer:
            audit(c.conn, owner_id, c.viewer, "access.denied", reason="no active share")
        raise HTTPException(404, "This person isn't sharing with you.")
    return row


def _require_live(c, owner_id):
    row = _require_share(c, owner_id)
    status = permissions.effective_status(row)
    allowed = permissions.allowed_categories(c.conn, owner_id, c.viewer)
    if status != "active" or not allowed:
        if status == "expired":
            audit(c.conn, owner_id, c.viewer, "access.denied", recipient_id=row["id"], reason="access expired")
        raise HTTPException(403, "Access has ended." if status == "expired" else "Nothing is shared with you right now.")
    return row, allowed


@app.get("/api/shared/{owner_id}/summary")
def shared_summary(owner_id: str, c: Ctx = Depends(recipient)):
    row = _require_share(c, owner_id)
    status = permissions.effective_status(row)
    allowed = permissions.allowed_categories(c.conn, owner_id, c.viewer)
    summary = tips = None
    if status == "active":
        permissions.log_access(c.conn, owner_id, c.viewer, "weekly_summary", allowed)
        summary = writer.weekly_summary(c.conn, owner_id, allowed, c.user["display_name"], c.user["relationship"])
        tips = writer.care_tips(c.conn, owner_id, allowed, c.user["relationship"]) if allowed else None
    return dict(status=status, mode=row["mode"], allowed=sorted(allowed), owner_name=_owner_name(c.conn, owner_id),
                expires_at=row["expires_at"], allowed_labels=[permissions.LABELS[k] for k in permissions.CATEGORIES if k in allowed],
                summary=summary, care_tips=tips)


@app.get("/api/shared/{owner_id}/calendar")
def shared_calendar(owner_id: str, month: str | None = None, c: Ctx = Depends(recipient)):
    _, allowed = _require_live(c, owner_id)
    y, m = (int(x) for x in (month or today().strftime("%Y-%m")).split("-"))
    cal = A.calendar_month(c.conn, owner_id, y, m)
    permissions.log_access(c.conn, owner_id, c.viewer, "calendar", allowed)
    days = [permissions.filter_day(d, allowed) for d in cal["days"]]
    return dict(year=y, month=m, first_weekday=cal["first_weekday"], days=days, allowed=sorted(allowed),
                days_with_data=sum(1 for d in days if d["has_data"] and not d["future"]), days_elapsed=cal["days_elapsed"])


@app.get("/api/shared/{owner_id}/day/{date}")
def shared_day(owner_id: str, date: dt.date, c: Ctx = Depends(recipient)):
    _, allowed = _require_live(c, owner_id)
    e = A.entry(c.conn, owner_id, date)
    w = A.wearable(c.conn, owner_id, date, date).get(str(date))
    permissions.log_access(c.conn, owner_id, c.viewer, "day", allowed)
    out = permissions.filter_entry(e, allowed) if e else {"date": str(date), "missing": True}
    if w:
        if "sleep" in allowed:
            out["sleep_minutes"] = w["sleep_minutes"]
        if "heart_rate" in allowed:
            out["resting_hr"] = w["resting_hr"]
        if "steps" in allowed:
            out["steps"] = w["steps"]
    return out


# ---------------------------------------------------------------- serve the built frontend (optional)

mimetypes.add_type("application/manifest+json", ".webmanifest")
DIST = pathlib.Path(__file__).resolve().parents[2] / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = DIST / path
        return FileResponse(f if path and f.is_file() else DIST / "index.html")
