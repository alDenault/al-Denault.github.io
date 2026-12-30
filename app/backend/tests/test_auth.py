"""Accounts, sessions, invites and the grant pipeline: only the invited person, signed in, sees only what was granted,
only while the grant is active and unexpired; every view and every refusal is logged for the owner."""
import json
import sqlite3

import pytest

import test_api  # noqa: F401  (sets the demo env vars before the app is imported)
from menoease_api import db
from test_api import H, as_, client, login, mark_id  # noqa: F401

PW = "correct horse battery"
CONSENT = dict(agree_terms=True, agree_health_data=True, agree_not_medical_advice=True)


def sb(h):
    return {"X-Demo-Session": h["X-Demo-Session"]}


def bearer(h, token):
    return dict(sb(h), Authorization=f"Bearer {token}")


def signup(h, email, name="Test", password=PW, **extra):
    return client.post("/api/auth/signup", headers=sb(h), json=dict(dict(name=name, email=email, password=password, **CONSENT), **extra))


def raw(h):
    conn = sqlite3.connect(db._path(h["X-Demo-Session"]))
    conn.row_factory = sqlite3.Row
    return conn


# ---------------------------------------------------------------- who you are comes only from the session token

OWNER_PATHS = ["/api/me/home", "/api/entries", "/api/insights/summary", "/api/share/recipients", "/api/share/activity", "/api/me/profile"]
SHARED_PATHS = ["/api/shared", "/api/shared/u_diane/summary", "/api/shared/u_diane/calendar"]


@pytest.mark.parametrize("path", OWNER_PATHS + SHARED_PATHS)
def test_every_data_endpoint_needs_a_session(H, path):
    assert client.get(path, headers=sb(H)).status_code == 401
    assert client.get(path, headers=dict(sb(H), **{"X-Demo-User": "u_diane"})).status_code == 401   # the old header means nothing
    assert client.get(path, headers=bearer(H, "forged-token")).status_code == 401


def test_old_viewer_header_cannot_impersonate(H):
    mark = dict(as_(H, "u_mark"), **{"X-Demo-User": "u_diane"})
    assert client.get("/api/me/home", headers=mark).status_code == 403
    assert client.get("/api/auth/me", headers=mark).json()["id"] == "u_mark"


def test_unknown_sandbox_is_410():
    assert client.post("/api/auth/login", headers={"X-Demo-Session": "0" * 32}, json={"email": "a@b.co", "password": "x"}).status_code == 410


def test_security_headers(H):
    r = client.get("/api/me/home", headers=H)
    assert r.headers["cache-control"] == "no-store" and r.headers["x-frame-options"] == "DENY"
    assert r.headers["referrer-policy"] == "no-referrer" and "frame-ancestors 'none'" in r.headers["content-security-policy"]


# ---------------------------------------------------------------- sign-up, sign-in, sign-out

def test_signup_validates_and_stores_only_hashes(H):
    assert signup(H, "not-an-email").status_code == 400
    assert signup(H, "a@example.com", password="short").status_code == 400
    assert signup(H, "a@example.com", password="password1").status_code == 400
    assert client.post("/api/auth/signup", headers=sb(H), json=dict(name="A", email="a@example.com", password=PW)).status_code == 400  # no consent
    r = signup(H, "A@Example.com", name="Ana")
    assert r.status_code == 200 and r.json()["user"]["onboarded"] is False and r.json()["user"]["role"] == "primary"
    assert signup(H, "a@example.com").status_code == 409                     # emails are case-insensitive and unique
    conn = raw(H)
    cred = conn.execute("SELECT * FROM credentials WHERE email='a@example.com'").fetchone()
    assert cred["password_hash"].startswith("scrypt$") and PW not in cred["password_hash"]
    tok = r.json()["token"]
    assert conn.execute("SELECT COUNT(*) FROM auth_sessions WHERE token_hash=?", (tok,)).fetchone()[0] == 0   # token not stored raw
    kinds = {x[0] for x in conn.execute("SELECT kind FROM consents WHERE user_id=?", (cred["user_id"],))}
    assert kinds == {"terms", "health_data", "not_medical_advice"}


def test_login_errors_are_generic_and_lock_after_five(H):
    signup(H, "b@example.com")
    unknown = client.post("/api/auth/login", headers=sb(H), json={"email": "nobody@example.com", "password": PW})
    wrong = client.post("/api/auth/login", headers=sb(H), json={"email": "b@example.com", "password": "nope nope nope"})
    assert unknown.status_code == wrong.status_code == 401 and unknown.json() == wrong.json()
    for _ in range(4):
        client.post("/api/auth/login", headers=sb(H), json={"email": "b@example.com", "password": "nope nope nope"})
    locked = client.post("/api/auth/login", headers=sb(H), json={"email": "b@example.com", "password": PW})
    assert locked.status_code == 429                                          # even the right password waits out the lock


