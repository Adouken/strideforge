import { api } from "./api.js";
import { renderHRSeriesSVG, renderHRZonesBarHTML, renderSplitsTableHTML } from "./charts.js";
import { renderExerciseDiagramSVG } from "./exercise_diagrams.js";
import {
  esc,
  fmtDate,
  fmtDist,
  fmtDistFromMeters,
  fmtDuration,
  fmtPace,
  fmtPaceRange,
  getAppVersion,
  parseTimeToSeconds,
  sportIcon,
  state,
  todayISO,
  workoutBadge,
} from "./format.js";
import { renderToday } from "./views/today.js";
import { renderPlan } from "./views/plan.js";
import { renderActivities } from "./views/activities.js";
import { renderAnalytics } from "./views/analytics.js";
import { renderCoach } from "./views/coach.js";
import { renderSettings } from "./views/settings.js";

const TAB_TITLES = {
  today: "Today",
  plan: "Training Plan",
  activities: "Activities & Apple Health",
  fitness: "Fitness, Load & Shoes",
  coach: "Adaptive Coach",
  settings: "Settings & Integrations",
};

let currentTab = "today";
let activeModalTimer = null;
let currentStateVersion = null;
let lastVersionCheckMs = 0;

function stopModalTimer() {
  if (activeModalTimer) {
    clearInterval(activeModalTimer);
    activeModalTimer = null;
  }
}

export function showToast(msg) {
  const box = document.getElementById("toast-container");
  const el = document.createElement("div");
  el.className = "toast";
  el.textContent = msg;
  box.appendChild(el);
  setTimeout(() => el.remove(), 3400);
}

export function openModal(title, htmlContent, onMount) {
  document.getElementById("modal-title").textContent = title;
  const body = document.getElementById("modal-body");
  body.innerHTML = htmlContent;
  document.getElementById("modal-backdrop").classList.remove("hidden");
  if (typeof onMount === "function") onMount(body);
}

export function closeModal() {
  stopModalTimer();
  document.getElementById("modal-backdrop").classList.add("hidden");
  document.getElementById("modal-body").innerHTML = "";
}

export function applyTheme() {
  document.documentElement.setAttribute("data-theme", state.theme);
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute("content", state.theme === "dark" ? "#0B0E14" : "#F3F5F9");
}

function updateNavActive() {
  document.querySelectorAll("[data-tab]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === currentTab);
  });
  document.getElementById("topbar-title").textContent = TAB_TITLES[currentTab] || "StrideForge";
}

export async function refreshDashboard() {
  state.activities = null;
  state.analytics = null;
  const dash = await api.getDashboard();
  state.dashboard = dash;
  currentStateVersion = dash.state_version || currentStateVersion;

  const planLbl = dash.plan ? `${dash.plan.name}` : "No Active Plan";
  document.getElementById("sidebar-plan-label").textContent = planLbl;

  const r = dash.readiness || {};
  document.getElementById("topbar-readiness-pill").textContent = `Readiness ${Math.round(r.readiness_score ?? 80)} · ACWR ${Number(r.acwr ?? 1).toFixed(2)}`;

  const u = dash.profile?.unit_system || "km";
  const uBtnSide = document.getElementById("btn-unit-sidebar");
  const uBtnTop = document.getElementById("btn-unit-top");
  if (uBtnSide) uBtnSide.textContent = u;
  if (uBtnTop) uBtnTop.textContent = u;

  await renderCurrentTab();
}

async function checkForUpdatesAndRefresh({ force = false } = {}) {
  const shell = document.getElementById("app-shell");
  if (!shell || shell.classList.contains("hidden")) return;
  const now = Date.now();
  if (!force && now - lastVersionCheckMs < 3000) return;
  lastVersionCheckMs = now;
  try {
    const res = await api.getStateVersion();
    if (res?.version && res.version !== currentStateVersion) {
      await refreshDashboard();
    }
  } catch {
    // Ignore transient network check errors
  }
}

async function manualRefresh() {
  const btns = [
    document.getElementById("btn-refresh-top"),
    document.getElementById("btn-refresh-sidebar"),
  ].filter(Boolean);
  btns.forEach((b) => (b.disabled = true));
  try {
    await refreshDashboard();
    showToast("Page refreshed");
  } catch (err) {
    showToast(err.message || "Refresh failed");
  } finally {
    btns.forEach((b) => (b.disabled = false));
  }
}

export async function navigateTo(tab) {
  currentTab = tab;
  updateNavActive();
  await renderCurrentTab();
  checkForUpdatesAndRefresh();
}

async function renderCurrentTab() {
  const root = document.getElementById("view-root");
  if (!state.dashboard) {
    root.innerHTML = `<div class="glass-card muted">Loading…</div>`;
    return;
  }
  const dash = state.dashboard;
  const ctx = {
    refreshDashboard,
    openModal,
    closeModal,
    showToast,
    navigateTo,
    openPlanWizardModal,
    openLogWorkoutModal,
    openWatchCardModal,
    openStrengthSessionModal,
    openHealthCheckinModal,
    openActivityDetailModal,
    openRescheduleWorkoutModal,
  };
  if (currentTab === "today") return renderToday(root, dash, ctx);
  if (currentTab === "plan") return renderPlan(root, dash, ctx);
  if (currentTab === "activities") return renderActivities(root, dash, ctx);
  if (currentTab === "fitness") return renderAnalytics(root, dash, ctx);
  if (currentTab === "coach") return renderCoach(root, dash, ctx);
  if (currentTab === "settings") return renderSettings(root, dash, ctx);
}

export function openLogWorkoutModal(presetWorkout = null) {
  const dash = state.dashboard;
  const shoes = (dash?.shoes || []).filter((s) => !s.retired);
  const shoeOpts = [
    `<option value="">Default Shoe</option>`,
    ...shoes.map((s) => `<option value="${esc(s.id)}">${esc(s.name)} (${s.total_km} km)</option>`),
  ].join("");

  const defDist = presetWorkout?.planned_distance_km || 6.0;
  const defDur = presetWorkout?.planned_duration_min || 35;
  const defDate = presetWorkout?.scheduled_date || todayISO();
  const defName = presetWorkout?.title || "Afternoon Run";

  const quickPresets = [
    { key: "padel60", label: "🎾 Padel 60m", sport: "padel", name: "Padel Match (60m)", dist: 0, dur: 60, rpe: 6, indoor: false },
    { key: "padel90", label: "🎾 Padel 90m", sport: "padel", name: "Padel Match (90m)", dist: 0, dur: 90, rpe: 7, indoor: false },
    { key: "easy5k", label: "🏃 Easy 5K", sport: "running", name: "Easy 5K Run", dist: 5.0, dur: 30, rpe: 4, indoor: false },
    { key: "tread30", label: "🎚 Treadmill 30m", sport: "running", name: "Treadmill 30m Run", dist: 5.0, dur: 30, rpe: 5, indoor: true },
    { key: "gym45", label: "🏋️ Gym 45m", sport: "strength", name: "Gym Strength Session", dist: 0, dur: 45, rpe: 6, indoor: true },
  ];
  const presetHtml = !presetWorkout
    ? `
      <div>
        <div class="kpi-label" style="margin-bottom:6px;">Quick Presets</div>
        <div class="weekday-chips">
          ${quickPresets.map((pr) => `<button type="button" class="chip-toggle btn-wo-preset" data-preset="${pr.key}">${pr.label}</button>`).join("")}
        </div>
      </div>
    `
    : "";

  openModal(
    presetWorkout ? `Log Run · ${presetWorkout.title}` : "Log Running or Cross-Sport Session",
    `
    <form id="log-activity-form" class="stack-form">
      ${presetHtml}
      <div class="form-row">
        <label class="field">
          <span>Sport</span>
          <select name="sport_type">
            <option value="running" selected>Running</option>
            <option value="padel">Padel</option>
            <option value="tennis">Tennis</option>
            <option value="cycling">Cycling</option>
            <option value="strength">Strength / Gym</option>
            <option value="hiit">HIIT</option>
            <option value="swimming">Swimming</option>
            <option value="walking">Walking</option>
          </select>
        </label>
        <label class="field">
          <span>Date</span>
          <input type="date" name="local_date" value="${esc(defDate)}" required />
        </label>
      </div>
      <label class="field">
        <span>Session Title</span>
        <input type="text" name="name" value="${esc(defName)}" required />
      </label>
      <div class="form-row">
        <label class="field">
          <span>Distance (km)</span>
          <input type="number" name="distance_km" step="0.01" min="0" value="${defDist}" required />
        </label>
        <label class="field">
          <span>Duration (minutes)</span>
          <input type="number" name="duration_min" step="0.5" min="1" value="${defDur}" required />
        </label>
      </div>
      <div class="muted num" id="log-pace-preview" style="font-size:12px;margin-top:-6px;"></div>
      <div class="form-row">
        <label class="field">
          <span>Average HR (bpm, optional)</span>
          <input type="number" name="avg_hr" min="50" max="225" placeholder="e.g. 152" />
        </label>
        <label class="field">
          <span>RPE (1 Easy – 10 Max)</span>
          <input type="number" name="rpe" min="1" max="10" placeholder="e.g. 6" />
        </label>
      </div>
      <div class="form-row">
        <label class="field">
          <span>How did it feel?</span>
          <select name="feel">
            <option value="">Not specified</option>
            <option value="great">Great</option>
            <option value="good" selected>Good</option>
            <option value="ok">OK</option>
            <option value="tired">Tired</option>
            <option value="sore">Sore / Heavy</option>
          </select>
        </label>
        <label class="field">
          <span>Leg Soreness (0–5, optional)</span>
          <input type="number" name="soreness_score" min="0" max="5" placeholder="0 Fresh – 5 Heavy" />
        </label>
      </div>
      <label class="field">
        <span>Running Shoe</span>
        <select name="shoe_id">${shoeOpts}</select>
      </label>
      <label class="field-check">
        <input type="checkbox" name="is_indoor" ${presetWorkout?.treadmill_mode ? "checked" : ""} />
        <span>Indoor / Treadmill session</span>
      </label>
      <label class="field">
        <span>Notes</span>
        <textarea name="notes" rows="2" placeholder="Conditions, legs, splits..."></textarea>
      </label>
      <button type="submit" class="btn btn-primary btn-full">Save Activity &amp; Re-Evaluate Plan</button>
    </form>
    `,
    (box) => {
      const form = box.querySelector("#log-activity-form");
      const paceEl = box.querySelector("#log-pace-preview");
      const updatePacePreview = () => {
        const sport = form.sport_type.value;
        const dist = Number(form.distance_km.value || 0);
        const dur = Number(form.duration_min.value || 0);
        if (sport === "running" && dist > 0 && dur > 0) {
          paceEl.textContent = `Est. Pace: ${fmtPace((dur * 60) / dist)}`;
          paceEl.classList.remove("hidden");
        } else {
          paceEl.textContent = "";
          paceEl.classList.add("hidden");
        }
      };
      form.sport_type.addEventListener("change", updatePacePreview);
      form.distance_km.addEventListener("input", updatePacePreview);
      form.duration_min.addEventListener("input", updatePacePreview);
      updatePacePreview();

      const byKey = new Map(quickPresets.map((p) => [p.key, p]));
      box.querySelectorAll(".btn-wo-preset").forEach((btn) => {
        btn.addEventListener("click", () => {
          const pr = byKey.get(btn.dataset.preset);
          if (!pr) return;
          box.querySelectorAll(".btn-wo-preset").forEach((b) => b.classList.toggle("active", b === btn));
          form.sport_type.value = pr.sport;
          form.name.value = pr.name;
          form.distance_km.value = String(pr.dist);
          form.duration_min.value = String(pr.dur);
          form.rpe.value = String(pr.rpe);
          form.is_indoor.checked = pr.indoor;
          updatePacePreview();
        });
      });

      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        const fd = new FormData(e.target);
        const rawSore = String(fd.get("soreness_score") ?? "").trim();
        try {
          await api.createActivity({
            sport_type: fd.get("sport_type"),
            local_date: fd.get("local_date"),
            name: fd.get("name"),
            distance_km: Number(fd.get("distance_km") || 0),
            duration_min: Number(fd.get("duration_min") || 1),
            avg_hr: fd.get("avg_hr") ? Number(fd.get("avg_hr")) : null,
            rpe: fd.get("rpe") ? Number(fd.get("rpe")) : null,
            soreness_score: rawSore !== "" ? Number(rawSore) : null,
            feel: fd.get("feel") || null,
            shoe_id: fd.get("shoe_id") || null,
            matched_workout_id: presetWorkout?.id || null,
            is_indoor: fd.get("is_indoor") === "on",
            notes: fd.get("notes") || "",
          });
          state.activities = null;
          closeModal();
          showToast("Activity logged & plan evaluated");
          await refreshDashboard();
        } catch (err) {
          showToast(err.message);
        }
      });
    }
  );
}

