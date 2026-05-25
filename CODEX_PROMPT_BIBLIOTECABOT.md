# Codex Prompt — BibliotecaBot (Biblioteca BICF, Università degli Studi di Milano)

## Mission

Build a Python Telegram bot that automatically books a full-day study spot at
Biblioteca BICF (1° Piano Last Minute) every morning at 07:00 when reservations
open, then notifies the user via Telegram. Deploy it as a persistent systemd
service on an existing Oracle Cloud Ubuntu VM.

---

## Context & confirmed facts

### Site
- URL: `https://prenotabiblio.sba.unimi.it`
- System: EasyStaff v3.17.3 (Angular SPA)
- API base: `https://prenotabiblio.sba.unimi.it/portalePlanningAPI/api/`

### Booking rules
- Reservations for **today** open at **07:00** the same day
- Days further in the future are NOT bookable in advance
- Target slot: **09:00 – 20:00 (11 hours = 39600 seconds)**
- Service: "BICF- 1° Piano, Last Minute/1° floor, last minute"
- Library is only open Monday–Saturday (check for this)

### Confirmed API endpoints (captured via DevTools)

| Step | Method | URL | Notes |
|---|---|---|---|
| Init | GET | `/api/locales` | App boot |
| Sede services | GET | `/api/servizi/2` | sede_id=2 = Biblioteca BICF |
| Client info | GET | `/api/cliente/2/primaria` | |
| Monthly availability | GET | `/api/entry/50/schedule/2026-05/25/3600` | Finds which days have slots |
| Daily time slots | GET | `/api/entry/50/schedule/2026-05-25/25/39600` | Returns slot list for one day |
| Form fields | GET | `/api/cliente/biblio/formData/50` | Returns pre-filled name/email |

**Key numeric constants:**
- `sede_id = 2` (Biblioteca BICF)
- `service_id = 50` (BICF 1° Piano Last Minute)
- `duration_param = 25` (opaque fixed param, does NOT change with duration)
- `duration_11h_secs = 39600` (11 × 3600)

**URL patterns:**
```
# Monthly view (which days have availability)
GET /api/entry/{service_id}/schedule/{YYYY-MM}/{duration_param}/{duration_secs}
→ Returns list of available dates

# Daily view (actual time slots)
GET /api/entry/{service_id}/schedule/{YYYY-MM-DD}/{duration_param}/{duration_secs}
→ Returns list of available time slots [{start: "09:00", end: "20:00", id: ...}, ...]
```

### What Codex must discover first (before writing booking code)

The following two endpoints were NOT captured and must be reverse-engineered:

**A — Login POST**
The site uses a username/password login with a "tipo utente" selector.
Expected form fields: `username`, `password`, `tipoUtente` (value: "Esterno Registrato").
Discover by: opening DevTools Network tab, clearing it, then submitting the
login form at `/portalePlanning/biblio/login` and looking for a POST request
to something like `/api/auth/login` or `/api/cliente/login`. Capture the exact
URL, headers, and request body. The response likely contains a JWT token or
sets a session cookie.

**B — Booking POST**
After step 3 (slot selected) and step 4 (form data), there are steps 5 and 6
before the booking is confirmed.
Discover by: going through the full booking flow with DevTools Network open,
filling in the Codice Fiscale field (required), clicking AVANTI through all
remaining steps, and capturing the final POST/PUT request that creates the
reservation. Note the exact URL, body shape (JSON or form data), and what
identifies the slot (slot id, start time, date, duration).

---

## Bot architecture

Structure closely mirrors the existing `gymbot` in the same repo at
`https://github.com/DavideRodler/gymbot`. Use the same patterns.

### Files to create

```
bibliotecabot/
├── main.py          # Entry point — Telegram bot + scheduler startup
├── booker.py        # HTTP session, login, slot fetch, booking POST
├── config.py        # Config from env vars + config.json (same pattern as gymbot)
├── scheduler.py     # APScheduler: 06:59:45 prefetch, 07:00:00 book
├── bot.py           # Telegram command handlers
├── requirements.txt
└── deploy/
    ├── bibliotecabot.service   # systemd unit
    ├── setup.sh
    ├── update.sh
    └── .env.example
```

### `config.py` requirements
Read from environment variables (with `config.json` fallback, same as gymbot):
```
TELEGRAM_BOT_TOKEN
TELEGRAM_CHAT_ID
BIBLIO_USERNAME          # login username
BIBLIO_PASSWORD          # login password
BIBLIO_CODICE_FISCALE    # required for the booking form (step 4)
BIBLIO_EMAIL             # pre-filled but confirm from env
BOOKING_ACTIVE           # true/false pause switch
```

No GitHub Secrets integration needed (Oracle VM uses .env file directly).

### `booker.py` requirements

