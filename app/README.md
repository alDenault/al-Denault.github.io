# MenoEase app (Li)

MenoEase's screens and backend: Diane's three tabs (Home, Log, Share) with chat as a floating "Ask" sheet, and the read-only
"Sharing with you" view for the people she shares with. **All data is synthetic.** AI text comes from Zoe's agent
(`agent/`) when `OPENAI_API_KEY` is set, and from templates (labelled "mock agent") otherwise. The red-flag rules and
the safety check come from `safety_eval/`. For a first-time overview of the whole project, start with the
[root README](../README.md).

## Run

Needs Python 3.10+ and Node 18+.

```bash
cd app
./start.sh            # first run installs packages (~1 min)
```

| Open | What |
|---|---|
| http://localhost:8000/app/ | **MenoEase web app.** Create an account, or sign in to a demo account |
| http://localhost:8000/ | **Showcase demo** for the laptop: phone frame, "Viewing as" switcher, reset button, "Let a visitor sign up" |

### Accounts

Sign-in is real: the server checks a scrypt password hash and issues a session token. The synthetic personas are
ordinary accounts with a shared, published demo password, so TAs and visitors can open them:

| Persona | Email | Role |
|---|---|---|
| Diane Morales | `diane@demo.menoease.app` | tracks her symptoms and shares |
| Mark Morales | `mark@demo.menoease.app` | husband: symptoms, sleep, mood |
| Sofia Morales | `sofia@demo.menoease.app` | daughter: mood only |

Demo password for all three: `menoease-demo` (synthetic data only; change it with `MENOEASE_DEMO_PASSWORD`, or turn demo
sign-in off with `MENOEASE_DEMO_LOGIN=0`). The "Viewing as" switcher and the demo buttons use the same password check.
Each browser gets its own sandbox database, and "Reset demo" re-creates it and signs everyone out.

## Phone app

1. `./start.sh --phone`. It prints an address like `http://192.168.1.23:8000/app/`.
2. Open that address on a phone on the same Wi-Fi (campus Wi-Fi may block this: use a phone hotspot).
3. iPhone: Share → **Add to Home Screen**. Android: ⋮ → **Add to Home screen**.

Keep the laptop running `start.sh` while you use it. No phone handy? Open `/app/` in Chrome and press `Cmd+Shift+M` in DevTools.

## Test

```bash
cd app/backend && source ../.venv/bin/activate && python3 -m pytest     # 211 tests on Dec 18 (offline; a few skip without an API key)
```

Things to try:
- **Diane:** pick a mood on Home, log today's symptoms, then see the day in Log.
- **Diane:** Share → Mark → turn off **Sleep**. Then sign in as Mark: sleep is gone from his summary and calendar.
- **Diane:** Ask → "How did I sleep this week?" Then try "I have chest pain", which escalates before any AI runs.
- **Mark:** "What you can do for her today" sits at the top of his view: 2-3 small things to do (tick them off), each
  tied to something Diane shares with him. Turn off Symptoms for Mark and the symptom-based ideas disappear.
- **Diane:** Share → Prepare for a doctor visit → Email to my doctor or Save as PDF (there are no clinician accounts
  in the app). Sharing with family needs no note: once someone accepts an invite, they see the granted categories live.
- **Health data:** Home shows "Fitbit data connected". Tap it (or the avatar) → Health data sharing → switch to Apple
  Health or turn it off. **This connection is simulated**: no real Apple Health or Fitbit account is linked, and the
  sleep, heart rate and steps are the same synthetic feed whichever source is shown. Reset restores Fitbit.
- **Invite a family member:** as Diane, Share → Invite someone → name, email `alex@example.com`, tick Mood → Create
  invite link. On the showcase, press "Demo: open the link as Alex" (or paste the link in a private window). Sign up
  with `alex@example.com`: Alex sees mood only. Back as Diane, Share → Sharing activity shows the invite, the
  acceptance and each view. Signing up from the link with a different email is refused.
- **Access end date:** Diane → Share → Mark → Access ends → 30 days. Expired access returns nothing.
- **New user:** "Let a visitor sign up" (showcase) or Create account (`/app/`) → three onboarding steps → an empty Home
  that is theirs alone. Avatar → Download my data, or Delete my account.

## Security and privacy