export async function openActivityDetailModal(activityId) {
  let act = null;
  try {
    act = await api.getActivity(activityId);
  } catch (err) {
    showToast(err.message || "Failed to load workout metrics");
    return;
  }

  const dash = state.dashboard || {};
  const profile = dash.profile || {};
  const shoes = dash.shoes || [];
  const shoeOpts = [
    `<option value="">None</option>`,
    ...shoes.map((s) => `<option value="${esc(s.id)}" ${act.shoe_id === s.id ? "selected" : ""}>${esc(s.name)}</option>`),
  ].join("");

  const cadVal = act.avg_cadence ? (act.avg_cadence < 120 ? Math.round(act.avg_cadence * 2) : Math.round(act.avg_cadence)) : null;
  const isIcu = String(act.external_uid || "").startsWith("icu-");
  const hasSplits = Array.isArray(act.splits) && act.splits.length > 0;
  const hasLaps = Array.isArray(act.laps) && act.laps.length > 0;
  const showSplitTabs = hasSplits && hasLaps && JSON.stringify(act.splits) !== JSON.stringify(act.laps);
  let activeSplitMode = hasSplits ? "splits" : "laps";

  const metricsGrid = `
    <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(108px,1fr));gap:10px;">
      ${act.distance_m > 0 ? `<div class="row-item" style="padding:10px 12px;flex-direction:column;align-items:flex-start;gap:2px;"><span class="kpi-label">Distance</span><span class="num" style="font-size:17px;font-weight:700;">${fmtDistFromMeters(act.distance_m, { decimals: 2 })}</span></div>` : ""}
      <div class="row-item" style="padding:10px 12px;flex-direction:column;align-items:flex-start;gap:2px;"><span class="kpi-label">Time</span><span class="num" style="font-size:17px;font-weight:700;">${fmtDuration(act.duration_s)}</span></div>
      ${act.avg_pace_sec_km ? `<div class="row-item" style="padding:10px 12px;flex-direction:column;align-items:flex-start;gap:2px;"><span class="kpi-label">Avg Pace</span><span class="num emerald" style="font-size:17px;font-weight:700;">${fmtPace(act.avg_pace_sec_km)}</span></div>` : ""}
      ${act.avg_hr ? `<div class="row-item" style="padding:10px 12px;flex-direction:column;align-items:flex-start;gap:2px;"><span class="kpi-label">Avg / Max HR</span><span class="num" style="font-size:17px;font-weight:700;">${Math.round(act.avg_hr)}${act.max_hr ? ` / ${Math.round(act.max_hr)}` : ""} <span class="muted" style="font-size:11px;">bpm</span></span></div>` : ""}
      ${act.elevation_gain_m ? `<div class="row-item" style="padding:10px 12px;flex-direction:column;align-items:flex-start;gap:2px;"><span class="kpi-label">Elevation</span><span class="num" style="font-size:17px;font-weight:700;">+${Math.round(act.elevation_gain_m)} m</span></div>` : ""}
      ${cadVal ? `<div class="row-item" style="padding:10px 12px;flex-direction:column;align-items:flex-start;gap:2px;"><span class="kpi-label">Cadence</span><span class="num" style="font-size:17px;font-weight:700;">${cadVal} spm</span></div>` : ""}
      ${act.active_kcal ? `<div class="row-item" style="padding:10px 12px;flex-direction:column;align-items:flex-start;gap:2px;"><span class="kpi-label">Calories</span><span class="num" style="font-size:17px;font-weight:700;">${Math.round(act.active_kcal)} kcal</span></div>` : ""}
      <div class="row-item" style="padding:10px 12px;flex-direction:column;align-items:flex-start;gap:2px;"><span class="kpi-label">Load</span><span class="num indigo" style="font-size:17px;font-weight:700;">${Math.round(act.training_load)}</span></div>
    </div>
  `;

  const mw = act.matched_workout;
  const matchedCard = mw
    ? `
      <div style="border:1px solid rgba(16,185,129,0.28);background:rgba(16,185,129,0.06);border-radius:12px;padding:10px 12px;display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
        <div>
          <div style="font-size:12px;font-weight:700;">Matched Plan: ${esc(mw.title)}</div>
          <div class="row-sub" style="margin-top:2px;">
            <span>Target ${mw.planned_distance_km > 0 ? fmtDist(mw.planned_distance_km) : ""} @ ${esc(fmtPaceRange(mw.target_pace_fast_sec_km, mw.target_pace_slow_sec_km))}</span>
            ${
              act.pace_delta_pct !== null && act.pace_delta_pct !== undefined
                ? `<span class="num">${act.pace_delta_pct <= 0 ? `${Math.abs(act.pace_delta_pct).toFixed(1)}% faster` : `+${act.pace_delta_pct.toFixed(1)}% slower`}</span>`
                : ""
            }
          </div>
        </div>
        ${act.compliance_score ? `<span class="badge badge-emerald num">${Math.round(act.compliance_score)}% match</span>` : ""}
      </div>
    `
    : "";

  const initialSplitsList = activeSplitMode === "splits" ? act.splits : act.laps;
  const splitsTableHtml = initialSplitsList?.length
    ? renderSplitsTableHTML(initialSplitsList, act.hr_zones_breakdown)
    : `<div class="muted" style="font-size:12px;">${isIcu ? "No per-km split stream pulled yet — tap Refresh Splits &amp; HR below." : "No per-km split breakdown recorded for this session."}</div>`;

  openModal(
    `${sportIcon(act.sport_type)} ${act.name}`,
    `
    <div class="list-stack">
      <div class="row-sub">
        <span>${fmtDate(act.local_date)}</span>
        <span class="badge badge-muted">${esc(act.sport_type)}</span>
        <span class="badge badge-muted">${esc(act.source.replaceAll("_", " "))}</span>
        ${act.is_indoor ? `<span class="badge badge-indigo">Indoor / Treadmill</span>` : ""}
      </div>
      ${metricsGrid}
      ${matchedCard}
      ${renderHRSeriesSVG(act.hr_series, act.avg_hr, act.max_hr)}
      ${renderHRZonesBarHTML(act.hr_zones_breakdown)}
      <div>
        <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-bottom:6px;">
          <div class="kpi-label">Splits &amp; Heart Rate per Km</div>
          <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
            ${
              showSplitTabs
                ? `<button type="button" class="chip-toggle btn-split-tab active" data-split-mode="splits">Per Km (${act.splits.length})</button>
                   <button type="button" class="chip-toggle btn-split-tab" data-split-mode="laps">Intervals (${act.laps.length})</button>`
                : ""
            }
            ${isIcu && profile.intervals_configured ? `<button type="button" class="btn btn-indigo btn-sm" id="btn-refresh-telemetry">↻ Refresh Splits &amp; HR</button>` : ""}
          </div>
        </div>
        <div id="act-splits-container">${splitsTableHtml}</div>
      </div>
      ${act.ai_debrief ? `<div class="insight-card" style="padding:10px 12px;font-size:13px;"><b>Coach Debrief:</b> ${esc(act.ai_debrief)}</div>` : ""}
      <form id="edit-act-form" class="stack-form" style="border-top:1px solid var(--border);padding-top:12px;">
        <div class="kpi-label">Post-Workout Check-In</div>
        <div class="form-row">
          <label class="field">
            <span>RPE (1–10)</span>
            <input type="number" name="rpe" min="1" max="10" value="${act.rpe ?? ""}" />
          </label>
          <label class="field">
            <span>Soreness (0–5)</span>
            <input type="number" name="soreness_score" min="0" max="5" value="${act.soreness_score ?? ""}" />
          </label>
        </div>
        <div class="form-row">
          <label class="field">
            <span>Feel</span>
            <select name="feel">
              ${["", "great", "good", "ok", "tired", "sore"].map((f) => `<option value="${f}" ${act.feel === f ? "selected" : ""}>${f || "Unspecified"}</option>`).join("")}
            </select>
          </label>
          <label class="field">
            <span>Shoe</span>
            <select name="shoe_id">${shoeOpts}</select>
          </label>
        </div>
        <label class="field">
          <span>Notes</span>
          <textarea name="notes" rows="2">${esc(act.notes || "")}</textarea>
        </label>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <button type="submit" class="btn btn-primary" style="flex:1;">Save Check-In</button>
          <button type="button" class="btn btn-indigo" id="btn-gen-debrief">✦ Coach Debrief</button>
          <button type="button" class="btn btn-danger" id="btn-del-act">Delete</button>
        </div>
      </form>
    </div>
    `,
    (box) => {
      box.querySelectorAll(".btn-split-tab").forEach((btn) => {
        btn.addEventListener("click", () => {
          activeSplitMode = btn.dataset.splitMode;
          box.querySelectorAll(".btn-split-tab").forEach((b) => b.classList.toggle("active", b === btn));
          const list = activeSplitMode === "splits" ? act.splits : act.laps;
          box.querySelector("#act-splits-container").innerHTML = renderSplitsTableHTML(list, act.hr_zones_breakdown);
        });
      });

      box.querySelector("#btn-refresh-telemetry")?.addEventListener("click", async (e) => {
        const btn = e.currentTarget;
        btn.disabled = true;
        btn.textContent = "Pulling…";
        try {
          await api.refreshActivityTelemetry(act.id);
          state.activities = null;
          showToast("Updated splits & heart rate metrics");
          await openActivityDetailModal(act.id);
        } catch (err) {
          btn.disabled = false;
          btn.textContent = "↻ Refresh Splits & HR";
          showToast(err.message);
        }
      });

      box.querySelector("#edit-act-form").addEventListener("submit", async (e) => {
        e.preventDefault();
        const fd = new FormData(e.target);
        const rawSore = String(fd.get("soreness_score") ?? "").trim();
        try {
          await api.updateActivity(act.id, {
            rpe: fd.get("rpe") ? Number(fd.get("rpe")) : null,
            soreness_score: rawSore !== "" ? Number(rawSore) : null,
            feel: fd.get("feel") || null,
            shoe_id: fd.get("shoe_id") || "",
            notes: fd.get("notes") || "",
          });
          closeModal();
          showToast("Activity updated");
          state.activities = null;
          await refreshDashboard();
        } catch (err) {
          showToast(err.message);
        }
      });

      box.querySelector("#btn-gen-debrief").addEventListener("click", async () => {
        try {
          const res = await api.coachDebrief(act.id);
          showToast(res.debrief);
          state.activities = null;
          await openActivityDetailModal(act.id);
        } catch (err) {
          showToast(err.message);
        }
      });

      box.querySelector("#btn-del-act").addEventListener("click", async () => {
        await api.deleteActivity(act.id);
        closeModal();
        showToast("Activity deleted");
        state.activities = null;
        await refreshDashboard();
      });
    }
  );
}