def test_logout_revokes_the_token(H):
    tok = signup(H, "c@example.com").json()["token"]
    assert client.get("/api/auth/me", headers=bearer(H, tok)).status_code == 200
    client.post("/api/auth/logout", headers=bearer(H, tok))
    assert client.get("/api/auth/me", headers=bearer(H, tok)).status_code == 401
    assert client.post("/api/auth/login", headers=sb(H), json={"email": "c@example.com", "password": PW}).status_code == 200


def test_demo_login_only_for_synthetic_personas(H):
    uid = client.get("/api/auth/me", headers=bearer(H, signup(H, "d@example.com").json()["token"])).json()["id"]
    assert client.post("/api/demo/login", headers=sb(H), json={"user_id": uid}).status_code == 404
    assert all(u["id"].startswith("u_") and u["email"].endswith("@demo.menoease.app")
               for u in client.get("/api/demo/users", headers=sb(H)).json())


# ---------------------------------------------------------------- onboarding and a brand-new, empty account

def test_onboarding_then_empty_account_works(H):
    h = bearer(H, signup(H, "new@example.com", name="Rita Gomez").json()["token"])
    r = client.put("/api/me/profile", headers=h, json={"birth_year": 1976, "stage": "perimenopause", "focus_symptoms": [43, 44],
                                                       "goals": ["understand_patterns", "share_family"], "wearable": False})
    assert r.status_code == 200 and r.json()["onboarded"]
    assert client.get("/api/auth/me", headers=h).json()["onboarded"]
    assert client.put("/api/me/profile", headers=h, json={"goals": ["hack"]}).status_code == 400
    home = client.get("/api/me/home", headers=h).json()
    assert home["name"] == "Rita" and home["today_entry"] is None
    for path in ["/api/entries", "/api/insights/summary", "/api/insights/calendar", "/api/share/visit-prep", "/api/share/note-items",
                 "/api/share/recipients", "/api/share/activity", "/api/catalog"]:
        assert client.get(path, headers=h).status_code == 200, path
    assert client.post("/api/chat", headers=h, json={"message": "How did I sleep?"}).status_code == 200
    # her own data is hers alone: Diane's numbers never leak into her account
    assert client.get("/api/entries?days=30", headers=h).json()[1].get("missing")
    assert client.put("/api/entries/2026-12-11", headers=h, json={"mood": "good"}).status_code == 200
    assert client.get("/api/me/home", headers=H).json()["today_entry"] is None


def test_new_account_cannot_read_diane_and_refusal_is_audited(H):
    h = bearer(H, signup(H, "snoop@example.com", name="Snoop").json()["token"])
    for path in ["/api/shared/u_diane/summary", "/api/shared/u_diane/calendar", "/api/shared/u_diane/day/2026-12-08"]:
        assert client.get(path, headers=h).status_code == 404
    assert client.get("/api/shared", headers=h).json()["people"] == []
    acts = client.get("/api/share/activity", headers=H).json()
    assert any(a["kind"] == "access.denied" and a["who"] == "Snoop" for a in acts)


def test_no_cross_account_writes(H):
    h = bearer(H, signup(H, "other@example.com").json()["token"])
    rid = mark_id(H)
    assert client.patch(f"/api/share/recipients/{rid}", headers=h, json={"categories": {"notes": True}}).status_code == 404
    assert client.patch(f"/api/share/recipients/{rid}", headers=as_(H, "u_mark"), json={"categories": {"notes": True}}).status_code == 403
    assert client.get(f"/api/share/recipients/{rid}/preview", headers=h).status_code == 404


# ---------------------------------------------------------------- invites

def invite(h, email="alex@example.com", cats=("mood",), **extra):
    r = client.post("/api/share/invites", headers=h, json=dict(dict(name="Alex", relationship="Friend", email=email, categories=list(cats)), **extra))
    assert r.status_code == 200, r.text
    return r.json()


def test_invite_token_is_shown_once_and_stored_hashed(H):
    inv = invite(H)
    assert inv["path"].endswith(inv["token"]) and inv["invite"]["status"] == "pending"
    assert raw(H).execute("SELECT COUNT(*) FROM invites WHERE token_hash=?", (inv["token"],)).fetchone()[0] == 0
    p = client.get(f"/api/invites/{inv['token']}", headers=sb(H)).json()
    assert p["owner_name"] == "Diane Morales" and p["categories"] == ["Mood"] and p["email_hint"].startswith("a*") and "alex" not in p["email_hint"]
    assert client.get("/api/invites/guessed-token", headers=sb(H)).status_code == 404
    assert client.post("/api/share/invites", headers=H, json=dict(name="X", relationship="F", email="x@example.com", categories=["dna"])).status_code == 400


