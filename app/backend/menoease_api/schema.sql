-- MenoEase demo database schema (SQLite).
-- One database file per demo sandbox. Everything in it is SYNTHETIC.
-- Design rules (from the proposal):
--   * every user-specific number is computed from journal_entries / wearable_daily by SQL in analytics.py
--   * missing days are simply absent rows: they are never filled in
--   * every read by another person goes through permissions.py, which reads share_permissions
--   * every request is tied to a signed-in account (auth.py): passwords are scrypt hashes, session tokens and
--     invite tokens are stored only as SHA-256 hashes, so a copied database file holds no usable secret

PRAGMA foreign_keys = ON;

-- People in the demo: the primary user and the people she shares with.
CREATE TABLE users (
    id            TEXT PRIMARY KEY,                 -- e.g. 'u_diane'
    display_name  TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('primary', 'recipient')),
    relationship  TEXT,                             -- for recipients: husband, daughter, clinician, friend...
    age           INTEGER,
    blurb         TEXT,                             -- one line shown in the role switcher
    is_synthetic  INTEGER NOT NULL DEFAULT 1,       -- 1 = seeded demo persona, 0 = account created by sign-up
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Sign-in details, kept apart from the profile so a query for display data never touches a password hash.
CREATE TABLE credentials (
    user_id          TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    email            TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash    TEXT NOT NULL,                  -- scrypt$n$r$p$salt$hash (auth.py)
    failed_attempts  INTEGER NOT NULL DEFAULT 0,
    locked_until     TEXT,                           -- set after 5 wrong passwords in a row
    created_at       TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Signed-in sessions. Only the SHA-256 of the bearer token is stored.
CREATE TABLE auth_sessions (
    token_hash   TEXT PRIMARY KEY,
    user_id      TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at   TEXT NOT NULL DEFAULT (datetime('now')),
    expires_at   TEXT NOT NULL,
    revoked_at   TEXT
);
CREATE INDEX idx_auth_sessions_user ON auth_sessions(user_id);

-- What each person agreed to, and which version of the wording (sign-up, accepting an invite).
CREATE TABLE consents (
    user_id      TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind         TEXT NOT NULL CHECK (kind IN ('terms', 'health_data', 'not_medical_advice', 'recipient_privacy')),
    version      TEXT NOT NULL,
    accepted_at  TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, kind, version)
);

-- Profile details for the primary user.
CREATE TABLE profiles (
    user_id          TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    occupation       TEXT,
    wearable_source  TEXT,                          -- 'Fitbit (simulated)'
    focus_symptoms   TEXT,                          -- JSON list of symptom ids she cares most about
    birth_year       INTEGER CHECK (birth_year IS NULL OR birth_year BETWEEN 1920 AND 2010),
    stage            TEXT CHECK (stage IS NULL OR stage IN ('perimenopause', 'menopause', 'postmenopause', 'not_sure')),
    goals            TEXT,                          -- JSON list: understand_patterns, prepare_visit, share_family, ...
    onboarded_at     TEXT                           -- NULL until onboarding is finished
);

-- Symptom catalogue (menopause_symptoms.xlsx, 50 symptoms in 9 categories).
CREATE TABLE symptoms (
    id        INTEGER PRIMARY KEY,
    name      TEXT NOT NULL UNIQUE,
    category  TEXT NOT NULL,
    is_common INTEGER NOT NULL DEFAULT 0            -- shown first in the Journal
);

-- Possible triggers / daily context (labelled "not proven causes" in the UI).
CREATE TABLE triggers (
    id    INTEGER PRIMARY KEY,
    name  TEXT NOT NULL UNIQUE
);

-- One journal entry per user per day.
CREATE TABLE journal_entries (
    id             INTEGER PRIMARY KEY,
    user_id        TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    entry_date     TEXT NOT NULL,                   -- ISO date YYYY-MM-DD
    mood           TEXT CHECK (mood IN ('good', 'okay', 'difficult')),
    sleep_quality  TEXT CHECK (sleep_quality IN ('restful', 'interrupted', 'poor')),
    period_flow    TEXT NOT NULL DEFAULT 'none'
                   CHECK (period_flow IN ('none', 'spotting', 'light', 'medium', 'heavy')),
    note           TEXT,
    created_at     TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at     TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (user_id, entry_date)
);
CREATE INDEX idx_entries_user_date ON journal_entries(user_id, entry_date);

-- Symptoms logged in an entry, with severity (1 mild, 2 moderate, 3 severe).
CREATE TABLE entry_symptoms (
    entry_id    INTEGER NOT NULL REFERENCES journal_entries(id) ON DELETE CASCADE,
    symptom_id  INTEGER NOT NULL REFERENCES symptoms(id),
    severity    INTEGER NOT NULL CHECK (severity BETWEEN 1 AND 3),
    episodes    INTEGER CHECK (episodes IS NULL OR episodes >= 0),   -- e.g. hot flushes per day
    PRIMARY KEY (entry_id, symptom_id)
);

CREATE TABLE entry_triggers (
    entry_id    INTEGER NOT NULL REFERENCES journal_entries(id) ON DELETE CASCADE,
    trigger_id  INTEGER NOT NULL REFERENCES triggers(id),
    PRIMARY KEY (entry_id, trigger_id)
);

