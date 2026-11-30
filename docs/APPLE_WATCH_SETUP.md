# Apple Watch & Apple Health Setup Guide

StrideForge uses a **zero-Xcode bridge** so your structured interval workouts land directly inside Apple's native Apple Watch Workout app and your completed runs, padel/gym sessions, and recovery metrics flow automatically back into StrideForge.

> **Encryption at Rest:** All ingested Apple Health biometrics, runs, notes, and your Intervals.icu API key are encrypted in SQLite (`strideforge.db` and `/data/backups/*.db`) using **AES-256-GCM** keyed from `HEALTH_ENCRYPTION_KEY` (or `APP_PASSPHRASE` if omitted). Back up `HEALTH_ENCRYPTION_KEY` and `/data/.vault_salt` safely.

---

## 1. Automatic Structured Workouts on Apple Watch (Intervals.icu + WorkoutKit)

Because Apple restricts writing structured workouts into the native Watch Workout app to native iOS `WorkoutKit` apps, StrideForge syncs via a free **Intervals.icu** calendar:

1. **Create a free Intervals.icu account** at `https://intervals.icu`.
2. In Intervals.icu, open **Settings → Developer Settings** and copy your **API Key** (and optionally your Athlete ID, e.g. `i12345`, or leave `0` to auto-target your key's athlete).
3. In **StrideForge → Settings → Intervals.icu Watch Bridge**:
   - Paste your **API Key** and Athlete ID (`0` works by default).
   - Enable **Auto-Sync Next 14 Days** and click **Test Connection** → **Sync Now**.
4. On your iPhone, install either **Intervals Companion** or **Watchletic** from the App Store and link your Intervals.icu account:
   - Enable **Apple Watch Workout Sync (WorkoutKit)** inside Intervals Companion / Watchletic.
   - Your upcoming StrideForge structured workouts (Warmup, Repeats with target paces/HR zones, Recoveries, Cooldown) now appear automatically inside the **native Apple Watch Workout app** on your wrist!
5. *(Alternative / Offline)* From any workout card in StrideForge, tap **`.FIT`** to export a binary Garmin/WorkOutDoors workout file, or tap **Watch Card** for the exact steps & Treadmill `km/h` settings.

---

## 2. Automatic Apple Health Pull (Health Auto Export Webhook)

To stream your runs, cross-sport workouts (Padel, Gym, Cycling, etc.), HRV, Resting HR, Sleep, and VO2 Max straight to StrideForge:

1. Install **Health Auto Export** on your iPhone.
2. Go to **Automations → + → REST API**:
   - **URL:** `http://192.168.0.50:8090/api/v1/ingest/health-auto-export` *(or your Tailscale / HTTPS URL — copy directly from StrideForge Settings)*
   - **Headers:** Key `X-API-Key` → Value `YOUR_API_TOKEN` *(or `Authorization: Bearer YOUR_API_TOKEN`)*
   - **Export Format:** JSON (Version 2)
   - **Select Data:**
     - **Workouts** (enable Route, Heart Rate, and Splits/Metadata)
     - **Health Metrics:** Heart Rate Variability (SDNN), Resting Heart Rate, Sleep Analysis, VO2 Max, Body Mass
   - **Sync Cadence:** Enable automatic background sync (e.g., hourly + shortcut trigger after finishing a workout).
3. Tap **Manual Export** once to verify StrideForge receives your recent workouts and biometrics!

> **Tip:** You can also enable **Pull Activities & Wellness** during Intervals.icu sync in StrideForge if Intervals Companion is already uploading your Watch workouts to Intervals.icu.

---

## 3. Historical Backfill (Apple Health `export.xml` / `.zip` or `.GPX`/`.FIT`)

To let StrideForge gauge your baseline fitness immediately from months of past Apple Watch runs:

1. On iPhone, open the **Health** app → tap your **Profile icon** (top right) → **Export All Health Data**.
2. AirDrop or save `export.zip` (or extracted `export.xml`).
3. Open **StrideForge → Activities → Import Data** and drop `export.zip`, `export.xml`, or individual `.gpx` / `.fit` files.
4. StrideForge streams the file safely, imports your historical runs & biometrics, and calculates your **VDOT, Rolling Weekly Volume, ACWR Baseline, and Recommended Plan Settings**.

---

## 4. iOS Shortcut Quick-Log (Optional Backup)

Create a simple iOS Shortcut calling `POST http://<YOUR_SERVER>:8090/api/v1/shortcuts/log-run` with header `X-API-Key: YOUR_API_TOKEN` and JSON body:

```json
{
  "distance_km": 8.0,
  "duration_min": 42.5,
  "avg_hr": 154,
  "rpe": 6,
  "feel": "good",
  "notes": "Felt smooth"
}
```
