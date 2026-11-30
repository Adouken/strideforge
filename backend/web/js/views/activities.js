import { api } from "../api.js";
import { renderHRSeriesSVG, renderSplitsBarHTML } from "../charts.js";
import { esc, fmtDate, fmtDistFromMeters, fmtDuration, fmtPace, sportIcon, state } from "../format.js";

let activeFilter = "all";

function openEditActivityModal(act, shoes, ctx) {
  const shoeOpts = [
    `<option value="">None</option>`,
    ...shoes.map((s) => `<option value="${esc(s.id)}" ${act.shoe_id === s.id ? "selected" : ""}>${esc(s.name)}</option>`),
  ].join("");

  ctx.openModal(
    `Activity Details · ${act.name}`,
    `
    <div class="list-stack">
      <div class="row-sub">
        <span>${fmtDate(act.local_date)}</span>
        ${act.distance_m > 0 ? `<span>${fmtDistFromMeters(act.distance_m, { decimals: 2 })}</span>` : ""}
        <span>${fmtDuration(act.duration_s)}</span>
        ${act.avg_pace_sec_km ? `<span>${fmtPace(act.avg_pace_sec_km)}</span>` : ""}
        ${act.avg_hr ? `<span>Avg HR ${Math.round(act.avg_hr)} bpm</span>` : ""}
        ${act.max_hr ? `<span>Max HR ${Math.round(act.max_hr)} bpm</span>` : ""}
        <span>Load ${Math.round(act.training_load)}</span>
      </div>
      ${act.ai_debrief ? `<div class="insight-card" style="padding:10px 12px;font-size:13px;"><b>Coach Debrief:</b> ${esc(act.ai_debrief)}</div>` : ""}
      ${renderHRSeriesSVG(act.hr_series, act.avg_hr, act.max_hr)}
      ${renderSplitsBarHTML(act.splits)}
      <form id="edit-act-form" class="stack-form">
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
      box.querySelector("#edit-act-form").addEventListener("submit", async (e) => {
        e.preventDefault();
        const fd = new FormData(e.target);
        try {
          await api.updateActivity(act.id, {
            rpe: fd.get("rpe") ? Number(fd.get("rpe")) : null,
            soreness_score: fd.get("soreness_score") ? Number(fd.get("soreness_score")) : null,
            feel: fd.get("feel") || null,
            shoe_id: fd.get("shoe_id") || "",
            notes: fd.get("notes") || "",
          });
          ctx.closeModal();
          ctx.showToast("Activity updated");
          state.activities = null;
          await ctx.refreshDashboard();
        } catch (err) {
          ctx.showToast(err.message);
        }
      });

      box.querySelector("#btn-gen-debrief").addEventListener("click", async () => {
        try {
          const res = await api.coachDebrief(act.id);
          ctx.showToast(res.debrief);
          ctx.closeModal();
          state.activities = null;
          await ctx.refreshDashboard();
        } catch (err) {
          ctx.showToast(err.message);
        }
      });

      box.querySelector("#btn-del-act").addEventListener("click", async () => {
        await api.deleteActivity(act.id);
        ctx.closeModal();
        ctx.showToast("Activity deleted");
        state.activities = null;
        await ctx.refreshDashboard();
      });
    }
  );
}

export async function renderActivities(root, dash, ctx) {
  if (!state.activities) {
    state.activities = await api.listActivities(100);
  }
  const acts = state.activities || [];
  const filtered = acts.filter((a) => {
    if (activeFilter === "running") return a.is_running;
    if (activeFilter === "cross") return !a.is_running;
    return true;
  });

  const rowsHtml = filtered.length
    ? filtered
        .map(
          (a) => `
          <div class="row-item act-row" data-id="${esc(a.id)}" style="cursor:pointer;">
            <div class="row-left">
              <div style="font-size:20px;">${sportIcon(a.sport_type)}</div>
              <div>
                <div class="row-title">${esc(a.name)}</div>
                <div class="row-sub">
                  <span>${fmtDate(a.local_date)}</span>
                  <span class="badge badge-muted">${esc(a.sport_type)}</span>
                  ${a.distance_m > 0 ? `<span class="num">${fmtDistFromMeters(a.distance_m, { decimals: 2 })}</span>` : ""}
                  <span class="num">${fmtDuration(a.duration_s)}</span>
                  ${a.avg_pace_sec_km ? `<span class="num emerald">${fmtPace(a.avg_pace_sec_km)}</span>` : ""}
                  ${a.avg_hr ? `<span class="num">${Math.round(a.avg_hr)} bpm</span>` : ""}
                  ${a.rpe ? `<span>RPE ${a.rpe}</span>` : ""}
                </div>
              </div>
            </div>
            <div class="row-right">
              ${a.compliance_score ? `<span class="badge badge-emerald num">${Math.round(a.compliance_score)}%</span>` : ""}
              <span class="badge badge-indigo num">Load ${Math.round(a.training_load)}</span>
            </div>
          </div>
        `
        )
        .join("")
    : `<div class="muted" style="font-size:13px;">No activities match this filter yet.</div>`;

  root.innerHTML = `
    <div class="glass-card">
      <div class="card-head">
        <div>
          <div class="card-title">Import Apple Health, GPX or FIT</div>
          <div class="card-sub">Drop Apple Health <code>export.zip</code> / <code>export.xml</code> or individual <code>.gpx</code> / <code>.fit</code> runs to gauge baseline &amp; update readiness.</div>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          ${dash.profile.intervals_configured ? `<button class="btn btn-indigo btn-sm" id="btn-sync-icu-acts">↻ Pull &amp; Push Intervals.icu</button>` : ""}
          <button class="btn btn-primary btn-sm" id="btn-manual-act">+ Log Session</button>
        </div>
      </div>
      <div class="dropzone" id="health-dropzone">
        <div style="font-weight:700;font-size:14px;">Drop <code>export.zip</code>, <code>export.xml</code>, <code>.gpx</code>, or <code>.fit</code> here (or click to browse)</div>
        <div class="muted" style="font-size:12px;margin-top:4px;">Also pulls automatically via free <b>Intervals Companion</b> or built-in <b>Apple Shortcuts</b> in Settings.</div>
        <input type="file" id="health-file-input" class="hidden" accept=".zip,.xml,.gpx,.fit" />
      </div>
    </div>

    <div class="glass-card">
      <div class="card-head">
        <div class="card-title">Logged Runs &amp; Cross-Sport Sessions (${filtered.length})</div>
        <div style="display:flex;gap:6px;">
          <button class="chip-toggle ${activeFilter === "all" ? "active" : ""}" data-filter="all">All</button>
          <button class="chip-toggle ${activeFilter === "running" ? "active" : ""}" data-filter="running">Running</button>
          <button class="chip-toggle ${activeFilter === "cross" ? "active" : ""}" data-filter="cross">Cross-Sport</button>
        </div>
      </div>
      <div class="list-stack">${rowsHtml}</div>
    </div>
  `;

  root.querySelector("#btn-manual-act").addEventListener("click", () => {
    state.activities = null;
    ctx.openLogWorkoutModal();
  });

  root.querySelector("#btn-sync-icu-acts")?.addEventListener("click", async () => {
    try {
      const res = await api.syncIntervals(true, true);
      state.activities = null;
      ctx.showToast(`Pulled ${res.pull?.activities_created ?? 0} new activities · Pushed ${res.push?.pushed ?? 0} workouts`);
      await ctx.refreshDashboard();
    } catch (err) {
      ctx.showToast(err.message);
    }
  });

  root.querySelectorAll("[data-filter]").forEach((btn) => {
    btn.addEventListener("click", () => {
      activeFilter = btn.dataset.filter;
      renderActivities(root, dash, ctx);
    });
  });

  const byId = new Map(acts.map((a) => [a.id, a]));
  root.querySelectorAll(".act-row").forEach((el) => {
    el.addEventListener("click", () => openEditActivityModal(byId.get(el.dataset.id), dash.shoes || [], ctx));
  });

  const dz = root.querySelector("#health-dropzone");
  const inp = root.querySelector("#health-file-input");
  const handleFile = async (file) => {
    if (!file) return;
    ctx.showToast(`Importing ${file.name}…`);
    try {
      const name = file.name.toLowerCase();
      const res =
        name.endsWith(".zip") || name.endsWith(".xml")
          ? await api.uploadAppleHealthExport(file, 365)
          : await api.uploadActivityFile(file);
      state.activities = null;
      ctx.showToast(`Imported ${res.activities_created ?? 0} activities & ${res.metrics_upserted ?? 0} biometric days!`);
      await ctx.refreshDashboard();
    } catch (err) {
      ctx.showToast(err.message);
    }
  };
  dz.addEventListener("click", () => inp.click());
  inp.addEventListener("change", () => handleFile(inp.files[0]));
  dz.addEventListener("dragover", (e) => {
    e.preventDefault();
    dz.classList.add("dragover");
  });
  dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
  dz.addEventListener("drop", (e) => {
    e.preventDefault();
    dz.classList.remove("dragover");
    handleFile(e.dataTransfer.files[0]);
  });
}