How only the right person sees only the granted data (`main.py`, `permissions.py`, `auth.py`):

1. **Identity comes from a session token only.** Sign-up/sign-in return a random 256-bit bearer token; the database
   stores only its SHA-256. Tokens expire after 12 hours and sign-out revokes them. Passwords are scrypt hashes with a
   per-password salt; 5 wrong passwords lock the account for 5 minutes; errors don't reveal whether an email exists.
2. **Access starts with an invite the owner creates.** She types the person's email and picks categories and an optional
   end date. The link holds a random token (stored hashed), works once, expires
   after 7 days, can be cancelled, and can only be accepted by an account signed in with that email.
3. **Every read is checked on the server.** A recipient gets data only if a share row links them, it is active and
   not past its end date, and the category is granted (private by default). Fields outside the grant are removed by
   `permissions.filter_*` before the response is built; AI summaries are written only from granted categories.
4. **Everything is logged.** Each view (who, when, which categories) goes to `access_log`; each grant change, invite,
   acceptance and refused attempt goes to `audit_log`. The owner sees both in Share → Sharing activity.
5. **Data rights and hygiene.** Consent is recorded with a version at sign-up and on accepting an invite. Download my
   data (JSON) and Delete my account (cascades to every row). API responses are `Cache-Control: no-store`, with CSP,
   `X-Frame-Options: DENY` and `Referrer-Policy: no-referrer` (invite links never leak in a Referer). Sandbox files are
   created `0600`.

Still simulated or planned: the Apple Health / Fitbit connection (a label and a switch over synthetic tracker data); invite emails are not sent (copy the link); no email verification or password reset;
the SQLite file is not encrypted at rest (production: an encrypted volume or SQLCipher, and HTTPS only); no
per-IP rate limit; no two-factor sign-in.

## Troubleshooting

**"Request failed (500)" when signing in after pulling new code.** Your browser is reusing a demo database made by an
older version. The server now rebuilds outdated demo databases automatically. If you still see it, stop the server
(Ctrl+C) and start fresh from the repo folder:

```bash
rm -rf app/backend/sandboxes && cd app && ./start.sh
```

This only deletes the throwaway demo databases; they are re-created from the synthetic seed. Then reload the page.

**Signed out unexpectedly.** "Reset demo" and server restarts with a cleared `sandboxes/` folder sign everyone out:
sign in again, or use a demo account button.

## Code

- `backend/menoease_api/`: FastAPI + SQLite.

  | File | What it does |
  |---|---|
  | `main.py` | All API routes, security headers, and serving the built frontend |
  | `auth.py` | Sign-up, sign-in, password hashing, session tokens, lockout |
  | `permissions.py` | What each person can see (category grants, end dates), access and audit logs |
  | `analytics.py` | Every number the app shows, computed with SQL |
  | `writer.py` | Turns those numbers into text: calls `agent/` when live, templates otherwise; runs the safety steps around chat |
  | `safety.py` | Bridge to `safety_eval/` (red flags, low mood, scrubbing, output review), with a minimal fallback |
  | `db.py`, `schema.sql` | One SQLite sandbox file per browser, created from the seed; `SCHEMA_VERSION` rebuilds outdated files |
  | `seed.py` | The original Diane story, Mark and Sofia, and the demo clock (`MENOEASE_TODAY`) |
  | `demo_history.py`, `demo_chats.json` | Synthetic earlier chats, filled in from each persona's own logs |

  Other personas come from `data/synthetic/load_personas.py`. The `/api/share/care-notes` routes are left over from an
  earlier design; the current screens no longer use them.
- `frontend/src/`: React + Vite + Tailwind. `screens/` holds one file per screen.
- API docs: http://localhost:8000/docs
- Hot reload while coding: run `uvicorn menoease_api.main:app --reload` in `backend/` and `npm run dev` in `frontend/`,
  then open http://localhost:5173/app/.

**Agent hook:** `writer.py` calls `agent/agent.py` (`chat`, `daily_insight`, `daily_tips`, `care_tips`, `weekly_summary`, `visit_prep`, `chat_suggestions`) when
`OPENAI_API_KEY` is set. If the agent fails or its text fails a check, the template is used for that screen. Either
way the red-flag rules run first and the safety check runs on the output.
