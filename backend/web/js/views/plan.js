import { api } from "../api.js";
import {
  esc,
  fmtDate,
  fmtDayPill,
  fmtDist,
  fmtDuration,
  fmtPace,
  fmtPaceRange,
  fmtTreadmill,
  goalFeasibilityBadge,
  parseTimeToSeconds,
  workoutBadge,
} from "../format.js";

function openRescheduleModal(wo, ctx) {
  ctx.openModal(
    `Move / Manage · ${wo.title}`,
    `
    <form id="resched-form" class="stack-form">
      <div class="muted" style="font-size:13px;">Currently scheduled on <b>${fmtDate(wo.scheduled_date)}</b></div>
      <label class="field">
        <span>Move or Swap to Date</span>
        <input type="date" name="target_date" value="${esc(wo.scheduled_date)}" required />
      </label>
      <label class="field-check">
        <input type="checkbox" name="allow_swap" checked />
        <span>Swap cleanly if another run already sits on that date</span>
      </label>
      <button type="submit" class="btn btn-primary btn-full">Move / Swap Workout</button>
    </form>
    <hr style="border:none;border-top:1px solid var(--border);margin:14px 0;" />
    <div style="display:flex;gap:8px;flex-wrap:wrap;">
      <button class="btn btn-sm" id="btn-wo-complete">✓ Mark Completed</button>
      <button class="btn btn-sm" id="btn-wo-shift">➡ Shift Tomorrow</button>
      <button class="btn btn-sm" id="btn-wo-rebalance">⚖ Missed &amp; Rebalance Week</button>
      <button class="btn btn-danger btn-sm" id="btn-wo-skip">✕ Skip</button>
    </div>
    `,
    (box) => {
      box.querySelector("#resched-form").addEventListener("submit", async (e) => {
        e.preventDefault();
        const fd = new FormData(e.target);
        try {
          const res = await api.rescheduleWorkout(wo.id, {
            target_date: fd.get("target_date"),
            allow_swap: fd.get("allow_swap") === "on",
          });
          ctx.closeModal();
          if (res.warnings?.length) {
            ctx.showToast(res.warnings[0]);
          } else {
            ctx.showToast("Workout moved");
          }
          await ctx.refreshDashboard();
        } catch (err) {
          ctx.showToast(err.message);
        }
      });

      const runAction = async (act) => {
        try {
          await api.setWorkoutStatus(wo.id, act);
          ctx.closeModal();
          ctx.showToast(`Workout updated (${act})`);
          await ctx.refreshDashboard();
        } catch (err) {
          ctx.showToast(err.message);
        }
      };
      box.querySelector("#btn-wo-complete").addEventListener("click", () => runAction("complete"));
      box.querySelector("#btn-wo-shift").addEventListener("click", () => runAction("shift_tomorrow"));
      box.querySelector("#btn-wo-rebalance").addEventListener("click", () => runAction("rebalance_week"));
      box.querySelector("#btn-wo-skip").addEventListener("click", () => runAction("skip"));
    }
  );
}