export async function openWatchCardModal(workoutId) {
  try {
    const card = await api.getWatchCard(workoutId);
    const stepRows = (card.steps || [])
      .map((st) => {
        if (st.repeat_count) {
          const inner = st.steps
            .map(
              (sub) => `
                <div class="row-item" style="padding:8px 10px;">
                  <div>
                    <div class="row-title">${esc(sub.label)}</div>
                    <div class="row-sub">${esc(sub.duration)} · ${esc(sub.target)}</div>
                  </div>
                  ${sub.treadmill ? `<span class="badge badge-indigo num">${sub.treadmill.kmh} km/h</span>` : ""}
                </div>
              `
            )
            .join("");
          return `
            <div style="border:1px solid var(--border-strong);border-radius:12px;padding:10px;">
              <div style="font-weight:700;font-size:12px;margin-bottom:6px;color:var(--violet);">REPEAT ${st.repeat_count}×</div>
              <div class="list-stack">${inner}</div>
            </div>
          `;
        }
        return `
          <div class="row-item" style="padding:9px 12px;">
            <div>
              <div class="row-title">${esc(st.label)}</div>
              <div class="row-sub">${esc(st.duration)} · ${esc(st.target)}</div>
            </div>
            ${st.treadmill ? `<span class="badge badge-indigo num">${st.treadmill.kmh} km/h</span>` : ""}
          </div>
        `;
      })
      .join("");

    openModal(
      `Apple Watch & Treadmill · ${card.title}`,
      `
      <div class="list-stack">
        <p class="muted" style="margin:0;font-size:12px;">${esc(card.apple_watch_tip)}</p>
        ${stepRows}
        <div>
          <div class="kpi-label" style="margin-bottom:6px;">Intervals.icu Workout Script</div>
          <div class="code-box">${esc(card.intervals_dsl)}</div>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <a class="btn btn-primary" href="/api/v1/workouts/${esc(card.workout_id)}/export.fit" download>⬇ Download .FIT</a>
          <button type="button" class="btn btn-indigo" id="btn-copy-dsl">Copy Intervals Script</button>
        </div>
      </div>
      `,
      (box) => {
        box.querySelector("#btn-copy-dsl").addEventListener("click", async () => {
          await navigator.clipboard.writeText(card.intervals_dsl || "");
          showToast("Workout script copied");
        });
      }
    );
  } catch (err) {
    showToast(err.message);
  }
}

function playTimerChime() {
  try {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return;
    const ac = new Ctx();
    [880, 1174].forEach((freq, idx) => {
      const osc = ac.createOscillator();
      const gain = ac.createGain();
      osc.type = "sine";
      osc.frequency.value = freq;
      gain.gain.setValueAtTime(0.08, ac.currentTime + idx * 0.16);
      gain.gain.exponentialRampToValueAtTime(0.001, ac.currentTime + idx * 0.16 + 0.18);
      osc.connect(gain);
      gain.connect(ac.destination);
      osc.start(ac.currentTime + idx * 0.16);
      osc.stop(ac.currentTime + idx * 0.16 + 0.2);
    });
  } catch {
    // AudioContext blocked or unsupported
  }
}