def test_invite_only_for_the_named_email(H):
    tok = invite(H)["token"]
    assert signup(H, "eve@example.com", invite_token=tok).status_code == 400            # sign up with the link but another email
    eve = bearer(H, signup(H, "eve@example.com", name="Eve").json()["token"])
    assert client.post(f"/api/invites/{tok}/accept", headers=eve).status_code == 403     # signed in as someone else
    assert client.get("/api/shared/u_diane/summary", headers=eve).status_code == 404
    acts = client.get("/api/share/activity", headers=H).json()
    assert any(a["kind"] == "access.denied" and a["detail"].get("reason") == "invite email mismatch" for a in acts)


def test_invitee_signs_up_and_sees_only_granted(H):
    tok = invite(H, cats=["mood", "sleep"], access_days=30)["token"]
    r = signup(H, "alex@example.com", name="Alex Kim", invite_token=tok, agree_health_data=False)
    assert r.status_code == 200 and r.json()["user"]["role"] == "recipient"
    h = bearer(H, r.json()["token"])
    s = client.get("/api/shared", headers=h).json()["people"]
    assert [p["owner_id"] for p in s] == ["u_diane"] and s[0]["categories"] == ["Sleep", "Mood"] and s[0]["expires_at"]
    for d in client.get("/api/shared/u_diane/calendar?month=2026-12", headers=h).json()["days"]:
        assert not ({"intensity", "period_flow", "resting_hr", "steps"} & set(d))
    day = client.get("/api/shared/u_diane/day/2026-12-08", headers=h).json()
    assert set(day) <= {"date", "mood", "sleep_quality", "sleep_minutes", "missing"}
    assert client.get("/api/me/home", headers=h).status_code == 403                      # recipients have no owner endpoints
    # single use
    assert signup(H, "alex2@example.com", invite_token=tok).status_code == 400
    assert client.post(f"/api/invites/{tok}/accept", headers=h).status_code == 409
    kinds = {x[0] for x in raw(H).execute("SELECT kind FROM consents c JOIN credentials cr ON cr.user_id=c.user_id WHERE cr.email='alex@example.com'")}
    assert "recipient_privacy" in kinds and "health_data" not in kinds


def test_existing_account_accepts_after_signing_in(H):
    h = bearer(H, signup(H, "sam@example.com", name="Sam").json()["token"])
    tok = invite(H, email="sam@example.com", cats=["symptoms"])["token"]
    assert client.post(f"/api/invites/{tok}/accept", headers=h).json()["accepted"]
    assert client.get("/api/shared/u_diane/summary", headers=h).json()["allowed"] == ["symptoms"]


def test_revoked_and_expired_invites(H):
    inv = invite(H)
    client.delete(f"/api/share/invites/{inv['invite']['id']}", headers=H)
    assert client.get(f"/api/invites/{inv['token']}", headers=sb(H)).json()["status"] == "revoked"
    assert signup(H, "alex@example.com", invite_token=inv["token"]).status_code == 400
    inv2 = invite(H)
    raw_conn = raw(H)
    raw_conn.execute("UPDATE invites SET expires_at='2000-01-01 00:00:00' WHERE id=?", (inv2["invite"]["id"],))
    raw_conn.commit()
    assert client.get(f"/api/invites/{inv2['token']}", headers=sb(H)).json()["status"] == "expired"


def test_access_expiry_and_revocation(H):
    h, rid = as_(H, "u_mark"), mark_id(H)
    client.patch(f"/api/share/recipients/{rid}", headers=H, json={"expires_at": "2000-01-01"})
    s = client.get("/api/shared/u_diane/summary", headers=h).json()
    assert s["status"] == "expired" and s["summary"] is None and s["allowed"] == []
    assert client.get("/api/shared/u_diane/calendar", headers=h).status_code == 403
    assert client.get("/api/shared/u_diane/day/2026-12-08", headers=h).status_code == 403
    client.patch(f"/api/share/recipients/{rid}", headers=H, json={"clear_expiry": True})
    assert client.get("/api/shared/u_diane/summary", headers=h).json()["status"] == "active"
    client.patch(f"/api/share/recipients/{rid}", headers=H, json={"status": "stopped"})
    assert client.get("/api/shared/u_diane/day/2026-12-08", headers=h).status_code == 404
    # re-inviting someone who was stopped grants ONLY the new categories
    tok = invite(H, email="mark@demo.menoease.app", cats=["mood"])["token"]
    client.post(f"/api/invites/{tok}/accept", headers=h)
    assert client.get("/api/shared/u_diane/summary", headers=h).json()["allowed"] == ["mood"]


