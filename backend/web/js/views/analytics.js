import { api } from "../api.js";
import { renderBiometricsTrendSVG, renderReadinessTrendSVG, renderSleepTrendSVG, renderWeeklyLoadSVG } from "../charts.js";
import { esc, fmtDist, fmtPace, fmtPaceRange, state } from "../format.js";

function openAddShoeModal(ctx) {
  ctx.openModal(
    "Add Running Shoe",
    `
    <form id="add-shoe-form" class="stack-form">
      <label class="field">
        <span>Shoe Name</span>
        <input type="text" name="name" required placeholder="e.g. Nike Pegasus 41" />
      </label>
      <div class="form-row">
        <label class="field">
          <span>Brand</span>
          <input type="text" name="brand" placeholder="Nike" />
        </label>
        <label class="field">
          <span>Model</span>
          <input type="text" name="model" placeholder="Pegasus 41" />
        </label>
      </div>
      <div class="form-row">
        <label class="field">
          <span>Starting Mileage (km)</span>
          <input type="number" name="initial_km" step="1" min="0" value="0" />
        </label>
        <label class="field">
          <span>Retire Alert Threshold (km)</span>
          <input type="number" name="max_km" step="50" min="100" value="700" />
        </label>
      </div>
      <label class="field-check">
        <input type="checkbox" name="is_default" checked />
        <span>Set as default daily running shoe</span>
      </label>
      <button type="submit" class="btn btn-primary btn-full">Save Shoe</button>
    </form>
    `,
    (box) => {
      box.querySelector("#add-shoe-form").addEventListener("submit", async (e) => {
        e.preventDefault();
        const fd = new FormData(e.target);
        try {
          await api.createShoe({
            name: fd.get("name"),
            brand: fd.get("brand") || "",
            model: fd.get("model") || "",
            initial_km: Number(fd.get("initial_km") || 0),
            max_km: Number(fd.get("max_km") || 700),
            is_default: fd.get("is_default") === "on",
          });
          ctx.closeModal();
          ctx.showToast("Shoe added to rotation");
          state.analytics = null;
          await ctx.refreshDashboard();
        } catch (err) {
          ctx.showToast(err.message);
        }
      });
    }
  );
}

