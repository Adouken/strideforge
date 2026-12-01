import { api } from "../api.js";
import { esc, fmtDate } from "../format.js";

export function renderSettings(root, dash, ctx) {
  const p = dash.profile || {};
  const origin = window.location.origin;
  const shortcutHealthUrl = `${origin}/api/v1/shortcuts/health-sync`;
  const shortcutSyncUrl = `${origin}/api/v1/shortcuts/sync-now`;
  const shortcutWorkoutUrl = `${origin}/api/v1/shortcuts/log-workout`;
  const haeUrl = `${origin}/api/v1/ingest/health-auto-export`;
  const pullMin = Number(p.intervals_auto_pull_minutes ?? 60);

  root.innerHTML = `
    <div class="grid-2">
      <div class="glass-card">
        <div class="card-head"><div class="card-title">Athlete &amp; Watch Target Settings</div></div>
        <form id="settings-profile-form" class="stack-form">
          <div class="form-row">
            <label class="field">
              <span>Athlete Name</span>
              <input type="text" name="name" value="${esc(p.name || "Runner")}" />
            </label>
            <label class="field">
              <span>Distance / Pace Units</span>
              <select name="unit_system">
                <option value="km" ${p.unit_system === "km" ? "selected" : ""}>Metric (km &amp; min/km)</option>
                <option value="mi" ${p.unit_system === "mi" ? "selected" : ""}>Imperial (mi &amp; min/mi)</option>
              </select>
            </label>
          </div>
          <div class="form-row">
            <label class="field">
              <span>Max Heart Rate (bpm)</span>
              <input type="number" name="max_hr" min="120" max="230" value="${p.max_hr || 190}" />
            </label>
            <label class="field">
              <span>Resting Heart Rate (bpm)</span>
              <input type="number" name="resting_hr" min="30" max="110" value="${p.resting_hr || 56}" />
            </label>
          </div>
          <div class="form-row">
            <label class="field">
              <span>Easy Run Watch Target Mode</span>
              <select name="easy_target_mode">
                <option value="pace_cap" ${p.easy_target_mode === "pace_cap" ? "selected" : ""}>Pace Range (Runna Default)</option>
                <option value="hr_zone2" ${p.easy_target_mode === "hr_zone2" ? "selected" : ""}>Heart Rate Zone 2</option>
                <option value="open" ${p.easy_target_mode === "open" ? "selected" : ""}>Open / Feel</option>
              </select>
            </label>
            <label class="field">
              <span>Treadmill Default Incline (%)</span>
              <input type="number" name="treadmill_incline_pct" step="0.5" min="0" max="15" value="${p.treadmill_incline_pct ?? 1.0}" />
            </label>
          </div>
          <div class="form-row">
            <label class="field">
              <span>Current VDOT (Changing repaces future plan workouts)</span>
              <input type="number" name="current_vdot" step="0.5" min="20" max="85" value="${p.current_vdot}" />
            </label>
            <label class="field">
              <span>Sleep Goal (hours / night)</span>
              <input type="number" name="sleep_target_hours" step="0.5" min="4" max="12" value="${p.sleep_target_hours ?? 7.5}" />
            </label>
          </div>
          <label class="field">
            <span>Default Strength Equipment</span>
            <select name="strength_equipment">
              <option value="bodyweight" ${p.strength_equipment === "bodyweight" ? "selected" : ""}>At Home — Bodyweight Only</option>
              <option value="dumbbells" ${!p.strength_equipment || p.strength_equipment === "dumbbells" ? "selected" : ""}>At Home — Dumbbells &amp; Bands</option>
              <option value="gym" ${p.strength_equipment === "gym" ? "selected" : ""}>Full Gym</option>
            </select>
          </label>
          <button type="submit" class="btn btn-primary btn-full">Save Athlete Preferences</button>
        </form>
      </div>

      <div class="glass-card">
        <div class="card-head">
          <div>
            <div class="card-title">Intervals.icu ↔ Apple Watch Bridge</div>
            <div class="card-sub">100% Free two-way Watch sync via Intervals Companion (runs, HR, splits, wellness)</div>
          </div>
          <span class="badge ${p.intervals_configured ? "badge-emerald" : "badge-muted"}">${p.intervals_configured ? "Configured" : "Not Set"}</span>
        </div>
        <form id="settings-intervals-form" class="stack-form">
          <div class="form-row">
            <label class="field">
              <span>Intervals Athlete ID</span>
              <input type="text" name="intervals_athlete_id" value="${esc(p.intervals_athlete_id || "0")}" placeholder="0 (auto)" />
            </label>
            <label class="field">
              <span>Sync Window (days ahead)</span>
              <input type="number" name="intervals_sync_days" min="3" max="42" value="${p.intervals_sync_days || 14}" />
            </label>
          </div>
          <div class="form-row">
            <label class="field">
              <span>Auto-Pull Interval</span>
              <select name="intervals_auto_pull_minutes">
                <option value="0" ${pullMin === 0 ? "selected" : ""}>Off (Manual / Shortcut only)</option>
                <option value="15" ${pullMin === 15 ? "selected" : ""}>Every 15 minutes</option>
                <option value="30" ${pullMin === 30 ? "selected" : ""}>Every 30 minutes</option>
                <option value="60" ${pullMin === 60 ? "selected" : ""}>Every 60 minutes (Default)</option>
                <option value="180" ${pullMin === 180 ? "selected" : ""}>Every 3 hours</option>
                <option value="360" ${pullMin === 360 ? "selected" : ""}>Every 6 hours</option>
              </select>
            </label>
            <label class="field">
              <span>Intervals.icu API Key ${p.intervals_configured ? "(blank keeps existing)" : ""}</span>
              <input type="password" name="intervals_api_key" placeholder="Paste API key from Intervals.icu" />
            </label>
          </div>
          <label class="field-check">
            <input type="checkbox" name="intervals_auto_sync" ${p.intervals_auto_sync ? "checked" : ""} />
            <span>Auto-push workouts on plan create / reschedule / adaptation</span>
          </label>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <button type="submit" class="btn btn-primary" style="flex:1;">Save Bridge</button>
            <button type="button" class="btn" id="btn-test-icu">Test Connection</button>
            <button type="button" class="btn btn-indigo" id="btn-sync-icu-now">↻ Sync Now</button>
          </div>
          ${p.last_intervals_sync_at ? `<div class="muted" style="font-size:12px;">Last synced: ${fmtDate(p.last_intervals_sync_at)}</div>` : ""}
        </form>
      </div>
    </div>

    <div class="grid-2">
      <div class="glass-card">
        <div class="card-head">
          <div>
            <div class="card-title">Free Apple Shortcuts Automation (£0)</div>
            <div class="card-sub">Built-in iOS Shortcuts — zero paid apps required</div>
          </div>
          ${p.last_shortcut_sync_at ? `<span class="badge badge-emerald">Last Sync ${fmtDate(p.last_shortcut_sync_at)}</span>` : ""}
        </div>
        <div class="list-stack">
          <div>
            <div class="kpi-label" style="margin-bottom:4px;">1. Morning Vitals (HRV, RHR, Sleep, Weight)</div>
            <div style="display:flex;gap:8px;align-items:center;">
              <div class="code-box" style="flex:1;overflow-x:auto;">${esc(shortcutHealthUrl)}</div>
              <button type="button" class="btn btn-sm btn-copy-url" data-copy-url="${esc(shortcutHealthUrl)}">Copy</button>
            </div>
          </div>
          <div>
            <div class="kpi-label" style="margin-bottom:4px;">2. After Workout Ended (Auto-Pull Watch Run)</div>
            <div style="display:flex;gap:8px;align-items:center;">
              <div class="code-box" style="flex:1;overflow-x:auto;">${esc(shortcutSyncUrl)}</div>
              <button type="button" class="btn btn-sm btn-copy-url" data-copy-url="${esc(shortcutSyncUrl)}">Copy</button>
            </div>
          </div>
          <div>
            <div class="kpi-label" style="margin-bottom:4px;">3. Quick-Log Ad-Hoc Session (Padel, Run, Gym)</div>
            <div style="display:flex;gap:8px;align-items:center;">
              <div class="code-box" style="flex:1;overflow-x:auto;">${esc(shortcutWorkoutUrl)}</div>
              <button type="button" class="btn btn-sm btn-copy-url" data-copy-url="${esc(shortcutWorkoutUrl)}">Copy</button>
            </div>
          </div>
          <div class="muted" style="font-size:12px;">
            Set Shortcut Method to <code>POST</code> with header <code>X-API-Key: YOUR_API_TOKEN</code> (matching <code>API_TOKEN</code> in Unraid/<code>.env</code>). Missing fields or blank Apple Health samples are ignored gracefully.
          </div>
          <details style="font-size:12px;">
            <summary class="muted" style="cursor:pointer;">Optional: Health Auto Export (Paid App)</summary>
            <div style="margin-top:8px;display:flex;gap:8px;align-items:center;">
              <div class="code-box" style="flex:1;overflow-x:auto;">${esc(haeUrl)}</div>
              <button type="button" class="btn btn-sm btn-copy-url" data-copy-url="${esc(haeUrl)}">Copy</button>
            </div>
            ${p.last_hae_webhook_at ? `<div class="muted" style="margin-top:4px;">Last Health Auto Export push: ${fmtDate(p.last_hae_webhook_at)}</div>` : ""}
          </details>
        </div>
      </div>

      <div class="glass-card">
        <div class="card-head">
          <div class="card-title">System, Security &amp; Backups</div>
          <span class="badge badge-emerald">AES-256-GCM Encrypted</span>
        </div>
        <div class="list-stack">
          <div class="muted" style="font-size:13px;">
            Health, biometric, activity &amp; API key fields are encrypted at rest with <b>${esc(p.encryption?.algorithm || "AES-256-GCM")}</b> (Key: <code>${esc(p.encryption?.key_source || "APP_PASSPHRASE")}</code>). SQLite runs in WAL mode with 14-day rolling encrypted backups in <code>/data/backups</code>.
          </div>
          <div style="display:flex;gap:10px;flex-wrap:wrap;">
            <button class="btn btn-sm" id="btn-backup-now">Create Hot Backup Now</button>
            <button class="btn btn-danger btn-sm" id="btn-logout">Lock / Sign Out</button>
          </div>
        </div>
      </div>
    </div>
  `;

  root.querySelector("#settings-profile-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    try {
      await api.updateSettings({
        name: fd.get("name"),
        unit_system: fd.get("unit_system"),
        max_hr: Number(fd.get("max_hr")),
        resting_hr: Number(fd.get("resting_hr")),
        easy_target_mode: fd.get("easy_target_mode"),
        treadmill_incline_pct: Number(fd.get("treadmill_incline_pct")),
        strength_equipment: fd.get("strength_equipment"),
        sleep_target_hours: Number(fd.get("sleep_target_hours") || 7.5),
        current_vdot: Number(fd.get("current_vdot")),
      });
      ctx.showToast("Athlete preferences saved");
      await ctx.refreshDashboard();
    } catch (err) {
      ctx.showToast(err.message);
    }
  });

  root.querySelector("#settings-intervals-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const body = {
      intervals_athlete_id: fd.get("intervals_athlete_id") || "0",
      intervals_sync_days: Number(fd.get("intervals_sync_days") || 14),
      intervals_auto_pull_minutes: Number(fd.get("intervals_auto_pull_minutes") ?? 60),
      intervals_auto_sync: fd.get("intervals_auto_sync") === "on",
    };
    const key = String(fd.get("intervals_api_key") || "").trim();
    if (key) body.intervals_api_key = key;
    try {
      await api.updateSettings(body);
      ctx.showToast("Intervals.icu settings saved");
      await ctx.refreshDashboard();
    } catch (err) {
      ctx.showToast(err.message);
    }
  });

  root.querySelector("#btn-test-icu").addEventListener("click", async () => {
    const form = root.querySelector("#settings-intervals-form");
    const aid = form.intervals_athlete_id.value || "0";
    const key = form.intervals_api_key.value.trim();
    if (!key) {
      ctx.showToast("Paste your Intervals.icu API key in the box first to test");
      return;
    }
    try {
      const res = await api.testIntervals({ athlete_id: aid, api_key: key });
      ctx.showToast(res.ok ? `Connected as ${res.name} (${res.athlete_id})` : `Failed: ${res.error}`);
    } catch (err) {
      ctx.showToast(err.message);
    }
  });

  root.querySelector("#btn-sync-icu-now").addEventListener("click", async () => {
    try {
      const res = await api.syncIntervals(true, true);
      ctx.showToast(`Pulled ${res.pull?.activities_created ?? 0} runs · Pushed ${res.push?.pushed ?? 0} workouts`);
      await ctx.refreshDashboard();
    } catch (err) {
      ctx.showToast(err.message);
    }
  });

  root.querySelectorAll(".btn-copy-url").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(btn.dataset.copyUrl || "");
        ctx.showToast("Endpoint URL copied");
      } catch {
        ctx.showToast(btn.dataset.copyUrl || "");
      }
    });
  });

  root.querySelector("#btn-backup-now").addEventListener("click", async () => {
    const res = await api.triggerBackup();
    ctx.showToast(`Backup saved: ${res.backup_file}`);
  });

  root.querySelector("#btn-logout").addEventListener("click", async () => {
    await api.logout();
    window.dispatchEvent(new CustomEvent("strideforge:unauthorized"));
  });
}
