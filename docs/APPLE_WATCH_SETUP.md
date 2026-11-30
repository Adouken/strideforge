# Apple Watch, Apple Health & Shortcuts Setup Guide (£0 Free Workflow)

StrideForge uses a **100% free (£0), zero-Xcode bridge** so structured workouts land in Apple's native Apple Watch **Workout** app and completed runs, splits, heart-rate curves, cross-sport sessions (Padel, Gym, Cycling), and recovery metrics flow automatically back into StrideForge.

> **Encryption at Rest:** All ingested Apple Health biometrics, runs, soreness check-ins, notes, and your Intervals.icu API key are encrypted in SQLite (`strideforge.db` and `/data/backups/*.db`) using **AES-256-GCM** keyed from `HEALTH_ENCRYPTION_KEY` (or `APP_PASSPHRASE` if omitted). Back up `HEALTH_ENCRYPTION_KEY` and `/data/.vault_salt` safely.

---

## 1. Two-Way Apple Watch Sync via Intervals.icu + Intervals Companion (Free)

1. **Create a free Intervals.icu account** at `https://intervals.icu`.
2. In Intervals.icu, open **Settings → Developer Settings** and copy your **API Key** (leave Athlete ID as `0` to auto-target your key's athlete, or enter e.g. `i12345`).
3. In **StrideForge → Settings → Intervals.icu ↔ Apple Watch Bridge**:
   - Paste your **API Key** and Athlete ID (`0` works by default).
   - Keep **Auto-Pull Interval** at **Every 60 minutes (Default)** (or choose 15/30 min) so completed runs, splits, HR streams, and wellness metrics pull automatically into StrideForge.
   - Enable **Auto-Sync Workouts** and click **Test Connection** → **↻ Sync Now**.
   - StrideForge also automatically cleans up stale `strideforge-wo-*` workouts on Intervals.icu whenever you archive or reconfigure a plan.
4. On your iPhone, install the free tier of **Intervals Companion** (or **Watchletic**) and link your Intervals.icu account:
   - Enable **Apple Watch Workout Sync (`WorkoutKit`)** so upcoming StrideForge structured workouts appear inside the native **Apple Watch Workout** app.
   - Enable **Apple Health → Intervals.icu upload** inside Intervals Companion so finished Watch runs (with pace, splits, average/max HR, HR curve, elevation, cadence, calories) and Apple Health vitals (HRV, Resting HR, Sleep, Weight) sync up to Intervals.icu.
   - **Important:** Upload directly via **Intervals Companion** — do **not** rely on Strava → Intervals.icu forwarding, as Strava's API restricts third-party apps from reading Strava-sourced activities back out of Intervals.icu.
5. *(Alternative / Offline)* From any workout card in StrideForge, tap **`.FIT`** to export a binary workout file or **Watch Card** for the structured intervals & Treadmill `km/h` targets.

---

## 2. Built-in Apple iOS Shortcuts (£0 — Zero Paid Apps)

Apple's built-in **Shortcuts** app includes free **Find Health Samples** actions and background **Automations** (`Run Immediately`) that talk directly to StrideForge using your `API_TOKEN`.

### A. Morning Vitals Automation (`POST /api/v1/shortcuts/health-sync`)

Automatically send HRV, Resting HR, Sleep, and Weight every morning:

1. In iPhone **Shortcuts → Automation → + → Time of Day** (e.g. `07:30` Daily, **Run Immediately**).
2. Add **Find Health Samples** actions (HRV SDNN, Resting Heart Rate, Sleep Analysis, Weight / Body Mass) — any sample left missing or blank is safely ignored by StrideForge.
3. Add **Get Contents of URL**:
   - **URL:** `http://<YOUR_UNRAID_IP>:8090/api/v1/shortcuts/health-sync` *(or your Tailscale / HTTPS URL — copy from StrideForge Settings)*
   - **Method:** `POST`
   - **Headers:** `X-API-Key: YOUR_API_TOKEN`
   - **Request Body (JSON):**
     ```json
     {
       "hrv_ms": "<HRV Value>",
       "resting_hr": "<Resting HR Value>",
       "sleep_hours": "<Sleep Duration>",
       "body_weight_kg": "<Weight Value>",
       "notes": "Morning Watch sync"
     }
     ```
   - **Forgiving Unit Parser:** StrideForge automatically strips Apple Health units and formats (e.g. `"68.4 ms"`, `"52 count/min"`, `"7h 30m"`, `"450 min"`, `"165 lb"`, or blank `""`).

### B. Instant Sync When Workout Ends (`POST /api/v1/shortcuts/sync-now`)

Trigger an immediate Intervals.icu pull + push after stopping your Watch:

1. In iPhone **Shortcuts → Automation → + → Workout → When Workout Ends** (**Run Immediately**).
2. Add an optional **Wait** (`30–60 seconds` so Apple Health finishes saving & Intervals Companion starts uploading).
3. Add **Get Contents of URL**:
   - **URL:** `http://<YOUR_UNRAID_IP>:8090/api/v1/shortcuts/sync-now`
   - **Method:** `POST`
   - **Headers:** `X-API-Key: YOUR_API_TOKEN`
   -*(Note: Even if iOS temporarily delays Intervals Companion's background upload, StrideForge's 60-minute background auto-pull picks it up automatically.)*

### C. Quick-Log Ad-Hoc Sessions (`POST /api/v1/shortcuts/log-workout`)

Log Padel, Gym, or off-plan runs from Siri or an iPhone Home Screen widget button:

- **URL:** `http://<YOUR_UNRAID_IP>:8090/api/v1/shortcuts/log-workout`
- **Method:** `POST` · **Header:** `X-API-Key: YOUR_API_TOKEN`
- **JSON Example (Cross-Sport / Padel):**
  ```json
  {
    "sport_type": "padel",
    "name": "Evening Padel Match",
    "duration": "1:30:00",
    "avg_hr": "148 bpm",
    "rpe": 7,
    "soreness": 2,
    "feel": "good"
  }
  ```
- **JSON Example (Run — accepts `km`, `mi`, `MM:SS`, `HH:MM:SS`):**
  ```json
  {
    "sport_type": "running",
    "distance": "3.11 mi",
    "duration": "25:00",
    "avg_hr": 162,
    "rpe": 7
  }
  ```
  *(Legacy `POST /api/v1/shortcuts/log-run` also remains supported.)*

---

## 3. In-App Ad-Hoc Health Check-In & Exercise Presets

Zero external apps needed on any device:
- **Today → Readiness & Load → `+ Check-In`:** Log Leg Soreness (`0–5`), Morning Energy (`1–5`), HRV, Resting HR, Sleep hours, Weight, VO2 Max, and Notes (all encrypted at rest). Soreness `>= 4` triggers StrideForge's Fatigue Recovery Guardrail before hard sessions.
- **Top Bar `+ Log` / Sidebar `+ Log Workout`:** Use 1-tap quick presets (**Padel 60m**, **Padel 90m**, **Easy 5K**, **Treadmill 30m**, **Gym 45m**) with live pace preview and optional leg soreness logging.

---

## 4. Historical Backfill (`export.zip` / `export.xml` / `.GPX` / `.FIT`)

To let StrideForge gauge your baseline fitness immediately from months of past Apple Watch runs:

1. On iPhone, open the **Health** app → tap your **Profile icon** (top right) → **Export All Health Data**.
2. AirDrop or save `export.zip` (or extracted `export.xml`).
3. Open **StrideForge → Activities** and drop `export.zip`, `export.xml`, or individual `.gpx` / `.fit` files into the import box.

---

## Appendix: Optional Health Auto Export (Paid App)

If you already own **Health Auto Export**, StrideForge continues to support its REST API v2 webhook natively at:
- **URL:** `http://<YOUR_UNRAID_IP>:8090/api/v1/ingest/health-auto-export`
- **Header:** `X-API-Key: YOUR_API_TOKEN` · **Format:** JSON (Version 2)
