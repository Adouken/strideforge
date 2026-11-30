# StrideForge — Adaptive Running Coach & Apple Watch Companion

**StrideForge** is a self-hosted, Runna-style adaptive running training platform engineered like ClearPound:

1. **Unraid Docker Backend (`backend/`)**: FastAPI + SQLite (WAL mode) with 14-day rolling hot backups, deterministic Jack Daniels VDOT & periodisation engines, multi-sport TRIMP/ACWR workload balancing (tracking Running alongside Padel, Gym, Cycling, etc.), HRV/RHR/Sleep readiness scoring, and 1-tap Pace Insights & fatigue guardrails.
2. **Dark/Light Athletic iPhone PWA (`backend/web/`)**: Responsive desktop & mobile web app served on port `8090` — installable onto your iPhone Home Screen with zero Xcode re-signing.
3. **100% Free (£0), Zero-Xcode Apple Watch & Apple Health Bridge**:
   - **Auto-Sync to & from Apple Watch:** Bulk-upserts structured interval workouts to free **Intervals.icu** (and cleans up stale plan workouts), where **Intervals Companion** pushes them via `WorkoutKit` straight into Apple's native **Workout** app — and automatically pulls finished workouts (pace, splits, HR streams, elevation, cadence) & wellness metrics back on a configurable schedule (plus 1-tap `.FIT` downloads and Watch/Treadmill cards).
   - **Built-In Apple Shortcuts & In-App Check-In (£0):** Native iOS Shortcuts endpoints (`/api/v1/shortcuts/health-sync`, `/api/v1/shortcuts/sync-now`, `/api/v1/shortcuts/log-workout`), in-app morning biometrics/soreness check-in, 1-tap exercise presets (Padel, Easy 5K, Treadmill, Gym), streaming Apple Health `export.xml`/`.zip` backfill, `.gpx`/`.fit` uploads, and optional Health Auto Export webhook support.
4. **Optional AI Coach**: Deterministic sports-science drives 100% of plans and adaptations; optionally set `GEMINI_API_KEY` or `OPENAI_API_KEY` in `.env` for natural-language post-run debriefs and tweak proposals.

---

## 1. Quick Start on Windows (Local Testing)

```powershell
cd c:\Gemini\strideforge
copy .env.example .env
# Edit .env with your APP_PASSPHRASE and API_TOKEN

cd backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8090
```

Open `http://127.0.0.1:8090` and sign in with `APP_PASSPHRASE`.

Run automated tests & JS validation anytime:

```powershell
cd c:\Gemini\strideforge\backend
.\.venv\Scripts\pytest.exe -v
```

---

## 2. Deploy to Unraid

1. In Unraid **Docker → Add Container**:
   - **Repository:** `ghcr.io/adouken/strideforge:latest` *(or build locally with `docker build -t strideforge:latest .`)*
   - **Network Type:** `Bridge`
   - **Port:** Container Port `8090` → Host Port `8090`
   - **Path:** Container `/data` → Host `/mnt/user/appdata/strideforge/data`
   - **Variables:**
     - `APP_PASSPHRASE` — Web UI / iPhone PWA login passphrase
     - `API_TOKEN` — Token for Apple Shortcuts (`X-API-Key`), Scriptable Widget (`Bearer`), and optional Health Auto Export webhooks
     - `SESSION_SECRET` — random 32+ character string
     - `HEALTH_ENCRYPTION_KEY` — dedicated passphrase/key used to encrypt all personal health, biometric, activity, note, and API key fields at rest (`AES-256-GCM`); both `strideforge.db` and all 14-day rolling backups in `/data/backups/` stay encrypted (falls back to `APP_PASSPHRASE` if unset)
     - *(Optional)* `GEMINI_API_KEY` or `OPENAI_API_KEY` for AI Coach debriefs
2. Open Safari on iPhone → **Share → Add to Home Screen** to install the PWA.
3. Follow [docs/APPLE_WATCH_SETUP.md](docs/APPLE_WATCH_SETUP.md) for Apple Watch & Apple Health automation, and [docs/SCRIPTABLE_WIDGET.js](docs/SCRIPTABLE_WIDGET.js) for your Home/Lock Screen widget.