export async function renderAnalytics(root, dash, ctx) {
  const analytics = await api.getAnalytics();
  state.analytics = analytics;
  const { profile, baseline, weekly_series, readiness_series, sleep_summary, shoes } = analytics;
  const sleepTarget = Number(sleep_summary?.target_hours || profile.sleep_target_hours || 7.5);
  const bioSeries30 = (readiness_series || []).slice(-30);
  const paces = profile.training_paces || {};

  const predRows = (profile.race_predictions || [])
    .map(
      (p) => `
      <tr>
        <td><b>${esc(p.label)}</b></td>
        <td class="num emerald" style="font-weight:700;">${esc(p.predicted_time_str)}</td>
        <td class="num">${fmtPace(p.pace_sec_km)}</td>
      </tr>
    `
    )
    .join("");

  const paceRows = [
    ["Recovery", paces.recovery],
    ["Easy Aerobic", paces.easy],
    ["Marathon", paces.marathon],
    ["Half Marathon", paces.half_marathon],
    ["Threshold", paces.threshold],
    ["VO2max Intervals", paces.interval],
    ["Repetition / Strides", paces.repetition],
  ]
    .filter(([, v]) => Boolean(v))
    .map(
      ([lbl, v]) => `
      <div class="row-item" style="padding:9px 12px;">
        <span style="font-weight:600;font-size:13px;">${esc(lbl)}</span>
        <span class="num emerald" style="font-weight:700;font-size:13px;">${fmtPaceRange(v.fast, v.slow)}</span>
      </div>
    `
    )
    .join("");

  const shoesHtml = (shoes || [])
    .map(
      (s) => `
      <div class="row-item" style="flex-direction:column;align-items:stretch;gap:8px;">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
          <div>
            <span class="row-title">${esc(s.name)}</span>
            ${s.is_default ? `<span class="badge badge-emerald">Default</span>` : ""}
            ${s.retired ? `<span class="badge badge-muted">Retired</span>` : ""}
            ${s.needs_replacement && !s.retired ? `<span class="badge badge-amber">Replace Soon</span>` : ""}
          </div>
          <div style="display:flex;align-items:center;gap:8px;">
            <span class="num" style="font-size:13px;font-weight:700;">${fmtDist(s.total_km)} / ${fmtDist(s.max_km)}</span>
            <button class="btn btn-sm btn-toggle-retire" data-id="${esc(s.id)}" data-ret="${s.retired ? "1" : "0"}">${s.retired ? "Unretire" : "Retire"}</button>
          </div>
        </div>
        <div class="progress-track"><div class="progress-fill" style="width:${s.wear_pct}%;background:${s.needs_replacement ? "var(--amber)" : "var(--indigo)"};"></div></div>
      </div>
    `
    )
    .join("");

  root.innerHTML = `
    <div class="grid-3">
      <div class="glass-card">
        <div class="kpi-label">Detected Baseline VDOT</div>
        <div class="kpi-value num indigo">${baseline.estimated_vdot}</div>
        <div class="muted" style="font-size:12px;margin-top:4px;">Confidence: ${esc(baseline.confidence)} · ${baseline.analyzed_runs_90d} runs (90d)</div>
      </div>
      <div class="glass-card">
        <div class="kpi-label">4-Week Rolling Volume</div>
        <div class="kpi-value num">${fmtDist(baseline.avg_weekly_km_4w)}/wk</div>
        <div class="muted" style="font-size:12px;margin-top:4px;">Longest: ${fmtDist(baseline.longest_run_km_4w)} · ${baseline.avg_runs_per_week} runs/wk</div>
      </div>
      <div class="glass-card">
        <div class="kpi-label">Apple Health VO2 Max</div>
        <div class="kpi-value num emerald">${baseline.apple_health_vo2_max ?? "—"}</div>
        <div class="muted" style="font-size:12px;margin-top:4px;">${baseline.aerobic_efficiency ? `Efficiency ${baseline.aerobic_efficiency} m/beat` : "Sync HR runs for efficiency"}</div>
      </div>
    </div>

    <div class="grid-2">
      <div class="glass-card">
        <div class="card-head">
          <div>
            <div class="card-title">12-Week Training Load (Running vs Cross-Sport)</div>
            <div class="card-sub">Emerald = Running Load · Indigo = Padel / Gym / Other</div>
          </div>
        </div>
        ${renderWeeklyLoadSVG(weekly_series)}
      </div>
      <div class="glass-card">
        <div class="card-head">
          <div>
            <div class="card-title">Readiness &amp; ACWR Trajectory</div>
            <div class="card-sub">45-day rolling recovery score &amp; Acute:Chronic ratio</div>
          </div>
        </div>
        ${renderReadinessTrendSVG(readiness_series)}
      </div>
    </div>

    <div class="grid-2">
      <div class="glass-card">
        <div class="card-head">
          <div>
            <div class="card-title">Sleep Duration vs Goal (30d)</div>
            <div class="card-sub">7d avg: ${sleep_summary?.avg_7d_hours ? `${Number(sleep_summary.avg_7d_hours).toFixed(1)}h` : "—"} · 3-night debt: ${sleep_summary?.sleep_debt_3d_hours > 0 ? `-${Number(sleep_summary.sleep_debt_3d_hours).toFixed(1)}h` : "0.0h"}</div>
          </div>
        </div>
        ${renderSleepTrendSVG(bioSeries30, sleepTarget)}
      </div>
      <div class="glass-card">
        <div class="card-head">
          <div>
            <div class="card-title">HRV &amp; Resting Heart Rate (30d)</div>
            <div class="card-sub">7d avg HRV: ${sleep_summary?.avg_7d_hrv ? `${Math.round(sleep_summary.avg_7d_hrv)} ms` : "—"} · 7d avg RHR: ${sleep_summary?.avg_7d_rhr ? `${Math.round(sleep_summary.avg_7d_rhr)} bpm` : "—"}</div>
          </div>
        </div>
        ${renderBiometricsTrendSVG(bioSeries30)}
      </div>
    </div>

    <div class="grid-2">
      <div class="glass-card">
        <div class="card-head">
          <div class="card-title">Race Predictions (VDOT ${profile.current_vdot})</div>
        </div>
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th>Distance</th><th>Predicted Finish</th><th>Target Pace</th></tr></thead>
            <tbody>${predRows}</tbody>
          </table>
        </div>
      </div>
      <div class="glass-card">
        <div class="card-head"><div class="card-title">Calibrated Training Paces</div></div>
        <div class="list-stack">${paceRows}</div>
      </div>
    </div>

    <div class="glass-card">
      <div class="card-head">
        <div>
          <div class="card-title">Running Shoe Rotation</div>
          <div class="card-sub">Automatically tracks mileage from matched &amp; imported runs</div>
        </div>
        <button class="btn btn-primary btn-sm" id="btn-add-shoe">+ Add Shoe</button>
      </div>
      <div class="list-stack">${shoesHtml}</div>
    </div>
  `;

  root.querySelector("#btn-add-shoe").addEventListener("click", () => openAddShoeModal(ctx));
  root.querySelectorAll(".btn-toggle-retire").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await api.updateShoe(btn.dataset.id, { retired: btn.dataset.ret !== "1" });
      await ctx.refreshDashboard();
    });
  });
}