```python
BASE_URL = "https://prenotabiblio.sba.unimi.it"
API = f"{BASE_URL}/portalePlanningAPI/api"
SERVICE_ID = 50
SEDE_ID = 2
DURATION_PARAM = 25
DURATION_SECS = 39600   # 11 hours

TARGET_SLOT_START = "09:00"  # desired start time
```

Key functions:
- `login(username, password, tipo_utente) -> requests.Session` — POST to login
  endpoint, return authenticated session with cookies/token header set
- `validate_session(session) -> bool` — quick GET to check session is still valid
  (e.g. GET `/api/cliente/2/primaria` → 200 = valid, 401/403 = expired)
- `fetch_slots(session, date: date) -> list[Slot]` — GET daily schedule, parse
  and return available time slots
- `find_target_slot(slots) -> Slot | None` — find the slot starting at 09:00
- `book_slot(session, slot, codice_fiscale, cognome_nome, email) -> bool` — POST
  the booking; return True on success
- `Slot` dataclass: `id, start_hhmm, end_hhmm, date`

### `scheduler.py` requirements

Two-phase nightly pattern (same as gymbot):

```
06:59:45  phase1_prefetch  — login/validate session, pre-fetch today's slots,
                             cache the 09:00 slot id if found
07:00:00  phase2_book      — fire booking POST using cached slot (fallback:
                             fresh fetch), send Telegram notification with result
```

Use `APScheduler AsyncIOScheduler` with `timezone="Europe/Rome"`.

Skip weekends (Saturday=5, Sunday=6) automatically.

If the 11h slot is not available (fully booked), notify via Telegram and do NOT
fall back to a shorter duration — just report failure for that day.

### `bot.py` Telegram commands

| Command | Action |
|---|---|
| `/start` | Show status |
| `/status` | Session valid?, next booking, last result |
| `/book` | Trigger an immediate booking attempt (today) |
| `/pause` | Stop automatic bookings |
| `/resume` | Re-enable automatic bookings |
| `/help` | List commands |

No `/cookies` command needed — the bot handles login automatically using
credentials from the `.env` file.

### Error handling
- `SessionExpired` — re-login automatically (credentials are in env, no manual
  cookie refresh needed, unlike gymbot). Retry up to 3 times before alerting.
- `SlotNotFound` — the 09:00 slot isn't in the response (library closed or no
  availability). Notify Telegram.
- `SlotFull` — the slot exists but is already booked. Notify Telegram.
- `BookingError` — generic HTTP/parsing error. Log full traceback, notify Telegram.

---

## Deploy on Oracle VM

The VM already runs another service. Add bibliotecabot as a second systemd unit.

### `deploy/bibliotecabot.service`
```ini
[Unit]
Description=BibliotecaBot – Biblioteca BICF Telegram booking bot
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=bibliotecabot
Group=bibliotecabot
WorkingDirectory=/opt/bibliotecabot
EnvironmentFile=/opt/bibliotecabot/.env
ExecStart=/opt/bibliotecabot/venv/bin/python main.py
Restart=always
RestartSec=10
TimeoutStopSec=30
StandardOutput=journal
StandardError=journal
SyslogIdentifier=bibliotecabot
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
```

### `deploy/.env.example`
```
TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=
BIBLIO_USERNAME=DaveRod
BIBLIO_PASSWORD=
BIBLIO_CODICE_FISCALE=
BIBLIO_EMAIL=davide.rodler@gmail.com
BOOKING_ACTIVE=true
```

### `deploy/setup.sh`
Same pattern as gymbot's setup.sh: create `bibliotecabot` system user, clone
repo to `/opt/bibliotecabot`, create venv, install deps, install systemd unit,
create .env from template.

---

## Step-by-step instructions for Codex

1. **First**: Do the reverse-engineering session described above (login POST +
   booking POST). Document findings in `FINDINGS.md`. Do NOT write the bot
   code until you have confirmed both endpoints.

2. **Then**: Implement `booker.py` using confirmed endpoints. Write unit tests
   for `login()`, `validate_session()`, `fetch_slots()`, and `find_target_slot()`
   that mock the HTTP layer.

3. **Then**: Implement `scheduler.py`, `bot.py`, `config.py`, `main.py`.

4. **Finally**: Create all deploy files and a `README.md` with setup instructions.

---

## Key differences from gymbot

| Concern | gymbot | bibliotecabot |
|---|---|---|
| Auth | SPID cookies (manual refresh) | Username/password (fully automatic re-login) |
| Booking time | 00:00:00 midnight | 07:00:00 morning |
| Site | Sportrick (Sport Polimi) | EasyStaff (SBA UniMi) |
| Session persistence | GitHub Secrets write-back | .env + config.json (Oracle only) |
| Target slot | 90-min gym slot | 11h library block (09:00–20:00) |
| Race condition | Yes (many users, midnight) | Lower (library, morning, "Last Minute" slots) |