function openReconfigureModal(plan, ctx) {
  const chosenDays = new Set(plan.available_weekdays || [0, 1, 3, 5, 6]);
  ctx.openModal(
    "Reconfigure Active Plan",
    `
    <form id="reconfig-form" class="stack-form">
      <p class="muted" style="margin:0;font-size:12px;">Past completed weeks stay untouched. Future weeks rebuild instantly with your updated settings.</p>
      <div class="form-row">
        <label class="field">
          <span>Runs per Week</span>
          <select name="days_per_week">
            ${[2, 3, 4, 5, 6, 7].map((d) => `<option value="${d}" ${plan.days_per_week === d ? "selected" : ""}>${d} days/week</option>`).join("")}
          </select>
        </label>
        <label class="field">
          <span>Long Run Day</span>
          <select name="long_run_weekday">
            ${["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((lbl, idx) => `<option value="${idx}" ${plan.long_run_weekday === idx ? "selected" : ""}>${lbl}</option>`).join("")}
          </select>
        </label>
      </div>
      <div>
        <div class="kpi-label" style="margin-bottom:6px;">Available Running Days</div>
        <div class="weekday-chips" id="reconf-weekdays">
          ${["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
            .map((lbl, idx) => `<button type="button" class="chip-toggle ${chosenDays.has(idx) ? "active" : ""}" data-day="${idx}">${lbl}</button>`)
            .join("")}
        </div>
      </div>
      <div class="form-row">
        <label class="field">
          <span>Difficulty</span>
          <select name="difficulty">
            <option value="balanced" ${plan.difficulty === "balanced" ? "selected" : ""}>Balanced</option>
            <option value="challenging" ${plan.difficulty === "challenging" ? "selected" : ""}>Challenging</option>
            <option value="intense" ${plan.difficulty === "intense" ? "selected" : ""}>Intense</option>
          </select>
        </label>
        <label class="field">
          <span>Terrain</span>
          <select name="terrain">
            <option value="flat" ${plan.terrain === "flat" ? "selected" : ""}>Flat / Road</option>
            <option value="rolling" ${plan.terrain === "rolling" ? "selected" : ""}>Rolling</option>
            <option value="hilly" ${plan.terrain === "hilly" ? "selected" : ""}>Hilly (Hills)</option>
          </select>
        </label>
      </div>
      <div class="form-row">
        <label class="field">
          <span>Goal Race Time (MM:SS or HH:MM:SS)</span>
          <input type="text" name="target_time_str" value="${plan.target_time_s ? esc(fmtDuration(plan.target_time_s)) : ""}" placeholder="e.g. 25:00" />
        </label>
        <label class="field">
          <span>VDOT Override</span>
          <input type="number" name="current_vdot" step="0.5" min="20" max="85" value="${plan.current_vdot}" />
        </label>
      </div>
      <div style="display:flex;gap:14px;flex-wrap:wrap;">
        <label class="field-check"><input type="checkbox" name="include_strength" ${plan.include_strength ? "checked" : ""} /> Strength Sessions</label>
        <label class="field-check"><input type="checkbox" name="include_mobility" ${plan.include_mobility ? "checked" : ""} /> Mobility Sessions</label>
      </div>
      <button type="submit" class="btn btn-primary btn-full">Apply Plan Changes</button>
    </form>
    `,
    (box) => {
      box.querySelectorAll("#reconf-weekdays .chip-toggle").forEach((btn) => {
        btn.addEventListener("click", () => {
          const d = Number(btn.dataset.day);
          if (chosenDays.has(d)) chosenDays.delete(d);
          else chosenDays.add(d);
          btn.classList.toggle("active", chosenDays.has(d));
        });
      });

      box.querySelector("#reconfig-form").addEventListener("submit", async (e) => {
        e.preventDefault();
        const fd = new FormData(e.target);
        const targetTimeS = parseTimeToSeconds(fd.get("target_time_str"));
        try {
          await api.updatePlan(plan.id, {
            days_per_week: Number(fd.get("days_per_week")),
            long_run_weekday: Number(fd.get("long_run_weekday")),
            available_weekdays: Array.from(chosenDays),
            difficulty: fd.get("difficulty"),
            terrain: fd.get("terrain"),
            current_vdot: Number(fd.get("current_vdot")),
            target_time_s: targetTimeS,
            include_strength: fd.get("include_strength") === "on",
            include_mobility: fd.get("include_mobility") === "on",
          });
          ctx.closeModal();
          ctx.showToast("Future training weeks updated!");
          await ctx.refreshDashboard();
        } catch (err) {
          ctx.showToast(err.message);
        }
      });
    }
  );
}

function openLifeEventModal(plan, ctx) {
  ctx.openModal(
    "Add Holiday, Illness or B-Race",
    `
    <form id="life-event-form" class="stack-form">
      <label class="field">
        <span>Event Type</span>
        <select name="event_type">
          <option value="holiday_pause">Holiday — Pause Running + Return Ramp</option>
          <option value="holiday_reduced">Holiday — Reduced Maintenance Runs</option>
          <option value="illness_injury">Illness / Niggle — Pause &amp; Gentle Return</option>
          <option value="b_race">B-Race Tune-Up (Mini-Taper + Recovery)</option>
        </select>
      </label>
      <label class="field">
        <span>Title</span>
        <input type="text" name="title" required placeholder="e.g. Spain Trip or Local 10K Tune-Up" />
      </label>
      <div class="form-row">
        <label class="field">
          <span>Start Date</span>
          <input type="date" name="start_date" required />
        </label>
        <label class="field">
          <span>End Date (optional for B-Race)</span>
          <input type="date" name="end_date" />
        </label>
      </div>
      <label class="field">
        <span>B-Race Distance (meters, if B-Race)</span>
        <select name="distance_m">
          <option value="5000">5K (5000m)</option>
          <option value="10000" selected>10K (10000m)</option>
          <option value="21098">Half Marathon</option>
        </select>
      </label>
      <button type="submit" class="btn btn-primary btn-full">Apply to Schedule</button>
    </form>
    `,
    (box) => {
      box.querySelector("#life-event-form").addEventListener("submit", async (e) => {
        e.preventDefault();
        const fd = new FormData(e.target);
        const evType = fd.get("event_type");
        try {
          await api.addLifeEvent(plan.id, {
            event_type: evType,
            title: fd.get("title"),
            start_date: fd.get("start_date"),
            end_date: fd.get("end_date") || fd.get("start_date"),
            distance_m: evType === "b_race" ? Number(fd.get("distance_m")) : null,
          });
          ctx.closeModal();
          ctx.showToast("Schedule adapted around life event");
          await ctx.refreshDashboard();
        } catch (err) {
          ctx.showToast(err.message);
        }
      });
    }
  );
}

