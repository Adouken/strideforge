import { api } from "../api.js";
import { renderReadinessBreakdownHTML, renderSleepTrendSVG, renderStepProfileSVG } from "../charts.js";
import {
  esc,
  fmtDate,
  fmtDist,
  fmtDistFromMeters,
  fmtDuration,
  fmtPace,
  fmtPaceRange,
  fmtTreadmill,
  goalFeasibilityBadge,
  readinessBadge,
  sportIcon,
  state,
  workoutBadge,
} from "../format.js";

function renderProposalCard(prop) {
  const rat = prop.rationale || {};
  const evidence = (rat.evidence || []).map((e) => `<li>${esc(e)}</li>`).join("");
  const diffHtml = rat.before_threshold
    ? `<div class="row-sub" style="margin-top:6px;">
         <span>Threshold: <b>${esc(rat.before_threshold)}</b> → <b class="emerald">${esc(rat.after_threshold)}</b></span>
         <span>Predicted: <b>${esc(rat.before_prediction)}</b> → <b class="emerald">${esc(rat.after_prediction)}</b></span>
       </div>`
    : rat.before_workout
      ? `<div class="row-sub" style="margin-top:6px;">
           <span>Before: <b>${esc(rat.before_workout)}</b> → After: <b class="emerald">${esc(rat.after_workout)}</b></span>
         </div>`
      : "";

  return `
    <div class="insight-card" data-prop-id="${esc(prop.id)}">
      <div class="card-head" style="margin-bottom:6px;">
        <div>
          <span class="badge badge-amber">Coach Insight</span>
          <div style="font-weight:700;font-size:15px;margin-top:4px;">${esc(prop.title)}</div>
        </div>
        <div class="row-right">
          <button class="btn btn-primary btn-sm btn-accept-prop" data-id="${esc(prop.id)}">Accept &amp; Adapt</button>
          <button class="btn btn-sm btn-dismiss-prop" data-id="${esc(prop.id)}">Dismiss</button>
        </div>
      </div>
      <p style="margin:4px 0 6px;font-size:13px;">${esc(prop.summary)}</p>
      ${evidence ? `<ul style="margin:6px 0 0 18px;padding:0;font-size:12px;" class="muted">${evidence}</ul>` : ""}
      ${diffHtml}
    </div>
  `;
}