export async function openStrengthSessionModal(workoutId, initialEquipment = null) {
  const unit = state.dashboard?.profile?.unit_system || "km";
  const useLbs = unit === "mi";
  const wtUnit = useLbs ? "lb" : "kg";
  const toDisplayWt = (kg) => (kg === null || kg === undefined ? "" : String(Math.round((useLbs ? kg * 2.20462 : kg) * 2) / 2));
  const toKg = (dispVal) => {
    const num = Number(dispVal);
    if (!Number.isFinite(num) || num <= 0) return null;
    return useLbs ? Math.round((num / 2.20462) * 10) / 10 : Math.round(num * 10) / 10;
  };
  const parseDefaultReps = (repStr) => {
    const m = String(repStr || "").match(/\d+/);
    return m ? Number(m[0]) : 10;
  };

  let session;
  try {
    session = await api.getWorkoutSession(workoutId, initialEquipment || "");
  } catch (err) {
    showToast(err.message);
    return;
  }

  const existingById = new Map((session.existing_log?.exercises || []).map((ex) => [ex.exercise_id, ex]));
  const eqButtons = [
    ["bodyweight", "🏠 At Home (Bodyweight)"],
    ["dumbbells", "🏋️ Home Dumbbells"],
    ["gym", "🏢 Full Gym"],
  ]
    .map(
      ([k, lbl]) =>
        `<button type="button" class="chip-toggle btn-eq-mode ${session.equipment_mode === k ? "active" : ""}" data-eq="${k}">${lbl}</button>`
    )
    .join("");

  const renderSetRow = (exIdx, setIdx, ex, sData) => {
    const wtHtml = ex.weighted
      ? `<label style="display:flex;align-items:center;gap:4px;font-size:12px;">
           <input type="number" step="0.5" min="0" class="set-wt" data-ex="${exIdx}" data-set="${setIdx}" value="${esc(sData.weightDisp)}" placeholder="${wtUnit}" style="width:70px;padding:6px 8px;border-radius:8px;border:1px solid var(--border-strong);background:rgba(255,255,255,0.05);color:var(--text);" />
           <span class="muted">${wtUnit}</span>
         </label>`
      : "";
    return `
      <div class="set-row" style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;padding:6px 0;border-top:1px solid var(--border);">
        <span class="muted num" style="width:42px;font-size:12px;font-weight:700;">Set ${setIdx + 1}</span>
        ${wtHtml}
        <label style="display:flex;align-items:center;gap:4px;font-size:12px;">
          <input type="number" min="0" max="500" class="set-reps" data-ex="${exIdx}" data-set="${setIdx}" value="${sData.reps ?? ""}" placeholder="reps" style="width:62px;padding:6px 8px;border-radius:8px;border:1px solid var(--border-strong);background:rgba(255,255,255,0.05);color:var(--text);" />
          <span class="muted">${ex.hold_sec ? "s/reps" : "reps"}</span>
        </label>
        <label class="field-check" style="margin-left:auto;font-size:12px;">
          <input type="checkbox" class="set-done" data-ex="${exIdx}" data-set="${setIdx}" ${sData.done ? "checked" : ""} /> Done
        </label>
      </div>
    `;
  };

  const exercisesHtml = session.exercises
    .map((ex, exIdx) => {
      const prevLog = existingById.get(ex.exercise_id);
      const hist = ex.history;
      const defaultReps = parseDefaultReps(ex.reps);
      const preWt = hist?.last_weight_kg ?? null;
      const initialSets = prevLog?.sets?.length
        ? prevLog.sets.map((s) => ({ weightDisp: toDisplayWt(s.weight_kg), reps: s.reps ?? defaultReps, done: s.done !== false }))
        : Array.from({ length: ex.sets }, () => ({ weightDisp: toDisplayWt(preWt), reps: hist?.last_reps ?? defaultReps, done: true }));

      const histBadge = hist
        ? `<span class="badge badge-indigo num">Last: ${hist.last_weight_kg ? `${toDisplayWt(hist.last_weight_kg)} ${wtUnit} × ` : ""}${hist.last_reps ?? "—"} · PB: ${hist.best_weight_kg ? `${toDisplayWt(hist.best_weight_kg)} ${wtUnit}` : "BW"}</span>`
        : `<span class="badge badge-muted">${ex.sets} × ${esc(ex.reps)}</span>`;

      const timerTarget = ex.hold_sec || ex.rest_sec || 45;
      const thumbSvg = renderExerciseDiagramSVG(ex.exercise_id, {
        equipmentMode: session.equipment_mode,
        mode: "animate",
        compact: true,
      });
      const fullSvg = renderExerciseDiagramSVG(ex.exercise_id, {
        equipmentMode: session.equipment_mode,
        mode: "animate",
        compact: false,
      });
      const stepsHtml = (ex.steps || []).map((st) => `<li>${esc(st)}</li>`).join("");
      const musclesHtml = (ex.target_muscles || [])
        .map((m) => `<span class="badge badge-emerald">${esc(m)}</span>`)
        .join("");
      const videoUrl = `https://www.youtube.com/results?search_query=${encodeURIComponent(ex.video_query || `${ex.name} proper form tutorial`)}`;

      return `
        <div class="glass-card strength-ex-card" data-ex-idx="${exIdx}" style="padding:14px 16px;">
          <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:10px;flex-wrap:wrap;">
            <div style="display:flex;gap:12px;align-items:flex-start;flex:1;min-width:220px;">
              <button type="button" class="ex-thumb-btn" data-ex-idx="${exIdx}" title="Tap to expand form guide">
                ${thumbSvg}
              </button>
              <div style="min-width:0;">
                <div style="font-weight:700;font-size:14px;">${exIdx + 1}. ${esc(ex.name)}</div>
                <div class="row-sub">${esc(ex.muscle_group)} · Target ${ex.sets} × ${esc(ex.reps)}</div>
                <p class="muted" style="font-size:12px;margin:4px 0 0;">${esc(ex.cues)}</p>
              </div>
            </div>
            <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
              ${histBadge}
              <button type="button" class="btn btn-sm btn-toggle-guide" data-ex-idx="${exIdx}">👁 Form Guide</button>
              <button type="button" class="btn btn-sm btn-start-timer" data-sec="${timerTarget}">⏱ ${timerTarget}s</button>
            </div>
          </div>
          <div class="ex-guide-panel hidden" data-guide-idx="${exIdx}">
            <div class="ex-guide-stage" data-stage-idx="${exIdx}">${fullSvg}</div>
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px;">
              <div class="weekday-chips">
                <button type="button" class="chip-toggle btn-diag-mode active" data-ex-idx="${exIdx}" data-mode="animate">▶ Animate</button>
                <button type="button" class="chip-toggle btn-diag-mode" data-ex-idx="${exIdx}" data-mode="start">1 · Start</button>
                <button type="button" class="chip-toggle btn-diag-mode" data-ex-idx="${exIdx}" data-mode="end">2 · Peak</button>
              </div>
              <a class="btn btn-sm btn-indigo" href="${esc(videoUrl)}" target="_blank" rel="noopener noreferrer">▶ Watch Video Demo</a>
            </div>
            ${musclesHtml ? `<div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px;">${musclesHtml}</div>` : ""}
            ${stepsHtml ? `<ol style="margin:0 0 8px 18px;padding:0;font-size:12px;line-height:1.5;">${stepsHtml}</ol>` : ""}
            ${ex.common_mistake ? `<div style="font-size:12px;color:var(--amber);background:var(--amber-soft);padding:7px 10px;border-radius:8px;">⚠ <b>Watch out for:</b> ${esc(ex.common_mistake)}</div>` : ""}
          </div>
          <div class="sets-box" style="margin-top:8px;">${initialSets.map((s, sIdx) => renderSetRow(exIdx, sIdx, ex, s)).join("")}</div>
          <button type="button" class="btn btn-sm btn-add-set" data-ex-idx="${exIdx}" style="margin-top:8px;">+ Add Set</button>
        </div>
      `;
    })
    .join("");

  openModal(
    session.title,
    `
    <div class="list-stack">
      <div class="weekday-chips" style="justify-content:space-between;">
        <div class="weekday-chips">${eqButtons}</div>
      </div>

      <div class="insight-card" style="padding:10px 14px;display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
        <div>
          <div class="kpi-label">Rest / Hold Timer</div>
          <div id="sf-timer-readout" class="num" style="font-size:22px;font-weight:800;">0:45</div>
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;">
          ${[30, 45, 60, 90].map((sec) => `<button type="button" class="chip-toggle btn-timer-preset" data-sec="${sec}">${sec}s</button>`).join("")}
          <button type="button" class="btn btn-primary btn-sm" id="btn-timer-toggle">Start</button>
          <button type="button" class="btn btn-sm" id="btn-timer-reset">Reset</button>
        </div>
      </div>

      <form id="strength-session-form" class="stack-form">
        <div class="list-stack">${exercisesHtml}</div>
        <div class="form-row">
          <label class="field">
            <span>Duration (min)</span>
            <input type="number" name="duration_min" min="5" max="240" value="${session.existing_log?.duration_min || session.duration_min}" required />
          </label>
          <label class="field">
            <span>Effort RPE (1–10)</span>
            <input type="number" name="rpe" min="1" max="10" value="${session.existing_log?.rpe ?? 6}" />
          </label>
        </div>
        <label class="field">
          <span>Session Notes</span>
          <textarea name="notes" rows="2" placeholder="Weights felt solid, tight hip loosened up...">${esc(session.existing_log?.notes || "")}</textarea>
        </label>
        <button type="submit" class="btn btn-primary btn-full">Finish &amp; Save Workout</button>
      </form>
    </div>
    `,
    (box) => {
      let timerTotal = 45;
      let timerLeft = 45;
      const readout = box.querySelector("#sf-timer-readout");
      const toggleBtn = box.querySelector("#btn-timer-toggle");

      const updateTimerView = () => {
        const m = Math.floor(timerLeft / 60);
        const s = timerLeft % 60;
        readout.textContent = `${m}:${String(s).padStart(2, "0")}`;
      };

      const startTimer = (seconds) => {
        stopModalTimer();
        timerTotal = seconds;
        timerLeft = seconds;
        updateTimerView();
        toggleBtn.textContent = "Pause";
        activeModalTimer = setInterval(() => {
          timerLeft = Math.max(0, timerLeft - 1);
          updateTimerView();
          if (timerLeft === 0) {
            stopModalTimer();
            toggleBtn.textContent = "Start";
            playTimerChime();
            showToast("Timer finished!");
          }
        }, 1000);
      };

      box.querySelectorAll(".btn-timer-preset, .btn-start-timer").forEach((b) => {
        b.addEventListener("click", () => startTimer(Number(b.dataset.sec || 45)));
      });

      toggleBtn.addEventListener("click", () => {
        if (activeModalTimer) {
          stopModalTimer();
          toggleBtn.textContent = "Resume";
        } else {
          if (timerLeft <= 0) timerLeft = timerTotal;
          startTimer(timerLeft);
        }
      });

      box.querySelector("#btn-timer-reset").addEventListener("click", () => {
        stopModalTimer();
        timerLeft = timerTotal;
        updateTimerView();
        toggleBtn.textContent = "Start";
      });

      box.querySelectorAll(".btn-eq-mode").forEach((b) => {
        b.addEventListener("click", () => openStrengthSessionModal(workoutId, b.dataset.eq));
      });

      const toggleGuide = (exIdx) => {
        const panel = box.querySelector(`.ex-guide-panel[data-guide-idx="${exIdx}"]`);
        const btn = box.querySelector(`.btn-toggle-guide[data-ex-idx="${exIdx}"]`);
        if (!panel) return;
        const isHidden = panel.classList.toggle("hidden");
        if (btn) btn.textContent = isHidden ? "👁 Form Guide" : "Hide Guide";
      };

      box.querySelectorAll(".ex-thumb-btn, .btn-toggle-guide").forEach((el) => {
        el.addEventListener("click", () => toggleGuide(Number(el.dataset.exIdx)));
      });

      box.querySelectorAll(".btn-diag-mode").forEach((btn) => {
        btn.addEventListener("click", () => {
          const exIdx = Number(btn.dataset.exIdx);
          const mode = btn.dataset.mode || "animate";
          const ex = session.exercises[exIdx];
          if (!ex) return;
          box.querySelectorAll(`.btn-diag-mode[data-ex-idx="${exIdx}"]`).forEach((b) => {
            b.classList.toggle("active", b === btn);
          });
          const stage = box.querySelector(`.ex-guide-stage[data-stage-idx="${exIdx}"]`);
          if (stage) {
            stage.innerHTML = renderExerciseDiagramSVG(ex.exercise_id, {
              equipmentMode: session.equipment_mode,
              mode,
              compact: false,
            });
          }
        });
      });

      box.querySelectorAll(".btn-add-set").forEach((b) => {
        b.addEventListener("click", () => {
          const exIdx = Number(b.dataset.exIdx);
          const card = box.querySelector(`.strength-ex-card[data-ex-idx="${exIdx}"]`);
          const setsBox = card.querySelector(".sets-box");
          const nextIdx = setsBox.querySelectorAll(".set-row").length;
          const prevWt = setsBox.querySelector(".set-wt:last-of-type")?.value ?? "";
          const prevReps = setsBox.querySelector(".set-reps:last-of-type")?.value ?? "10";
          setsBox.insertAdjacentHTML(
            "beforeend",
            renderSetRow(exIdx, nextIdx, session.exercises[exIdx], { weightDisp: prevWt, reps: prevReps, done: true })
          );
        });
      });

      box.querySelector("#strength-session-form").addEventListener("submit", async (e) => {
        e.preventDefault();
        const fd = new FormData(e.target);
        const exercisesPayload = session.exercises.map((ex, exIdx) => {
          const card = box.querySelector(`.strength-ex-card[data-ex-idx="${exIdx}"]`);
          const sets = Array.from(card.querySelectorAll(".set-row")).map((row) => {
            const wtInp = row.querySelector(".set-wt");
            const repInp = row.querySelector(".set-reps");
            const doneInp = row.querySelector(".set-done");
            return {
              weight_kg: wtInp ? toKg(wtInp.value) : null,
              reps: repInp && repInp.value !== "" ? Number(repInp.value) : null,
              done: Boolean(doneInp?.checked),
            };
          });
          return { exercise_id: ex.exercise_id, name: ex.name, sets };
        });

        try {
          const res = await api.completeStrengthSession(workoutId, {
            equipment_mode: session.equipment_mode,
            template_key: session.template_key,
            duration_min: Number(fd.get("duration_min") || session.duration_min),
            rpe: fd.get("rpe") ? Number(fd.get("rpe")) : null,
            exercises: exercisesPayload,
            notes: fd.get("notes") || "",
          });
          closeModal();
          const volTxt = res.total_volume_kg > 0 ? ` · ${Math.round(useLbs ? res.total_volume_kg * 2.20462 : res.total_volume_kg)} ${wtUnit} volume` : "";
          showToast(`Saved ${res.completed_sets} sets${volTxt}!`);
          await refreshDashboard();
        } catch (err) {
          showToast(err.message);
        }
      });
    }
  );
}

export async function openHealthCheckinModal(targetDate = todayISO()) {
  let checkin = { date: targetDate };
  try {
    const res = await api.getHealthCheckin(targetDate);
    checkin = res.checkin || checkin;
  } catch {
    // Use clean defaults if offline/first check-in
  }

  let selectedSoreness = checkin.soreness_score ?? null;
  let selectedEnergy = checkin.energy_score ?? null;
  const soreLabels = ["0 Fresh", "1 Light", "2 Mild", "3 Moderate", "4 Sore", "5 Heavy"];
  const energyLabels = ["1 Drained", "2 Low", "3 Normal", "4 Good", "5 Charged"];

  openModal(
    "Morning Health & Biometric Check-In",
    `
    <form id="health-checkin-form" class="stack-form">
      <label class="field">
        <span>Date</span>
        <input type="date" name="date" id="hc-date" value="${esc(checkin.date || targetDate)}" required />
      </label>
      <div>
        <div class="kpi-label" style="margin-bottom:6px;">Leg Soreness (0 Fresh – 5 Very Sore)</div>
        <div class="weekday-chips" id="hc-soreness-chips">
          ${soreLabels.map((lbl, idx) => `<button type="button" class="chip-toggle ${selectedSoreness === idx ? "active" : ""}" data-sore="${idx}">${lbl}</button>`).join("")}
        </div>
      </div>
      <div>
        <div class="kpi-label" style="margin-bottom:6px;">Morning Energy (1 Drained – 5 Charged)</div>
        <div class="weekday-chips" id="hc-energy-chips">
          ${energyLabels.map((lbl, idx) => `<button type="button" class="chip-toggle ${selectedEnergy === idx + 1 ? "active" : ""}" data-energy="${idx + 1}">${lbl}</button>`).join("")}
        </div>
      </div>
      <div class="kpi-label" style="margin-top:4px;">Optional Biometrics (Encrypted at Rest)</div>
      <div class="form-row">
        <label class="field">
          <span>HRV SDNN (ms)</span>
          <input type="number" name="hrv_ms" step="0.1" min="5" max="300" value="${checkin.hrv_ms ?? ""}" placeholder="e.g. 68" />
        </label>
        <label class="field">
          <span>Resting HR (bpm)</span>
          <input type="number" name="resting_hr" step="0.5" min="25" max="140" value="${checkin.resting_hr ?? ""}" placeholder="e.g. 52" />
        </label>
      </div>
      <div class="form-row">
        <label class="field">
          <span>Sleep (hours)</span>
          <input type="number" name="sleep_hours" step="0.1" min="0" max="24" value="${checkin.sleep_hours ?? ""}" placeholder="e.g. 7.5" />
        </label>
        <label class="field">
          <span>Sleep Score (0–100, optional)</span>
          <input type="number" name="sleep_score" step="1" min="0" max="100" value="${checkin.sleep_score ?? ""}" placeholder="e.g. 85" />
        </label>
      </div>
      <div class="form-row">
        <label class="field">
          <span>Body Weight (kg)</span>
          <input type="number" name="body_weight_kg" step="0.1" min="25" max="250" value="${checkin.body_weight_kg ?? ""}" placeholder="e.g. 72.5" />
        </label>
        <label class="field">
          <span>VO2 Max (ml/kg/min, optional)</span>
          <input type="number" name="vo2_max" step="0.1" min="15" max="95" value="${checkin.vo2_max ?? ""}" placeholder="e.g. 48.5" />
        </label>
      </div>
      <label class="field">
        <span>Notes</span>
        <textarea name="notes" rows="2" placeholder="Calves tight after padel, slept deeply...">${esc(checkin.notes || "")}</textarea>
      </label>
      <button type="submit" class="btn btn-primary btn-full">Save Check-In &amp; Update Readiness</button>
    </form>
    `,
    (box) => {
      const form = box.querySelector("#health-checkin-form");
      const refreshChipUI = () => {
        box.querySelectorAll("#hc-soreness-chips .chip-toggle").forEach((b) => {
          b.classList.toggle("active", selectedSoreness === Number(b.dataset.sore));
        });
        box.querySelectorAll("#hc-energy-chips .chip-toggle").forEach((b) => {
          b.classList.toggle("active", selectedEnergy === Number(b.dataset.energy));
        });
      };

      box.querySelectorAll("#hc-soreness-chips .chip-toggle").forEach((btn) => {
        btn.addEventListener("click", () => {
          const val = Number(btn.dataset.sore);
          selectedSoreness = selectedSoreness === val ? null : val;
          refreshChipUI();
        });
      });

      box.querySelectorAll("#hc-energy-chips .chip-toggle").forEach((btn) => {
        btn.addEventListener("click", () => {
          const val = Number(btn.dataset.energy);
          selectedEnergy = selectedEnergy === val ? null : val;
          refreshChipUI();
        });
      });

      box.querySelector("#hc-date").addEventListener("change", async (e) => {
        try {
          const res = await api.getHealthCheckin(e.target.value);
          const c = res.checkin || {};
          form.hrv_ms.value = c.hrv_ms ?? "";
          form.resting_hr.value = c.resting_hr ?? "";
          form.sleep_hours.value = c.sleep_hours ?? "";
          form.sleep_score.value = c.sleep_score ?? "";
          form.body_weight_kg.value = c.body_weight_kg ?? "";
          form.vo2_max.value = c.vo2_max ?? "";
          form.notes.value = c.notes || "";
          selectedSoreness = c.soreness_score ?? null;
          selectedEnergy = c.energy_score ?? null;
          refreshChipUI();
        } catch {
          // Ignore transient lookup issue on date switch
        }
      });

      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        const fd = new FormData(e.target);
        const numOrNull = (key) => {
          const raw = String(fd.get(key) ?? "").trim();
          return raw !== "" ? Number(raw) : null;
        };
        try {
          const res = await api.saveHealthCheckin({
            date: String(fd.get("date") || targetDate),
            hrv_ms: numOrNull("hrv_ms"),
            resting_hr: numOrNull("resting_hr"),
            sleep_hours: numOrNull("sleep_hours"),
            sleep_score: numOrNull("sleep_score"),
            body_weight_kg: numOrNull("body_weight_kg"),
            vo2_max: numOrNull("vo2_max"),
            soreness_score: selectedSoreness,
            energy_score: selectedEnergy,
            notes: String(fd.get("notes") || ""),
          });
          closeModal();
          const score = Math.round(res.readiness?.readiness_score ?? 80);
          showToast(`Check-in saved · Readiness ${score}/100`);
          await refreshDashboard();
        } catch (err) {
          showToast(err.message);
        }
      });
    }
  );
}

export async function openPlanWizardModal() {
  let baseline = null;
  try {
    baseline = await api.getBaseline();
  } catch {
    baseline = { estimated_vdot: 42.0, confidence: "low", recommended: { days_per_week: 4, starting_weekly_km: 25, difficulty: "balanced" } };
  }

  const chosenDays = new Set([0, 1, 3, 5, 6]);
  openModal(
    "Build Your Adaptive Running Plan",
    `
    <form id="plan-wizard-form" class="stack-form">
      <div class="insight-card" style="padding:12px 14px;">
        <div style="font-weight:700;font-size:13px;">Detected Fitness Baseline: VDOT ${baseline.estimated_vdot} (${esc(baseline.confidence)} confidence)</div>
        <div class="muted" style="font-size:12px;margin-top:3px;">
          4-wk avg: ${baseline.avg_weekly_km_4w ?? 0} km/wk · Longest: ${baseline.longest_run_km_4w ?? 0} km · Or enter a recent race/time trial below.
        </div>
      </div>
      <div class="form-row">
        <label class="field">
          <span>Goal / Plan Type</span>
          <select name="plan_type">
            <option value="race_5k">5K Race Plan</option>
            <option value="race_10k" selected>10K Race Plan</option>
            <option value="race_10m">10 Mile Race Plan</option>
            <option value="race_half">Half Marathon Plan</option>
            <option value="race_marathon">Marathon Plan</option>
            <option value="base_build">Base Building</option>
            <option value="maintenance">Run Maintenance</option>
            <option value="return_to_running">Return to Running</option>
            <option value="couch_to_5k">New to Running (C25K)</option>
          </select>
        </label>
        <label class="field">
          <span>Plan Name (optional)</span>
          <input type="text" name="name" placeholder="e.g. Autumn 10K PB" />
        </label>
      </div>
      <div class="form-row">
        <label class="field">
          <span>Target Race Date (or blank for default weeks)</span>
          <input type="date" name="race_date" />
        </label>
        <label class="field">
          <span>Goal Race Time (MM:SS or HH:MM:SS)</span>
          <input type="text" name="target_time_str" id="wiz-goal-time" placeholder="e.g. 25:00 for 5K" />
          <span class="muted" id="wiz-goal-pace-hint" style="font-size:11px;">Optional — paces bridge gradually from your current fitness toward this goal.</span>
        </label>
      </div>
      <div class="kpi-label" style="margin-top:4px;">Current Fitness (sets safe Week 1 paces)</div>
      <div class="form-row">
        <label class="field">
          <span>Start Date</span>
          <input type="date" name="start_date" value="${todayISO()}" required />
        </label>
        <label class="field">
          <span>Starting Weekly km</span>
          <input type="number" name="starting_weekly_km" step="1" min="6" max="150" value="${baseline.recommended?.starting_weekly_km || 25}" />
        </label>
      </div>
      <div class="form-row">
        <label class="field">
          <span>Current VDOT (auto-gauged)</span>
          <input type="number" name="vdot" step="0.5" min="20" max="85" value="${baseline.estimated_vdot}" />
        </label>
        <label class="field">
          <span>Or Recent Race / Benchmark</span>
          <select name="benchmark_distance_m">
            <option value="">Use VDOT on left</option>
            <option value="5000">Recent 5K</option>
            <option value="10000">Recent 10K</option>
            <option value="21098">Recent Half Marathon</option>
          </select>
        </label>
      </div>
      <label class="field">
        <span>Recent Benchmark Time (if selected above, MM:SS or HH:MM:SS)</span>
        <input type="text" name="benchmark_time_str" placeholder="e.g. 27:30" />
      </label>
      <div class="form-row">
        <label class="field">
          <span>Runs per Week</span>
          <select name="days_per_week">
            <option value="3">3 days/week</option>
            <option value="4" selected>4 days/week</option>
            <option value="5">5 days/week</option>
            <option value="6">6 days/week</option>
          </select>
        </label>
        <label class="field">
          <span>Long Run Day</span>
          <select name="long_run_weekday">
            <option value="5">Saturday</option>
            <option value="6" selected>Sunday</option>
            <option value="4">Friday</option>
          </select>
        </label>
      </div>
      <div>
        <div class="kpi-label" style="margin-bottom:6px;">Available Running Days</div>
        <div class="weekday-chips" id="wizard-weekdays">
          ${["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
            .map((lbl, idx) => `<button type="button" class="chip-toggle ${chosenDays.has(idx) ? "active" : ""}" data-day="${idx}">${lbl}</button>`)
            .join("")}
        </div>
      </div>
      <div class="form-row">
        <label class="field">
          <span>Difficulty / Intensity</span>
          <select name="difficulty">
            <option value="balanced" selected>Balanced</option>
            <option value="challenging">Challenging</option>
            <option value="intense">Intense</option>
          </select>
        </label>
        <label class="field">
          <span>Volume Progression</span>
          <select name="volume_progression">
            <option value="conservative">Conservative</option>
            <option value="steady" selected>Steady</option>
            <option value="progressive">Progressive</option>
          </select>
        </label>
      </div>
      <div class="form-row">
        <label class="field">
          <span>Terrain Profile</span>
          <select name="terrain">
            <option value="flat" selected>Flat / Road</option>
            <option value="rolling">Rolling</option>
            <option value="hilly">Hilly (Hill Repeats)</option>
          </select>
        </label>
        <div style="display:flex;flex-direction:column;justify-content:center;gap:6px;">
          <label class="field-check"><input type="checkbox" name="include_strength" checked /> Include Runner Strength</label>
          <label class="field-check"><input type="checkbox" name="include_mobility" checked /> Include Hip/Ankle Mobility</label>
        </div>
      </div>
      <button type="submit" class="btn btn-primary btn-full">Generate My Adaptive Plan</button>
    </form>
    `,
    (box) => {
      box.querySelectorAll("#wizard-weekdays .chip-toggle").forEach((btn) => {
        btn.addEventListener("click", () => {
          const d = Number(btn.dataset.day);
          if (chosenDays.has(d)) chosenDays.delete(d);
          else chosenDays.add(d);
          btn.classList.toggle("active", chosenDays.has(d));
        });
      });

      const distMap = { race_5k: 5000, race_10k: 10000, race_10m: 16093.44, race_half: 21097.5, race_marathon: 42195 };
      const goalInput = box.querySelector("#wiz-goal-time");
      const typeSelect = box.querySelector('select[name="plan_type"]');
      const hintEl = box.querySelector("#wiz-goal-pace-hint");
      const updateGoalHint = () => {
        const secs = parseTimeToSeconds(goalInput.value);
        const distM = distMap[typeSelect.value];
        if (secs && distM) {
          hintEl.textContent = `Goal race pace: ${fmtPace(secs / (distM / 1000))} (Week 1 starts safely at your current fitness)`;
        } else {
          hintEl.textContent = "Optional — paces bridge gradually from your current fitness toward this goal.";
        }
      };
      goalInput.addEventListener("input", updateGoalHint);
      typeSelect.addEventListener("change", updateGoalHint);

      box.querySelector("#plan-wizard-form").addEventListener("submit", async (e) => {
        e.preventDefault();
        const fd = new FormData(e.target);
        const targetTimeS = parseTimeToSeconds(fd.get("target_time_str"));
        const benchS = fd.get("benchmark_distance_m") ? parseTimeToSeconds(fd.get("benchmark_time_str")) : null;
        try {
          await api.createPlan({
            name: fd.get("name") || null,
            plan_type: fd.get("plan_type"),
            start_date: fd.get("start_date") || null,
            race_date: fd.get("race_date") || null,
            target_time_s: targetTimeS,
            benchmark_distance_m: fd.get("benchmark_distance_m") ? Number(fd.get("benchmark_distance_m")) : null,
            benchmark_time_s: benchS,
            vdot: Number(fd.get("vdot") || 42),
            starting_weekly_km: Number(fd.get("starting_weekly_km") || 25),
            days_per_week: Number(fd.get("days_per_week") || 4),
            available_weekdays: Array.from(chosenDays),
            long_run_weekday: Number(fd.get("long_run_weekday") || 6),
            difficulty: fd.get("difficulty"),
            volume_progression: fd.get("volume_progression"),
            terrain: fd.get("terrain"),
            include_strength: fd.get("include_strength") === "on",
            include_mobility: fd.get("include_mobility") === "on",
          });
          closeModal();
          showToast("Training plan generated!");
          await refreshDashboard();
        } catch (err) {
          showToast(err.message);
        }
      });
    }
  );
}

export async function openRescheduleWorkoutModal(workoutOrId) {
  const workoutId = typeof workoutOrId === "string" ? workoutOrId : workoutOrId?.id;
  if (!workoutId) return;

  openModal(
    "Reschedule / Busy Day",
    `<div class="muted" style="font-size:13px;">Checking open days &amp; hard-day spacing…</div>`
  );

  let opts;
  try {
    opts = await api.getRescheduleOptions(workoutId);
  } catch (err) {
    closeModal();
    showToast(err.message || "Could not load reschedule options");
    return;
  }

  const wo = opts.workout;
  const badge = workoutBadge(wo.workout_type, wo.category);
  const autoRec = opts.recommended_auto_shuffle;
  const companions = opts.companion_sessions || [];

  let mode = "smart_busy";
  let selectedDate = autoRec?.target_date || "";
  let fullWeekAction = "ask";
  let includeCompanions = false;
  let weekTab =
    selectedDate && opts.next_week?.days?.some((d) => d.date === selectedDate) ? "next" : "this";
  let currentPreview = null;
  let previewReqSeq = 0;

  const statusTagLabel = (tag) => {
    const m = {
      current: "Busy",
      free: "Free",
      easy: "Easy",
      quality: "Hard",
      long: "Long",
      race: "Race",
      completed: "Done",
      strength_only: "Str/Mob",
    };
    return m[tag] || tag;
  };

  const statusTileCls = (tag) => {
    if (tag === "current") return "is-current";
    if (tag === "completed") return "is-completed";
    if (tag === "quality" || tag === "long" || tag === "race") return "is-hard";
    if (tag === "easy") return "is-easy";
    return "is-free";
  };

  const moveActionBadge = (action) => {
    const m = {
      move: { cls: "badge-emerald", label: "Move" },
      cascade: { cls: "badge-indigo", label: "Shifted" },
      swap: { cls: "badge-amber", label: "Swap" },
      companion_move: { cls: "badge-teal", label: "Also Moving" },
      drop_easy: { cls: "badge-coral", label: "Drop Easy" },
    };
    return m[action] || { cls: "badge-muted", label: action };
  };

  const renderGridHTML = (box) => {
    const gridWrap = box.querySelector("#resched-grid-wrap");
    if (!gridWrap) return;
    if (weekTab === "custom") {
      gridWrap.innerHTML = `
        <label class="field">
          <span>Custom Target Date</span>
          <input type="date" id="resched-custom-date" value="${esc(selectedDate || wo.scheduled_date)}" />
        </label>
      `;
      gridWrap.querySelector("#resched-custom-date")?.addEventListener("change", (e) => {
        selectedDate = e.target.value;
        fullWeekAction = "ask";
        loadPreview(box);
      });
      return;
    }

    const wkObj = weekTab === "next" ? opts.next_week : opts.this_week;
    const tilesHtml = (wkObj?.days || [])
      .map((day) => {
        const primaryRun = (day.workouts || []).find((w) => w.category === "run" || w.category === "race");
        const hasStr = (day.workouts || []).some((w) => w.category === "strength" || w.category === "mobility");
        const subTxt = primaryRun
          ? fmtDist(primaryRun.planned_distance_km)
          : hasStr
            ? "Str"
            : "Rest";
        const clsList = [
          "resched-day-tile",
          statusTileCls(day.status_tag),
          day.is_past && !day.is_current ? "is-past" : "",
          day.date === selectedDate ? "is-selected" : "",
        ]
          .filter(Boolean)
          .join(" ");
        const showWarnDot =
          mode === "smart_busy" &&
          !day.is_current &&
          (day.smart_busy_warning || day.smart_busy_requires_resolution);

        return `
          <button type="button" class="${clsList}" data-date="${esc(day.date)}" ${day.is_current ? "disabled" : ""}>
            ${showWarnDot ? `<span class="resched-warn-dot" title="Adjacent intensity or full-week conflict">⚠</span>` : ""}
            <span class="resched-day-dow">${esc(day.dow)}${day.is_today ? "·" : ""}</span>
            <span class="resched-day-dom num">${day.dom}</span>
            <span class="resched-day-tag">${esc(statusTagLabel(day.status_tag))}</span>
            <span class="resched-day-sub num">${esc(subTxt)}</span>
          </button>
        `;
      })
      .join("");

    gridWrap.innerHTML = `
      <div class="row-sub" style="justify-content:space-between;margin-bottom:6px;">
        <span>${wkObj?.week_number ? `Week ${wkObj.week_number}` : ""}${wkObj?.phase ? ` · ${esc(wkObj.phase.toUpperCase())}` : ""}</span>
        ${wkObj?.target_volume_km !== null && wkObj?.target_volume_km !== undefined ? `<span class="num">Plan Vol ${fmtDist(wkObj.target_volume_km)}</span>` : ""}
      </div>
      <div class="resched-week-grid">${tilesHtml}</div>
    `;

    gridWrap.querySelectorAll(".resched-day-tile:not(:disabled)").forEach((btn) => {
      btn.addEventListener("click", () => {
        selectedDate = btn.dataset.date;
        fullWeekAction = "ask";
        renderGridHTML(box);
        loadPreview(box);
      });
    });
  };

  const renderPreviewBox = (box, preview, errMsg = "") => {
    const prevBox = box.querySelector("#resched-preview-box");
    const confirmBtn = box.querySelector("#resched-confirm-btn");
    if (!prevBox || !confirmBtn) return;

    if (errMsg) {
      prevBox.innerHTML = `<div class="coral" style="font-size:12px;">${esc(errMsg)}</div>`;
      confirmBtn.disabled = true;
      return;
    }

    if (!preview) {
      prevBox.innerHTML = `<div class="muted" style="font-size:12px;">Tap any day above to preview your updated week — or tap <b>Auto-Shuffle Week</b>.</div>`;
      confirmBtn.disabled = true;
      return;
    }

    const movesHtml = (preview.moves || [])
      .map((mv) => {
        const b = moveActionBadge(mv.action);
        const destTxt = mv.to_date ? fmtDate(mv.to_date) : "Skipped";
        return `
          <div class="resched-move-row">
            <div style="display:flex;align-items:center;gap:6px;min-width:0;">
              <span class="badge ${b.cls}">${esc(b.label)}</span>
              <span style="font-weight:600;">${esc(mv.title)}</span>
              ${mv.planned_distance_km > 0 ? `<span class="muted num">${fmtDist(mv.planned_distance_km)}</span>` : ""}
            </div>
            <div class="num muted">${esc(fmtDate(mv.from_date))} → <b style="color:var(--text);">${esc(destTxt)}</b></div>
          </div>
        `;
      })
      .join("");

    const warnsHtml = (preview.warnings || [])
      .map((w) => `<div class="resched-warn-banner">⚠ ${esc(w)}</div>`)
      .join("");

    let resolveHtml = "";
    if (preview.requires_resolution) {
      const cand = preview.candidate_drop_workout;
      const optsList = preview.resolution_options || [];
      resolveHtml = `
        <div class="resched-warn-banner">⚠ ${esc(preview.summary)}</div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          ${
            optsList.includes("drop_easy") && cand
              ? `<button type="button" class="btn btn-sm resched-resolve-btn" data-resolve="drop_easy">Drop ${esc(cand.title)} (${fmtDist(cand.planned_distance_km)} · ${esc(fmtDate(cand.scheduled_date))})</button>`
              : ""
          }
          ${
            optsList.includes("stack")
              ? `<button type="button" class="btn btn-sm resched-resolve-btn" data-resolve="stack">Stack both runs on ${esc(fmtDate(preview.target_date))}</button>`
              : ""
          }
        </div>
      `;
    }

    const freeLine =
      !preview.requires_resolution && preview.busy_day_kept_free
        ? `<div class="emerald" style="font-size:12px;font-weight:700;">✓ ${esc(fmtDate(wo.scheduled_date))} stays completely free</div>`
        : "";

    prevBox.innerHTML = `
      <div class="kpi-label">Before → After Preview</div>
      ${freeLine}
      ${movesHtml || (!preview.requires_resolution ? `<div class="muted" style="font-size:12px;">${esc(preview.summary)}</div>` : "")}
      ${warnsHtml}
      ${resolveHtml}
    `;

    prevBox.querySelectorAll(".resched-resolve-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        fullWeekAction = btn.dataset.resolve || "stack";
        loadPreview(box);
      });
    });

    const canConfirm = !preview.requires_resolution && (preview.moves || []).length > 0;
    confirmBtn.disabled = !canConfirm;
  };

  const loadPreview = async (box) => {
    if (!selectedDate) {
      currentPreview = null;
      renderPreviewBox(box, null);
      return;
    }
    const seq = ++previewReqSeq;
    const prevBox = box.querySelector("#resched-preview-box");
    const confirmBtn = box.querySelector("#resched-confirm-btn");
    if (prevBox) prevBox.innerHTML = `<div class="muted" style="font-size:12px;">Updating preview…</div>`;
    if (confirmBtn) confirmBtn.disabled = true;

    try {
      const res = await api.previewRescheduleWorkout(wo.id, {
        target_date: selectedDate,
        mode,
        full_week_action: fullWeekAction,
        include_companion_sessions: includeCompanions,
      });
      if (seq !== previewReqSeq) return;
      currentPreview = res;
      renderPreviewBox(box, res);
    } catch (err) {
      if (seq !== previewReqSeq) return;
      currentPreview = null;
      renderPreviewBox(box, null, err.message || "Preview failed");
    }
  };

  const autoBannerHtml =
    autoRec && (autoRec.moves?.length || autoRec.requires_resolution)
      ? `
        <div class="resched-auto-banner">
          <div style="min-width:0;flex:1;">
            <div style="font-size:12px;font-weight:800;color:var(--indigo);">⚡ Smart Busy-Day Suggestion</div>
            <div style="font-size:12px;margin-top:2px;">${esc(autoRec.summary)}</div>
          </div>
          <button type="button" class="btn btn-indigo btn-sm" id="resched-auto-btn">⚡ Auto-Shuffle Week</button>
        </div>
      `
      : "";

  const companionHtml = companions.length
    ? `
      <label class="field-check">
        <input type="checkbox" id="resched-companions-chk" />
        <span>Also move ${esc(companions.map((c) => c.title).join(" & "))} off ${esc(fmtDate(wo.scheduled_date))}</span>
      </label>
    `
    : "";

  const secondaryBtnsHtml =
    wo.status === "scheduled"
      ? `
        <button type="button" class="btn btn-sm resched-status-btn" data-act="complete">✓ Mark Completed</button>
        <button type="button" class="btn btn-sm resched-status-btn" data-act="rebalance_week">⚖ Missed &amp; Rebalance</button>
        <button type="button" class="btn btn-danger btn-sm resched-status-btn" data-act="skip">✕ Skip</button>
      `
      : `
        <button type="button" class="btn btn-sm resched-status-btn" data-act="scheduled">↺ Restore Scheduled</button>
        ${wo.status !== "completed" ? `<button type="button" class="btn btn-sm resched-status-btn" data-act="complete">✓ Mark Completed</button>` : ""}
      `;

  openModal(
    `Reschedule / Busy · ${wo.title}`,
    `
    <div class="stack-form">
      <div class="resched-head">
        <div>
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
            <span class="badge ${badge.cls}">${esc(badge.label)}</span>
            <span style="font-weight:700;font-size:14px;">${esc(wo.title)}</span>
          </div>
          <div class="muted" style="font-size:12px;margin-top:4px;">
            Currently <b>${esc(fmtDate(wo.scheduled_date))}</b>
            ${wo.planned_distance_km > 0 ? ` · <span class="num">${fmtDist(wo.planned_distance_km)}</span>` : ` · <span class="num">${wo.planned_duration_min} min</span>`}
          </div>
        </div>
        ${opts.intervals_auto_sync ? `<span class="badge badge-indigo">⌚ Watch Auto-Sync</span>` : ""}
      </div>

      ${autoBannerHtml}

      <div class="resched-mode-bar">
        <button type="button" class="resched-seg-btn active" data-mode="smart_busy">🚫 Busy Day (Keep Free)</button>
        <button type="button" class="resched-seg-btn" data-mode="swap">⇄ Swap Two Days</button>
      </div>

      <div class="resched-week-tabs">
        <button type="button" class="resched-seg-btn ${weekTab === "this" ? "active" : ""}" data-wtab="this">
          This Week${opts.this_week?.week_number ? ` (Wk ${opts.this_week.week_number})` : ""}
        </button>
        <button type="button" class="resched-seg-btn ${weekTab === "next" ? "active" : ""}" data-wtab="next">
          Next Week${opts.next_week?.week_number ? ` (Wk ${opts.next_week.week_number})` : ""}
        </button>
        <button type="button" class="resched-seg-btn ${weekTab === "custom" ? "active" : ""}" data-wtab="custom">Custom Date</button>
      </div>

      <div id="resched-grid-wrap"></div>
      ${companionHtml}

      <div id="resched-preview-box" class="resched-preview-box">
        <div class="muted" style="font-size:12px;">Loading preview…</div>
      </div>

      <button type="button" class="btn btn-primary btn-full" id="resched-confirm-btn" disabled>Confirm Reschedule</button>

      <hr style="border:none;border-top:1px solid var(--border);margin:2px 0;" />
      <div style="display:flex;gap:8px;flex-wrap:wrap;">
        ${secondaryBtnsHtml}
      </div>
    </div>
    `,
    (box) => {
      renderGridHTML(box);
      if (selectedDate) loadPreview(box);
      else renderPreviewBox(box, null);

      box.querySelector("#resched-auto-btn")?.addEventListener("click", async (e) => {
        if (autoRec?.requires_resolution) {
          mode = "smart_busy";
          selectedDate = autoRec.target_date;
          fullWeekAction = "ask";
          weekTab = opts.next_week?.days?.some((d) => d.date === selectedDate) ? "next" : "this";
          box.querySelectorAll("[data-mode]").forEach((b) => b.classList.toggle("active", b.dataset.mode === mode));
          box.querySelectorAll("[data-wtab]").forEach((b) => b.classList.toggle("active", b.dataset.wtab === weekTab));
          renderGridHTML(box);
          loadPreview(box);
          return;
        }
        const btn = e.currentTarget;
        btn.disabled = true;
        btn.textContent = "Shuffling…";
        try {
          const res = await api.rescheduleWorkout(wo.id, {
            mode: "auto_shuffle",
            include_companion_sessions: includeCompanions,
          });
          closeModal();
          const watchNote = res.intervals_synced ? " · Synced to Watch" : "";
          showToast(`${res.summary || "Week auto-shuffled"}${watchNote}`);
          await refreshDashboard();
        } catch (err) {
          btn.disabled = false;
          btn.textContent = "⚡ Auto-Shuffle Week";
          showToast(err.message || "Auto-shuffle failed");
        }
      });

      box.querySelectorAll("[data-mode]").forEach((btn) => {
        btn.addEventListener("click", () => {
          mode = btn.dataset.mode || "smart_busy";
          fullWeekAction = "ask";
          box.querySelectorAll("[data-mode]").forEach((b) => b.classList.toggle("active", b === btn));
          renderGridHTML(box);
          if (selectedDate) loadPreview(box);
        });
      });

      box.querySelectorAll("[data-wtab]").forEach((btn) => {
        btn.addEventListener("click", () => {
          weekTab = btn.dataset.wtab || "this";
          box.querySelectorAll("[data-wtab]").forEach((b) => b.classList.toggle("active", b === btn));
          renderGridHTML(box);
        });
      });

      box.querySelector("#resched-companions-chk")?.addEventListener("change", (e) => {
        includeCompanions = Boolean(e.target.checked);
        if (selectedDate) loadPreview(box);
      });

      box.querySelector("#resched-confirm-btn").addEventListener("click", async (e) => {
        if (!selectedDate) return;
        const btn = e.currentTarget;
        btn.disabled = true;
        btn.textContent = "Applying…";
        try {
          const res = await api.rescheduleWorkout(wo.id, {
            target_date: selectedDate,
            mode,
            full_week_action: fullWeekAction,
            include_companion_sessions: includeCompanions,
          });
          if (res.requires_resolution) {
            currentPreview = res;
            renderPreviewBox(box, res);
            btn.textContent = "Confirm Reschedule";
            return;
          }
          closeModal();
          const watchNote = res.intervals_synced ? " · Synced to Watch" : "";
          showToast(`${res.summary || currentPreview?.summary || "Workout rescheduled"}${watchNote}`);
          await refreshDashboard();
        } catch (err) {
          btn.disabled = false;
          btn.textContent = "Confirm Reschedule";
          showToast(err.message || "Could not reschedule");
        }
      });

      box.querySelectorAll(".resched-status-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const act = btn.dataset.act;
          try {
            await api.setWorkoutStatus(wo.id, act);
            closeModal();
            showToast(`Workout updated (${act})`);
            await refreshDashboard();
          } catch (err) {
            showToast(err.message || "Update failed");
          }
        });
      });
    }
  );
}

async function toggleUnitSystem() {
  const cur = state.dashboard?.profile?.unit_system || "km";
  const next = cur === "km" ? "mi" : "km";
  try {
    await api.updateSettings({ unit_system: next });
    await refreshDashboard();
    showToast(`Units switched to ${next}`);
  } catch (err) {
    showToast(err.message);
  }
}

function toggleTheme() {
  state.theme = state.theme === "dark" ? "light" : "dark";
  localStorage.setItem("sf_theme", state.theme);
  applyTheme();
}

function showAuth() {
  document.getElementById("app-shell").classList.add("hidden");
  document.getElementById("auth-screen").classList.remove("hidden");
  document.getElementById("login-passphrase")?.focus();
}

async function showApp() {
  document.getElementById("auth-screen").classList.add("hidden");
  document.getElementById("app-shell").classList.remove("hidden");
  await refreshDashboard();
}

function wireEvents() {
  document.querySelectorAll("[data-tab]").forEach((btn) => {
    btn.addEventListener("click", () => navigateTo(btn.dataset.tab));
  });

  document.getElementById("btn-log-run-sidebar").addEventListener("click", () => openLogWorkoutModal());
  document.getElementById("btn-log-run-top").addEventListener("click", () => openLogWorkoutModal());
  document.getElementById("btn-unit-sidebar").addEventListener("click", toggleUnitSystem);
  document.getElementById("btn-unit-top").addEventListener("click", toggleUnitSystem);
  document.getElementById("btn-theme-sidebar").addEventListener("click", toggleTheme);
  document.getElementById("btn-theme-top").addEventListener("click", toggleTheme);
  document.getElementById("btn-refresh-sidebar").addEventListener("click", manualRefresh);
  document.getElementById("btn-refresh-top")?.addEventListener("click", manualRefresh);
  document.getElementById("btn-settings-top").addEventListener("click", () => navigateTo("settings"));

  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") checkForUpdatesAndRefresh({ force: true });
  });
  window.addEventListener("focus", () => checkForUpdatesAndRefresh());

  document.getElementById("modal-close").addEventListener("click", closeModal);
  document.getElementById("modal-backdrop").addEventListener("click", (e) => {
    if (e.target.id === "modal-backdrop") closeModal();
  });

  document.getElementById("login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const errEl = document.getElementById("login-error");
    errEl.classList.add("hidden");
    const pass = document.getElementById("login-passphrase").value;
    try {
      await api.login(pass);
      await showApp();
    } catch (err) {
      errEl.textContent = err.message || "Invalid passphrase";
      errEl.classList.remove("hidden");
    }
  });

  window.addEventListener("strideforge:unauthorized", showAuth);
}

async function boot() {
  applyTheme();
  wireEvents();
  const verEl = document.getElementById("sidebar-version");
  if (verEl) verEl.textContent = getAppVersion();

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => null);
  }

  try {
    const st = await api.authStatus();
    if (st.authenticated) {
      await showApp();
    } else {
      showAuth();
    }
  } catch {
    showAuth();
  }
}

boot();