-- Daily wearable summary, Google Health / Fitbit-like fields. SYNTHETIC in the prototype.
-- sleep_minutes is the sleep that ENDED on the morning of summary_date.
CREATE TABLE wearable_daily (
    user_id         TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    summary_date    TEXT NOT NULL,
    sleep_minutes   INTEGER CHECK (sleep_minutes IS NULL OR sleep_minutes BETWEEN 0 AND 1440),
    awakenings      INTEGER,
    resting_hr      INTEGER CHECK (resting_hr IS NULL OR resting_hr BETWEEN 30 AND 200),
    steps           INTEGER CHECK (steps IS NULL OR steps >= 0),
    source          TEXT NOT NULL DEFAULT 'synthetic',
    synced_at       TEXT NOT NULL,
    PRIMARY KEY (user_id, summary_date)
);

-- Who she shares with ("Sharing with you").
CREATE TABLE share_recipients (
    id                 INTEGER PRIMARY KEY,
    owner_id           TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    recipient_user_id  TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    mode               TEXT NOT NULL CHECK (mode IN ('live', 'reports_only')),
    status             TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'paused', 'stopped')),
    summary_schedule   TEXT NOT NULL DEFAULT 'Sundays',
    expires_at         TEXT,                        -- NULL = until she stops it; after this time nothing is returned
    invite_id          INTEGER REFERENCES invites(id),
    created_at         TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (owner_id, recipient_user_id)
);

-- Invitations. The link carries a random token; only its hash is stored. An invite is single-use, expires after
-- 7 days, can be revoked, and can only be accepted by an account signed in with the email she typed.
CREATE TABLE invites (
    id              INTEGER PRIMARY KEY,
    owner_id        TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash      TEXT NOT NULL UNIQUE,
    recipient_name  TEXT NOT NULL,
    relationship    TEXT NOT NULL,
    email           TEXT NOT NULL COLLATE NOCASE,
    mode            TEXT NOT NULL CHECK (mode IN ('live', 'reports_only')),
    categories      TEXT NOT NULL,                  -- JSON list granted on acceptance
    access_days     INTEGER,                        -- NULL = no end date
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    expires_at      TEXT NOT NULL,
    accepted_by     TEXT REFERENCES users(id) ON DELETE SET NULL,
    accepted_at     TEXT,
    revoked_at      TEXT
);

-- Per recipient x category permission. A missing row means NOT allowed (private by default).
CREATE TABLE share_permissions (
    recipient_id  INTEGER NOT NULL REFERENCES share_recipients(id) ON DELETE CASCADE,
    category      TEXT NOT NULL CHECK (category IN ('symptoms', 'cycle', 'sleep', 'heart_rate', 'steps', 'mood', 'notes')),
    allowed       INTEGER NOT NULL DEFAULT 0 CHECK (allowed IN (0, 1)),
    PRIMARY KEY (recipient_id, category)
);

-- Care Notes she drafted. Nothing is sent automatically: she copies or saves them herself.
CREATE TABLE care_notes (
    id              INTEGER PRIMARY KEY,
    owner_id        TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    recipient_name  TEXT NOT NULL,
    relationship    TEXT,
    goal            TEXT NOT NULL,
    tone            TEXT NOT NULL,
    included        TEXT NOT NULL,                  -- JSON list of item keys used
    excluded        TEXT NOT NULL,                  -- JSON list of item keys left out
    body            TEXT NOT NULL,
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Doctor visit prep reports. shared_with is set only when she chooses to share it in the app.
CREATE TABLE visit_reports (
    id                INTEGER PRIMARY KEY,
    owner_id          TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    shared_with       INTEGER REFERENCES share_recipients(id) ON DELETE SET NULL,
    appointment_date  TEXT,
    period_start      TEXT NOT NULL,
    period_end        TEXT NOT NULL,
    payload           TEXT NOT NULL,                -- JSON snapshot of computed numbers + chosen questions
    created_at        TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Every time a recipient opens shared data: who, when, which categories were returned.
CREATE TABLE access_log (
    id            INTEGER PRIMARY KEY,
    recipient_id  INTEGER NOT NULL REFERENCES share_recipients(id) ON DELETE CASCADE,
    accessed_at   TEXT NOT NULL DEFAULT (datetime('now')),
    view          TEXT NOT NULL,
    categories    TEXT NOT NULL                     -- JSON list
);

-- Owner-visible audit trail of every change to who can see what, and every refused attempt to read.
CREATE TABLE audit_log (
    id         INTEGER PRIMARY KEY,
    owner_id   TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    actor_id   TEXT,                                -- who did it (NULL if the account was deleted)
    action     TEXT NOT NULL,                       -- invite.created, invite.accepted, share.updated, access.denied, ...
    detail     TEXT NOT NULL DEFAULT '{}',          -- JSON
    at         TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX idx_audit_owner ON audit_log(owner_id, id);

-- Chat memory (agent/memory.py): recent messages verbatim, older ones folded into short summaries that
-- carry over to later chats. Summaries hold topics and preferences only, never health numbers.
CREATE TABLE chat_messages (
    id          INTEGER PRIMARY KEY,
    user_id     TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role        TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content     TEXT NOT NULL,
    mode        TEXT,
    summarized  INTEGER NOT NULL DEFAULT 0,
    origin      TEXT NOT NULL DEFAULT 'live',      -- 'demo' = synthetic earlier chat seeded for the demo
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX idx_chat_messages_user ON chat_messages(user_id, id);

CREATE TABLE chat_summaries (
    id          INTEGER PRIMARY KEY,
    user_id     TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    summary     TEXT NOT NULL,
    from_id     INTEGER NOT NULL,
    to_id       INTEGER NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