export function renderToday(root, dash, ctx) {
  const { profile, plan, current_week, today_workouts, next_workout, readiness, pending_proposals, recent_activities } = dash;
  const focusWo = today_workouts?.find((w) => w.category === "run" || w.category === "race") || next_workout;
  const incline = profile?.treadmill_incline_pct ?? 1.0;

  const pctWeek = dash.weekly_target_km > 0 ? Math.min(100, Math.round((dash.weekly_done_km / dash.weekly_target_km) * 100)) : 0;

  let heroHtml = "";
  if (!plan) {
    heroHtml = `
      <div class="glass-card" style="text-align:center;padding:34px 20px;">
        <div class="badge badge-emerald">Welcome to StrideForge</div>
        <h2 style="margin:10px 0 6px;">Create Your Adaptive Running Plan</h2>
        <p class="muted" style="max-width:520px;margin:0 auto 18px;font-size:14px;">
          StrideForge gauges your current fitness from Apple Health history (or a recent race) and builds a dynamic Runna-style plan that syncs straight to your Apple Watch.
        </p>
        <div style="display:flex;gap:10px;justify-content:center;flex-wrap:wrap;">
          <button class="btn btn-primary" id="btn-start-wizard">Build Training Plan</button>
          <button class="btn" id="btn-go-import">Import Apple Health First</button>
        </div>
      </div>
    `;
  } else if (focusWo) {
    const b = workoutBadge(focusWo.workout_type, focusWo.category);
    const isToday = focusWo.scheduled_date === dash.today;
    const paceText = focusWo.treadmill_mode
      ? fmtTreadmill(focusWo.target_pace_sec_km, incline)
      : fmtPaceRange(focusWo.target_pace_fast_sec_km, focusWo.target_pace_slow_sec_km);

    heroHtml = `
      <div class="glass-card hero-card">
        <div>
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px;">
            <span class="badge ${b.cls}">${esc(b.label)}</span>
            <span class="badge badge-muted">${isToday ? "TODAY" : `NEXT · ${fmtDate(focusWo.scheduled_date)}`}</span>
            ${focusWo.intervals_synced_at ? `<span class="badge badge-indigo">Watch Synced</span>` : ""}
          </div>
          <div class="kpi-hero">${esc(focusWo.title)}</div>
          <div class="muted" style="font-size:14px;margin-top:6px;">${esc(focusWo.subtitle || "")}</div>
          <p style="font-size:13px;margin:10px 0 14px;" class="muted">${esc(focusWo.description || "")}</p>
          <div style="display:flex;gap:18px;flex-wrap:wrap;margin-bottom:14px;">
            <div>
              <div class="kpi-label">Distance</div>
              <div style="font-size:18px;font-weight:700;" class="num">${fmtDist(focusWo.planned_distance_km)}</div>
            </div>
            <div>
              <div class="kpi-label">${focusWo.treadmill_mode ? "Treadmill Target" : "Target Pace"}</div>
              <div style="font-size:18px;font-weight:700;" class="num emerald">${esc(paceText)}</div>
            </div>
            <div>
              <div class="kpi-label">Est. Duration</div>
              <div style="font-size:18px;font-weight:700;" class="num">${focusWo.planned_duration_min} min</div>
            </div>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            ${focusWo.matched_activity_id ? `<button class="btn btn-primary btn-sm" id="btn-hero-metrics">📊 View Run Metrics</button>` : `<button class="btn btn-primary btn-sm" id="btn-hero-log">✓ Log &amp; Complete</button>`}
            ${focusWo.status === "scheduled" ? `<button class="btn btn-sm" id="btn-hero-reschedule">📅 Reschedule / Busy</button>` : ""}
            <button class="btn btn-sm" id="btn-hero-watch">⌚ Watch Card</button>
            <a class="btn btn-sm" href="/api/v1/workouts/${esc(focusWo.id)}/export.fit" download>⬇ .FIT</a>
            <button class="btn btn-sm" id="btn-hero-treadmill">${focusWo.treadmill_mode ? "🏃 Outdoor Mode" : "🎚 Treadmill Mode"}</button>
            ${profile.intervals_configured ? `<button class="btn btn-indigo btn-sm" id="btn-hero-sync-watch">↻ Sync Watch</button>` : ""}
          </div>
        </div>
        <div>
          <div class="kpi-label" style="margin-bottom:8px;">Structured Workout Profile</div>
          <div style="background:rgba(255,255,255,0.03);border:1px solid var(--border);border-radius:14px;padding:14px;">
            ${renderStepProfileSVG(focusWo.steps, 74)}
            <div class="row-sub" style="margin-top:8px;justify-content:space-between;">
              <span>Warmup</span>
              <span>Work Intervals</span>
              <span>Cooldown</span>
            </div>
          </div>
        </div>
      </div>
    `;
  } else {
    heroHtml = `
      <div class="glass-card">
        <div class="badge badge-teal">Recovery / Rest Day</div>
        <h2 style="margin:8px 0 4px;">Rest &amp; Absorb Your Training</h2>
        <p class="muted" style="margin:0;font-size:13px;">No scheduled runs remaining in the immediate window. Log a cross-sport session or view your full calendar in Plan.</p>
      </div>
    `;
  }

  const proposalsHtml = (pending_proposals || []).length
    ? `<div class="list-stack">${pending_proposals.map(renderProposalCard).join("")}</div>`
    : "";

  const extraTodayHtml = (today_workouts || [])
    .filter((w) => !focusWo || w.id !== focusWo.id)
    .map((w) => {
      const b = workoutBadge(w.workout_type, w.category);
      return `
        <div class="row-item">
          <div class="row-left">
            <span class="badge ${b.cls}">${esc(b.label)}</span>
            <div>
              <div class="row-title">${esc(w.title)}</div>
              <div class="row-sub">${esc(w.subtitle || w.description)}</div>
            </div>
          </div>
          <div class="row-right">
            ${w.category === "strength" || w.category === "mobility" ? `<button class="btn btn-primary btn-sm btn-open-strength" data-id="${esc(w.id)}">${w.status === "completed" ? "Edit Log" : "Start / Log"}</button>` : ""}
            ${w.status === "scheduled" ? `<button class="btn btn-sm btn-resched-extra" data-id="${esc(w.id)}">📅 Move</button>` : ""}
            <button class="btn btn-sm btn-complete-extra" data-id="${esc(w.id)}">${w.status === "completed" ? "✓ Done" : "Mark Done"}</button>
          </div>
        </div>
      `;
    })
    .join("");

  const kpisHtml = `
    <div class="grid-4">
      <div class="glass-card">
        <div class="kpi-label">This Week Volume</div>
        <div class="kpi-value num">${fmtDist(dash.weekly_done_km)}</div>
        <div class="muted" style="font-size:12px;margin:4px 0 8px;">of ${fmtDist(dash.weekly_target_km)} (${pctWeek}%)</div>
        <div class="progress-track"><div class="progress-fill" style="width:${pctWeek}%;background:var(--emerald);"></div></div>
      </div>
      <div class="glass-card">
        <div class="kpi-label">Readiness &amp; Load</div>
        <div style="display:flex;align-items:baseline;gap:8px;">
          <div class="kpi-value num">${Math.round(readiness.readiness_score)}</div>
          <span class="badge ${readinessBadge(readiness.readiness_status)}">${esc(readiness.readiness_status)}</span>
        </div>
        <div class="muted" style="font-size:12px;margin-top:4px;">ACWR ${Number(readiness.acwr).toFixed(2)} · Run ${Math.round(readiness.running_load)} / Cross ${Math.round(readiness.cross_sport_load)}</div>
        ${(() => {
          const parts = [];
          if (readiness.hrv_ms) parts.push(`HRV ${Math.round(readiness.hrv_ms)}ms`);
          if (readiness.resting_hr) parts.push(`RHR ${Math.round(readiness.resting_hr)}`);
          if (readiness.sleep_hours) parts.push(`Sleep ${Number(readiness.sleep_hours).toFixed(1)}h`);
          if (readiness.soreness_score !== null && readiness.soreness_score !== undefined) parts.push(`Sore ${readiness.soreness_score}/5`);
          if (readiness.energy_score) parts.push(`Energy ${readiness.energy_score}/5`);
          return parts.length ? `<div class="muted" style="font-size:11px;margin-top:3px;">${esc(parts.join(" · "))}</div>` : "";
        })()}
        <div style="margin-top:8px;display:flex;gap:6px;flex-wrap:wrap;">
          <button class="btn btn-sm" id="btn-today-checkin">+ Check-In</button>
          ${profile.intervals_configured ? `<button class="btn btn-indigo btn-sm" id="btn-today-sync">↻ Sync</button>` : ""}
        </div>
        ${
          readiness.breakdown?.length
            ? `<details style="margin-top:8px;font-size:12px;">
                 <summary class="muted" style="cursor:pointer;">Score Breakdown (${readiness.breakdown.length} factors)</summary>
                 ${renderReadinessBreakdownHTML(readiness.breakdown)}
               </details>`
            : ""
        }
      </div>
      <div class="glass-card">
        <div class="kpi-label">Current VDOT</div>
        <div class="kpi-value num indigo">${profile.current_vdot}</div>
        <div class="muted" style="font-size:12px;margin-top:4px;">Easy ${fmtPace(profile.training_paces?.easy?.target)} · Thr ${fmtPace(profile.training_paces?.threshold?.target)}</div>
      </div>
      <div class="glass-card">
        <div class="kpi-label">${plan?.race_date ? "Goal Race Countdown" : "Active Phase"}</div>
        <div style="display:flex;align-items:baseline;gap:8px;flex-wrap:wrap;">
          <div class="kpi-value num">${dash.days_to_race !== null ? `${dash.days_to_race}d` : current_week ? `Wk ${current_week.week_number}` : "—"}</div>
          ${plan?.goal_summary ? `<span class="badge ${goalFeasibilityBadge(plan.goal_summary.feasibility).cls}">${esc(goalFeasibilityBadge(plan.goal_summary.feasibility).label)}</span>` : ""}
        </div>
        <div class="muted" style="font-size:12px;margin:4px 0 6px;">${
          plan?.goal_summary
            ? `Goal: ${fmtDuration(plan.goal_summary.target_time_s)} · Pred: ${fmtDuration(plan.goal_summary.predicted_time_s)}`
            : esc(current_week?.phase || "Ready")
        }</div>
        ${plan?.goal_summary ? `<div class="progress-track"><div class="progress-fill" style="width:${plan.goal_summary.progress_pct}%;background:var(--indigo);"></div></div>` : ""}
      </div>
    </div>
  `;

  const sleep = dash.sleep_summary || {};
  const latestSleep = sleep.latest;
  const latestBio = sleep.latest_biometrics || {};
  const sleepGoal = Number(sleep.target_hours || profile.sleep_target_hours || 7.5);
  const debtVal = Number(sleep.sleep_debt_3d_hours || 0);
  const fmtHoursHM = (hrs) => {
    const v = Number(hrs);
    if (!Number.isFinite(v) || v <= 0) return "—";
    const m = Math.round(v * 60);
    return `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}m`;
  };
  let sleepBadgeCls = "badge-muted";
  let sleepBadgeTxt = "No Sleep Logged";
  if (latestSleep) {
    if (debtVal >= 3.0 || latestSleep.sleep_hours < sleepGoal - 1.5) {
      sleepBadgeCls = "badge-coral";
      sleepBadgeTxt = "Sleep Debt";
    } else if (debtVal >= 1.0 || latestSleep.sleep_hours < sleepGoal - 0.3) {
      sleepBadgeCls = "badge-amber";
      sleepBadgeTxt = "Slightly Short";
    } else {
      sleepBadgeCls = "badge-emerald";
      sleepBadgeTxt = "Well Rested";
    }
  }
  const hasSleepChart = (sleep.series_14d || []).some((d) => Number(d.sleep_hours || 0) > 0);
  const sleepCardHtml = `
    <div class="glass-card">
      <div class="card-head">
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
          <div class="card-title">Sleep &amp; Recovery</div>
          <span class="badge ${sleepBadgeCls}">${esc(sleepBadgeTxt)}</span>
        </div>
        <button class="btn btn-sm" id="btn-sleep-checkin">+ Log Sleep</button>
      </div>
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px;margin-bottom:${hasSleepChart ? "10px" : "0"};">
        <div class="row-item" style="padding:10px 12px;flex-direction:column;align-items:flex-start;gap:2px;">
          <span class="kpi-label">Last Night Sleep</span>
          <span class="num" style="font-size:20px;font-weight:800;">${latestSleep ? `${Number(latestSleep.sleep_hours).toFixed(1)}h` : "—"}</span>
          <span class="muted" style="font-size:11px;">${
            latestSleep
              ? `${fmtHoursHM(latestSleep.sleep_hours)}${latestSleep.sleep_score ? ` · Score ${Math.round(latestSleep.sleep_score)}` : ""}${!latestSleep.is_today ? ` · ${fmtDate(latestSleep.date)}` : ""}`
              : `Goal: ${sleepGoal.toFixed(1)}h / night`
          }</span>
        </div>
        <div class="row-item" style="padding:10px 12px;flex-direction:column;align-items:flex-start;gap:2px;">
          <span class="kpi-label">7-Day Sleep Avg</span>
          <span class="num" style="font-size:20px;font-weight:800;">${sleep.avg_7d_hours ? `${Number(sleep.avg_7d_hours).toFixed(1)}h` : "—"}</span>
          <span class="muted" style="font-size:11px;">${
            sleep.nights_logged_7d
              ? `${sleep.nights_on_target_7d}/${sleep.nights_logged_7d} nights ≥ ${(sleepGoal - 0.2).toFixed(1)}h`
              : "Sync Sleep via Intervals/Shortcuts"
          }</span>
        </div>
        <div class="row-item" style="padding:10px 12px;flex-direction:column;align-items:flex-start;gap:2px;">
          <span class="kpi-label">3-Night Sleep Debt</span>
          <span class="num ${debtVal >= 3 ? "coral" : debtVal >= 1 ? "amber" : "emerald"}" style="font-size:20px;font-weight:800;">${debtVal > 0 ? `-${debtVal.toFixed(1)}h` : "0.0h"}</span>
          <span class="muted" style="font-size:11px;">${debtVal > 0 ? `vs ${sleepGoal.toFixed(1)}h nightly target` : "Rested vs nightly goal"}</span>
        </div>
        <div class="row-item" style="padding:10px 12px;flex-direction:column;align-items:flex-start;gap:2px;">
          <span class="kpi-label">HRV &amp; Resting HR</span>
          <span class="num" style="font-size:18px;font-weight:800;">${latestBio.hrv_ms ? `${Math.round(latestBio.hrv_ms)} ms` : "—"} · ${latestBio.resting_hr ? `${Math.round(latestBio.resting_hr)} bpm` : "—"}</span>
          <span class="muted" style="font-size:11px;">${
            sleep.avg_7d_hrv || sleep.avg_7d_rhr
              ? `7d avg: ${sleep.avg_7d_hrv ? `${Math.round(sleep.avg_7d_hrv)}ms` : "—"} / ${sleep.avg_7d_rhr ? `${Math.round(sleep.avg_7d_rhr)}bpm` : "—"}`
              : "Awaiting morning vitals"
          }</span>
        </div>
      </div>
      ${hasSleepChart ? renderSleepTrendSVG(sleep.series_14d, sleepGoal) : ""}
    </div>
  `;

  const recentHtml = (recent_activities || []).length
    ? recent_activities
        .slice(0, 6)
        .map(
          (a) => `
          <div class="row-item today-act-row" data-id="${esc(a.id)}" style="cursor:pointer;">
            <div class="row-left">
              <div style="font-size:20px;">${sportIcon(a.sport_type)}</div>
              <div>
                <div class="row-title">${esc(a.name)}</div>
                <div class="row-sub">
                  <span>${fmtDate(a.local_date)}</span>
                  ${a.distance_m > 0 ? `<span class="num">${fmtDistFromMeters(a.distance_m, { decimals: 2 })}</span>` : ""}
                  <span class="num">${fmtDuration(a.duration_s)}</span>
                  ${a.avg_pace_sec_km ? `<span class="num emerald">${fmtPace(a.avg_pace_sec_km)}</span>` : ""}
                  ${a.avg_hr ? `<span class="num">${Math.round(a.avg_hr)} bpm</span>` : ""}
                </div>
              </div>
            </div>
            <div class="row-right">
              ${a.compliance_score ? `<span class="badge badge-emerald num">${Math.round(a.compliance_score)}% match</span>` : `<span class="badge badge-muted num">Load ${Math.round(a.training_load)}</span>`}
              <span class="muted" style="font-size:15px;">›</span>
            </div>
          </div>
        `
        )
        .join("")
    : `<div class="muted" style="font-size:13px;">No activities logged yet. Sync Intervals.icu, upload Apple Health, or tap + Log Workout.</div>`;

  root.innerHTML = `
    ${proposalsHtml}
    ${heroHtml}
    ${extraTodayHtml ? `<div class="glass-card"><div class="card-head"><div class="card-title">Also Scheduled Today</div></div><div class="list-stack">${extraTodayHtml}</div></div>` : ""}
    ${kpisHtml}
    ${sleepCardHtml}
    <div class="glass-card">
      <div class="card-head">
        <div>
          <div class="card-title">Recent Activity Feed</div>
          <div class="card-sub">Runs + Cross-Sport (Padel, Gym, Cycling)</div>
        </div>
        <button class="btn btn-sm" id="btn-view-all-acts">View All</button>
      </div>
      <div class="list-stack">${recentHtml}</div>
    </div>
  `;

  root.querySelector("#btn-start-wizard")?.addEventListener("click", () => ctx.openPlanWizardModal());
  root.querySelector("#btn-go-import")?.addEventListener("click", () => ctx.navigateTo("activities"));
  root.querySelector("#btn-view-all-acts")?.addEventListener("click", () => ctx.navigateTo("activities"));
  root.querySelector("#btn-today-checkin")?.addEventListener("click", () => ctx.openHealthCheckinModal());
  root.querySelector("#btn-sleep-checkin")?.addEventListener("click", () => ctx.openHealthCheckinModal());
  root.querySelector("#btn-today-sync")?.addEventListener("click", async () => {
    try {
      const res = await api.syncIntervals(true, true);
      state.activities = null;
      ctx.showToast(`Pulled ${res.pull?.activities_created ?? 0} new · Pushed ${res.push?.pushed ?? 0} workouts`);
      await ctx.refreshDashboard();
    } catch (err) {
      ctx.showToast(err.message);
    }
  });

  if (focusWo) {
    root.querySelector("#btn-hero-metrics")?.addEventListener("click", () => ctx.openActivityDetailModal(focusWo.matched_activity_id));
    root.querySelector("#btn-hero-log")?.addEventListener("click", () => ctx.openLogWorkoutModal(focusWo));
    root.querySelector("#btn-hero-reschedule")?.addEventListener("click", () => ctx.openRescheduleWorkoutModal(focusWo));
    root.querySelector("#btn-hero-watch")?.addEventListener("click", () => ctx.openWatchCardModal(focusWo.id));
    root.querySelector("#btn-hero-treadmill")?.addEventListener("click", async () => {
      await api.toggleTreadmill(focusWo.id, !focusWo.treadmill_mode);
      await ctx.refreshDashboard();
    });
    root.querySelector("#btn-hero-sync-watch")?.addEventListener("click", async () => {
      try {
        const res = await api.syncIntervals(false, true);
        ctx.showToast(`Synced ${res.push?.pushed ?? 0} workouts to Intervals.icu / Watch`);
        await ctx.refreshDashboard();
      } catch (err) {
        ctx.showToast(err.message);
      }
    });
  }

  root.querySelectorAll(".today-act-row").forEach((row) => {
    row.addEventListener("click", () => ctx.openActivityDetailModal(row.dataset.id));
  });

  root.querySelectorAll(".btn-accept-prop").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await api.acceptAdaptation(btn.dataset.id);
        ctx.showToast("Adaptation applied to your plan!");
        await ctx.refreshDashboard();
      } catch (err) {
        ctx.showToast(err.message);
      }
    });
  });

  root.querySelectorAll(".btn-dismiss-prop").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await api.dismissAdaptation(btn.dataset.id);
        ctx.showToast("Insight dismissed");
        await ctx.refreshDashboard();
      } catch (err) {
        ctx.showToast(err.message);
      }
    });
  });

  root.querySelectorAll(".btn-open-strength").forEach((btn) => {
    btn.addEventListener("click", () => ctx.openStrengthSessionModal(btn.dataset.id));
  });

  root.querySelectorAll(".btn-resched-extra").forEach((btn) => {
    btn.addEventListener("click", () => ctx.openRescheduleWorkoutModal(btn.dataset.id));
  });

  root.querySelectorAll(".btn-complete-extra").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await api.setWorkoutStatus(btn.dataset.id, "complete");
      ctx.showToast("Session completed");
      await ctx.refreshDashboard();
    });
  });
}