export function renderPlan(root, dash, ctx) {
  const { plan, profile } = dash;
  if (!plan) {
    root.innerHTML = `
      <div class="glass-card" style="text-align:center;padding:34px;">
        <h2>No Active Plan Yet</h2>
        <p class="muted">Create a 5K, 10K, Half, Marathon, Base, or Return-to-Running plan tailored to your baseline.</p>
        <button class="btn btn-primary" id="btn-plan-new">+ Build Training Plan</button>
      </div>
    `;
    root.querySelector("#btn-plan-new").addEventListener("click", () => ctx.openPlanWizardModal());
    return;
  }

  const weeksHtml = (plan.weeks || [])
    .map((wk) => {
      const phaseCls =
        wk.phase === "race"
          ? "badge-coral"
          : wk.phase === "taper" || wk.phase === "deload"
            ? "badge-teal"
            : wk.phase === "peak"
              ? "badge-amber"
              : "badge-indigo";

      const rows = (wk.workouts || [])
        .map((wo) => {
          const dp = fmtDayPill(wo.scheduled_date);
          const b = workoutBadge(wo.workout_type, wo.category);
          const targetTxt =
            wo.category === "run" || wo.category === "race"
              ? wo.treadmill_mode
                ? fmtTreadmill(wo.target_pace_sec_km, profile.treadmill_incline_pct)
                : fmtPaceRange(wo.target_pace_fast_sec_km, wo.target_pace_slow_sec_km)
              : `${wo.planned_duration_min} min`;
          const statusCls =
            wo.status === "completed"
              ? "badge-emerald"
              : wo.status === "skipped" || wo.status === "missed"
                ? "badge-coral"
                : "badge-muted";

          const isRun = wo.category === "run" || wo.category === "race";
          const tapTargetAttr = wo.matched_activity_id
            ? `data-tap-act="${esc(wo.matched_activity_id)}"`
            : isRun
              ? `data-tap-wo="${esc(wo.id)}"`
              : "";
          return `
            <div class="row-item">
              <div class="row-left plan-wo-tap" ${tapTargetAttr} ${tapTargetAttr ? `style="cursor:pointer;flex:1;"` : ""}>
                <div class="day-pill">
                  <div class="dow">${esc(dp.dow)}</div>
                  <div class="dom num">${dp.dom}</div>
                </div>
                <div>
                  <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                    <span class="badge ${b.cls}">${esc(b.label)}</span>
                    <span class="row-title">${esc(wo.title)}</span>
                  </div>
                  <div class="row-sub">
                    ${wo.planned_distance_km > 0 ? `<span class="num">${fmtDist(wo.planned_distance_km)}</span>` : ""}
                    <span class="num">${esc(targetTxt)}</span>
                    <span class="badge ${statusCls}">${esc(wo.status)}</span>
                  </div>
                </div>
              </div>
              <div class="row-right">
                ${wo.matched_activity_id ? `<button class="btn btn-primary btn-sm btn-wo-metrics" data-act-id="${esc(wo.matched_activity_id)}">📊 Metrics</button>` : ""}
                ${isRun ? `<button class="btn btn-sm btn-watch" data-id="${esc(wo.id)}">⌚</button>` : ""}
                ${wo.category === "strength" || wo.category === "mobility" ? `<button class="btn btn-primary btn-sm btn-strength-studio" data-id="${esc(wo.id)}">${wo.category === "strength" ? "🏋️ Workout" : "🧘 Flow"}</button>` : ""}
                <button class="btn btn-sm btn-move" data-id="${esc(wo.id)}">Adjust</button>
              </div>
            </div>
          `;
        })
        .join("");

      return `
        <div class="glass-card week-card">
          <div class="card-head" style="margin-bottom:4px;">
            <div style="display:flex;align-items:center;gap:8px;">
              <div class="card-title">Week ${wk.week_number}</div>
              <span class="badge ${phaseCls}">${esc(wk.phase.toUpperCase())}</span>
              <span class="muted" style="font-size:12px;">${fmtDate(wk.start_date)}</span>
            </div>
            <div class="num" style="font-weight:700;font-size:13px;">Target: ${fmtDist(wk.target_volume_km)}</div>
          </div>
          <div class="list-stack">${rows || `<div class="muted" style="font-size:12px;">No remaining workouts in this week.</div>`}</div>
        </div>
      `;
    })
    .join("");

  const gs = plan.goal_summary;
  const gb = gs ? goalFeasibilityBadge(gs.feasibility) : null;
  const goalLine = gs
    ? `Goal: <b>${esc(fmtDuration(gs.target_time_s))}</b> (${fmtPace(gs.goal_pace_sec_km)}) · Pred: <b>${esc(fmtDuration(gs.predicted_time_s))}</b> ${
        gs.gap_seconds > 0 ? `(${fmtDuration(gs.gap_seconds)} to shave)` : `(Ahead by ${fmtDuration(Math.abs(gs.gap_seconds))})`
      }`
    : "";

  root.innerHTML = `
    <div class="glass-card">
      <div class="card-head" style="margin-bottom:8px;">
        <div>
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
            <span style="font-size:19px;font-weight:800;">${esc(plan.name)}</span>
            ${gb ? `<span class="badge ${gb.cls}">${esc(gb.label)}</span>` : ""}
          </div>
          <div class="card-sub">VDOT ${plan.current_vdot} · ${plan.days_per_week} runs/wk · Peak ${fmtDist(plan.peak_weekly_km)}</div>
          ${goalLine ? `<div class="muted" style="font-size:12px;margin-top:4px;">${goalLine}</div>` : ""}
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <button class="btn btn-sm" id="btn-reconfig-plan">⚙ Plan Settings</button>
          <button class="btn btn-sm" id="btn-life-event">+ Holiday / B-Race</button>
          ${profile.intervals_configured ? `<button class="btn btn-indigo btn-sm" id="btn-sync-plan-watch">↻ Sync Next ${profile.intervals_sync_days}d to Watch</button>` : ""}
          <button class="btn btn-primary btn-sm" id="btn-new-plan">+ New Plan</button>
        </div>
      </div>
    </div>
    <div class="list-stack">${weeksHtml}</div>
  `;

  root.querySelector("#btn-reconfig-plan").addEventListener("click", () => openReconfigureModal(plan, ctx));
  root.querySelector("#btn-life-event").addEventListener("click", () => openLifeEventModal(plan, ctx));
  root.querySelector("#btn-new-plan").addEventListener("click", () => ctx.openPlanWizardModal());
  root.querySelector("#btn-sync-plan-watch")?.addEventListener("click", async () => {
    try {
      const res = await api.syncIntervals(false, true);
      ctx.showToast(`Synced ${res.push?.pushed ?? 0} workouts to Intervals.icu / Apple Watch`);
      await ctx.refreshDashboard();
    } catch (err) {
      ctx.showToast(err.message);
    }
  });

  const allWorkouts = new Map();
  for (const wk of plan.weeks || []) {
    for (const wo of wk.workouts || []) allWorkouts.set(wo.id, wo);
  }
  root.querySelectorAll(".plan-wo-tap").forEach((el) => {
    el.addEventListener("click", () => {
      if (el.dataset.tapAct) ctx.openActivityDetailModal(el.dataset.tapAct);
      else if (el.dataset.tapWo) ctx.openWatchCardModal(el.dataset.tapWo);
    });
  });
  root.querySelectorAll(".btn-wo-metrics").forEach((b) => {
    b.addEventListener("click", () => ctx.openActivityDetailModal(b.dataset.actId));
  });
  root.querySelectorAll(".btn-watch").forEach((b) => {
    b.addEventListener("click", () => ctx.openWatchCardModal(b.dataset.id));
  });
  root.querySelectorAll(".btn-strength-studio").forEach((b) => {
    b.addEventListener("click", () => ctx.openStrengthSessionModal(b.dataset.id));
  });
  root.querySelectorAll(".btn-move").forEach((b) => {
    b.addEventListener("click", () => openRescheduleModal(allWorkouts.get(b.dataset.id), ctx));
  });
}