def test_activity_shows_views_and_changes(H):
    client.get("/api/shared/u_diane/summary", headers=as_(H, "u_mark"))
    client.patch(f"/api/share/recipients/{mark_id(H)}", headers=H, json={"categories": {"sleep": False}})
    acts = client.get("/api/share/activity", headers=H).json()
    view = next(a for a in acts if a["kind"] == "view")
    assert view["who"] == "Mark Morales" and "Sleep" in view["categories"]
    change = next(a for a in acts if a["kind"] == "share.updated")
    assert change["detail"]["removed"] == ["sleep"] and change["who"] == "You"
    only_mark = client.get(f"/api/share/activity?rid={mark_id(H)}", headers=H).json()
    assert all(a["recipient_id"] == mark_id(H) for a in only_mark)


# ---------------------------------------------------------------- data rights: export and delete

def test_export_has_her_data_and_no_secrets(H):
    data = client.get("/api/me/export", headers=H).json()
    assert len(data["log_entries"]) > 40 and data["sharing"] and data["consents"]
    blob = json.dumps(data)
    assert "scrypt$" not in blob and "token_hash" not in blob


def test_delete_account_needs_password_and_removes_everything(H):
    h = as_(H, "u_mark")
    assert client.post("/api/me/delete", headers=h, json={"password": "wrong password!"}).status_code == 401
    assert client.post("/api/me/delete", headers=h, json={"password": "menoease-demo"}).json()["deleted"]
    assert client.get("/api/auth/me", headers=h).status_code == 401
    assert all(r["user_id"] != "u_mark" for r in client.get("/api/share/recipients", headers=H).json()["recipients"])
    assert any(a["kind"] == "recipient.deleted_account" for a in client.get("/api/share/activity", headers=H).json())


def test_old_sandbox_file_is_rebuilt_not_500():
    """A sandbox left from before accounts existed (no credentials table) must not break sign-in."""
    import subprocess
    import uuid
    sid = uuid.uuid4().hex
    db.DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db._path(sid))
    conn.executescript("CREATE TABLE users (id TEXT PRIMARY KEY, display_name TEXT NOT NULL);")   # stand-in for the old schema
    conn.commit(); conn.close()
    r = client.post("/api/auth/login", headers={"X-Demo-Session": sid}, json={"email": "diane@demo.menoease.app", "password": "menoease-demo"})
    assert r.status_code == 200 and r.json()["user"]["id"] == "u_diane"


# ---------------------------------------------------------------- self-made accounts survive resets and other browsers

def _new_owner_with_data(h, email):
    tok = signup(h, email, name="Li").json()["token"]
    me = bearer(h, tok)
    assert client.put("/api/me/profile", headers=me, json=dict(stage="perimenopause", focus_symptoms=[1])).status_code == 200
    assert client.put("/api/entries/2026-12-10", headers=me, json=dict(mood="okay", note="kept")).status_code == 200
    return tok


@pytest.mark.parametrize("persona", [None, "new_user"])
def test_reset_and_persona_switch_keep_signed_up_accounts(H, persona):
    _new_owner_with_data(H, "li@example.com")
    q = f"?persona={persona}" if persona else ""
    assert client.post(f"/api/demo/reset{q}", headers=sb(H)).status_code == 200
    r = client.post("/api/auth/login", headers=sb(H), json={"email": "li@example.com", "password": PW})
    assert r.status_code == 200 and r.json()["user"]["name"] == "Li" and r.json()["session_id"] == H["X-Demo-Session"]
    me = bearer(H, r.json()["token"])
    assert client.get("/api/me/profile", headers=me).json()["stage"] == "perimenopause"
    assert any(e.get("note") == "kept" for e in client.get("/api/entries?days=30", headers=me).json())
    # the demo personas still sign in, and Li's entries did not leak into anyone else's
    assert client.post("/api/demo/login", headers=sb(H), json={"user_id": "u_diane"}).status_code == 200


def test_sign_in_from_another_browser_finds_the_account(H):
    _new_owner_with_data(H, "li2@example.com")
    other = client.post("/api/demo/session").json()["session_id"]
    bad = client.post("/api/auth/login", headers={"X-Demo-Session": other}, json={"email": "li2@example.com", "password": "wrong password!"})
    assert bad.status_code == 401 and bad.json()["detail"] == "Email or password is incorrect."
    r = client.post("/api/auth/login", headers={"X-Demo-Session": other}, json={"email": "li2@example.com", "password": PW})
    assert r.status_code == 200 and r.json()["session_id"] == H["X-Demo-Session"]
    # the token works in the sandbox the server pointed to, not in the one the browser came from
    assert client.get("/api/auth/me", headers=bearer(H, r.json()["token"])).json()["name"] == "Li"
    assert client.get("/api/auth/me", headers={"X-Demo-Session": other, "Authorization": f"Bearer {r.json()['token']}"}).status_code == 401
