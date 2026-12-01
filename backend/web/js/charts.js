import { esc, fmtDuration, fmtPace } from "./format.js";

export function renderStepProfileSVG(steps, height = 56) {
  if (!Array.isArray(steps) || !steps.length) return "";
  const flat = [];
  for (const st of steps) {
    if (st.repeat_count && Array.isArray(st.steps)) {
      for (let i = 0; i < st.repeat_count; i++) {
        for (const sub of st.steps) flat.push(sub);
      }
    } else {
      flat.push(st);
    }
  }
  const kindMeta = {
    warmup: { h: 0.36, color: "#14B8A6" },
    cooldown: { h: 0.32, color: "#14B8A6" },
    easy: { h: 0.42, color: "#10B981" },
    steady: { h: 0.46, color: "#10B981" },
    run_walk: { h: 0.44, color: "#10B981" },
    recovery: { h: 0.25, color: "#64748B" },
    tempo: { h: 0.72, color: "#F59E0B" },
    work: { h: 0.92, color: "#A855F7" },
    hills: { h: 0.88, color: "#A855F7" },
    strides: { h: 0.96, color: "#EF4444" },
  };
  const weights = flat.map((st) => {
    const val = Number(st.duration_value || 60);
    return st.duration_type === "distance_m" ? Math.max(120, val / 3.2) : Math.max(20, val);
  });
  const totalW = weights.reduce((a, b) => a + b, 0) || 1;
  const W = 320;
  let x = 0;
  const rects = flat
    .map((st, idx) => {
      const w = Math.max(3, (weights[idx] / totalW) * W - 1.5);
      const m = kindMeta[st.kind] || { h: 0.5, color: "#6366F1" };
      const barH = Math.round(height * m.h);
      const y = height - barH;
      const svgRect = `<rect x="${x.toFixed(1)}" y="${y}" width="${w.toFixed(1)}" height="${barH}" rx="3" fill="${m.color}" opacity="0.92"><title>${esc(st.label || st.kind)}</title></rect>`;
      x += w + 1.5;
      return svgRect;
    })
    .join("");

  return `<svg viewBox="0 0 ${W} ${height}" style="width:100%;height:${height}px;display:block;" preserveAspectRatio="none">${rects}</svg>`;
}

export function renderWeeklyLoadSVG(weeklySeries) {
  if (!Array.isArray(weeklySeries) || !weeklySeries.length) {
    return `<div class="muted" style="padding:20px 0;text-align:center;">No weekly load data yet.</div>`;
  }
  const W = 540;
  const H = 170;
  const padB = 26;
  const chartH = H - padB - 10;
  const maxLoad = Math.max(60, ...weeklySeries.map((w) => w.running_load + w.cross_sport_load));
  const barSlot = W / weeklySeries.length;
  const barW = Math.max(12, barSlot * 0.58);

  const bars = weeklySeries
    .map((w, i) => {
      const x = i * barSlot + (barSlot - barW) / 2;
      const runH = (w.running_load / maxLoad) * chartH;
      const crossH = (w.cross_sport_load / maxLoad) * chartH;
      const runY = chartH - runH + 6;
      const crossY = runY - crossH;
      const lbl = w.week_start.slice(5);
      return `
        <g>
          <rect x="${x.toFixed(1)}" y="${runY.toFixed(1)}" width="${barW.toFixed(1)}" height="${Math.max(0, runH).toFixed(1)}" rx="4" fill="#10B981">
            <title>${esc(w.week_start)}: Running Load ${w.running_load} (${w.running_km} km)</title>
          </rect>
          ${crossH > 0 ? `<rect x="${x.toFixed(1)}" y="${crossY.toFixed(1)}" width="${barW.toFixed(1)}" height="${crossH.toFixed(1)}" rx="4" fill="#6366F1"><title>Cross-Sport Load ${w.cross_sport_load}</title></rect>` : ""}
          ${i % 2 === 0 ? `<text x="${(x + barW / 2).toFixed(1)}" y="${H - 6}" text-anchor="middle" fill="#64748B" font-size="10">${esc(lbl)}</text>` : ""}
        </g>
      `;
    })
    .join("");

  return `
    <svg viewBox="0 0 ${W} ${H}" style="width:100%;height:170px;display:block;">
      <line x1="0" y1="${chartH + 6}" x2="${W}" y2="${chartH + 6}" stroke="rgba(148,163,184,0.22)" />
      ${bars}
    </svg>
  `;
}

export function renderReadinessTrendSVG(series) {
  if (!Array.isArray(series) || series.length < 2) {
    return `<div class="muted" style="padding:20px 0;text-align:center;">Sync more days to view Readiness &amp; ACWR trends.</div>`;
  }
  const W = 540;
  const H = 155;
  const padX = 8;
  const padY = 12;
  const plotH = H - padY * 2 - 14;
  const pts = series
    .map((r, i) => {
      const x = padX + (i / (series.length - 1)) * (W - padX * 2);
      const y = padY + (1 - Math.max(0, Math.min(100, r.readiness_score)) / 100) * plotH;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");

  const acwrPts = series
    .map((r, i) => {
      const x = padX + (i / (series.length - 1)) * (W - padX * 2);
      const norm = Math.max(0, Math.min(2.0, r.acwr)) / 2.0;
      const y = padY + (1 - norm) * plotH;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");

  return `
    <svg viewBox="0 0 ${W} ${H}" style="width:100%;height:155px;display:block;">
      <polyline fill="none" stroke="#10B981" stroke-width="2.5" stroke-linejoin="round" points="${pts}" />
      <polyline fill="none" stroke="#F59E0B" stroke-width="2" stroke-dasharray="4 3" points="${acwrPts}" />
      <text x="${padX}" y="${H - 3}" fill="#10B981" font-size="10">● Readiness (0-100)</text>
      <text x="${padX + 135}" y="${H - 3}" fill="#F59E0B" font-size="10">-- ACWR (0-2.0)</text>
    </svg>
  `;
}

export function renderSplitsBarHTML(splits) {
  if (!Array.isArray(splits) || !splits.length) return "";
  const paces = splits.map((s) => Number(s.pace_sec_km || 0)).filter((p) => p > 0);
  if (!paces.length) return "";
  const maxP = Math.max(...paces);
  const minP = Math.min(...paces);
  return `
    <div style="display:flex;flex-direction:column;gap:5px;margin-top:8px;">
      ${splits
        .slice(0, 16)
        .map((s) => {
          const p = Number(s.pace_sec_km || maxP);
          const pct = maxP === minP ? 75 : 45 + ((maxP - p) / (maxP - minP)) * 55;
          const lbl = s.label || `Km ${s.split}`;
          const hrTag = s.avg_hr ? `<span class="muted num" style="width:52px;text-align:right;">${Math.round(s.avg_hr)} bpm</span>` : "";
          return `
            <div style="display:flex;align-items:center;gap:8px;font-size:11px;">
              <span class="muted num" style="min-width:68px;max-width:90px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;" title="${esc(lbl)}">${esc(lbl)}</span>
              <div class="progress-track" style="flex:1;height:6px;">
                <div class="progress-fill" style="width:${pct.toFixed(0)}%;background:var(--emerald);"></div>
              </div>
              ${hrTag}
              <span class="num" style="width:66px;text-align:right;">${esc(fmtPace(p))}</span>
            </div>
          `;
        })
        .join("")}
    </div>
  `;
}

export function renderHRSeriesSVG(hrSeries, avgHr = null, maxHr = null) {
  if (!Array.isArray(hrSeries) || hrSeries.length < 3) return "";
  const vals = hrSeries.map((v) => Number(v)).filter((v) => Number.isFinite(v) && v > 0);
  if (vals.length < 3) return "";
  const W = 420;
  const H = 105;
  const padX = 8;
  const padY = 12;
  const plotH = H - padY * 2 - 14;
  const minV = Math.min(...vals);
  const maxV = Math.max(...vals);
  const span = Math.max(10, maxV - minV);
  const pts = vals
    .map((v, i) => {
      const x = padX + (i / (vals.length - 1)) * (W - padX * 2);
      const y = padY + (1 - (v - minV) / span) * plotH;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
  const avgDisp = avgHr ? Math.round(avgHr) : Math.round(vals.reduce((a, b) => a + b, 0) / vals.length);
  const maxDisp = maxHr ? Math.round(maxHr) : Math.round(maxV);
  return `
    <div style="margin-top:6px;">
      <div class="kpi-label" style="margin-bottom:4px;">Heart Rate Profile</div>
      <svg viewBox="0 0 ${W} ${H}" style="width:100%;height:105px;display:block;background:rgba(255,255,255,0.02);border:1px solid var(--border);border-radius:10px;">
        <polyline fill="none" stroke="#EF4444" stroke-width="2" stroke-linejoin="round" points="${pts}" />
        <text x="${padX}" y="${H - 4}" fill="#94A3B8" font-size="10">Min ${Math.round(minV)} bpm</text>
        <text x="${Math.round(W * 0.4)}" y="${H - 4}" fill="#F87171" font-size="10">Avg ${avgDisp} bpm</text>
        <text x="${W - padX}" y="${H - 4}" text-anchor="end" fill="#FCA5A5" font-size="10">Max ${maxDisp} bpm</text>
      </svg>
    </div>
  `;
}

const HR_ZONE_COLORS = ["#94A3B8", "#14B8A6", "#10B981", "#F59E0B", "#EF4444"];

export function renderHRZonesBarHTML(zonesBreakdown) {
  if (!Array.isArray(zonesBreakdown) || !zonesBreakdown.length) return "";
  const active = zonesBreakdown.filter((z) => Number(z.pct || 0) > 0);
  if (!active.length) return "";

  const segments = zonesBreakdown
    .map((z, idx) => {
      const pct = Number(z.pct || 0);
      if (pct <= 0) return "";
      const color = HR_ZONE_COLORS[idx] || "#6366F1";
      return `<div style="width:${pct}%;height:100%;background:${color};" title="${esc(z.name)}: ${pct}% (${fmtDuration(z.seconds)})"></div>`;
    })
    .join("");

  const legend = zonesBreakdown
    .map((z, idx) => {
      const color = HR_ZONE_COLORS[idx] || "#6366F1";
      return `
        <span style="display:inline-flex;align-items:center;gap:4px;font-size:11px;padding:2px 7px;border-radius:999px;background:rgba(255,255,255,0.04);border:1px solid var(--border);">
          <span style="width:7px;height:7px;border-radius:50%;background:${color};display:inline-block;"></span>
          <span>Z${z.zone}</span>
          <span class="num muted">${Number(z.pct || 0).toFixed(0)}% · ${fmtDuration(z.seconds || 0)}</span>
        </span>
      `;
    })
    .join("");

  return `
    <div style="margin-top:6px;">
      <div class="kpi-label" style="margin-bottom:5px;">Time in Heart Rate Zones</div>
      <div style="display:flex;width:100%;height:10px;border-radius:999px;overflow:hidden;background:rgba(255,255,255,0.06);">${segments}</div>
      <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px;">${legend}</div>
    </div>
  `;
}

export function renderSplitsTableHTML(splits, hrZones = []) {
  if (!Array.isArray(splits) || !splits.length) return "";
  const paces = splits.map((s) => Number(s.pace_sec_km || 0)).filter((p) => p > 0);
  if (!paces.length) return "";
  const maxP = Math.max(...paces);
  const minP = Math.min(...paces);
  const hasElev = splits.some((s) => Number(s.elev_gain_m || 0) > 0 || Number(s.elev_loss_m || 0) > 0);

  const colorForHr = (bpm) => {
    if (!bpm || !Array.isArray(hrZones) || hrZones.length < 5) return "#F87171";
    const val = Number(bpm);
    for (let i = 4; i >= 0; i--) {
      if (val >= Number(hrZones[i].min_bpm || 999)) return HR_ZONE_COLORS[i];
    }
    return HR_ZONE_COLORS[0];
  };

  const rows = splits
    .map((s) => {
      const p = Number(s.pace_sec_km || maxP);
      const pct = maxP === minP ? 80 : 42 + ((maxP - p) / (maxP - minP)) * 58;
      const isFastest = paces.length > 1 && Math.abs(p - minP) < 0.2;
      const lbl = s.label || `Km ${s.split}`;
      const hr = s.avg_hr ? Math.round(s.avg_hr) : null;
      const hrMaxTip = s.max_hr ? ` title="Max ${Math.round(s.max_hr)} bpm"` : "";
      const elevGain = Math.round(s.elev_gain_m || 0);
      const elevLoss = Math.round(s.elev_loss_m || 0);
      const elevTxt = elevGain || elevLoss ? `+${elevGain}m${elevLoss ? ` / -${elevLoss}m` : ""}` : "—";

      return `
        <tr>
          <td class="num" style="font-weight:600;white-space:nowrap;">${esc(lbl)}</td>
          <td style="min-width:135px;">
            <div style="display:flex;align-items:center;gap:8px;">
              <div class="progress-track" style="flex:1;height:7px;">
                <div class="progress-fill" style="width:${pct.toFixed(0)}%;background:${isFastest ? "#34D399" : "var(--emerald)"};"></div>
              </div>
              <span class="num ${isFastest ? "emerald" : ""}" style="font-weight:${isFastest ? "700" : "600"};min-width:66px;text-align:right;">${esc(fmtPace(p))}${isFastest ? " ★" : ""}</span>
            </div>
          </td>
          <td class="num muted" style="white-space:nowrap;">${s.duration_s ? esc(fmtDuration(s.duration_s)) : "—"}</td>
          <td class="num" style="white-space:nowrap;"${hrMaxTip}>
            ${
              hr
                ? `<span style="display:inline-flex;align-items:center;gap:5px;"><span style="width:7px;height:7px;border-radius:50%;background:${colorForHr(hr)};display:inline-block;"></span>${hr} bpm</span>`
                : `<span class="muted">—</span>`
            }
          </td>
          ${hasElev ? `<td class="num muted" style="white-space:nowrap;">${esc(elevTxt)}</td>` : ""}
        </tr>
      `;
    })
    .join("");

  return `
    <div class="table-wrap">
      <table class="data-table">
        <thead>
          <tr>
            <th>Split</th>
            <th>Pace</th>
            <th>Time</th>
            <th>Avg HR</th>
            ${hasElev ? "<th>Elev</th>" : ""}
          </tr>
        </thead>
        <tbody>${rows}</tbody>
      </table>
    </div>
  `;
}

export function renderSleepTrendSVG(series, targetHours = 7.5) {
  const days = Array.isArray(series) ? series : [];
  const logged = days.filter((d) => Number(d?.sleep_hours || 0) > 0);
  if (!logged.length) {
    return `<div class="muted" style="padding:16px 0;text-align:center;font-size:12px;">No sleep duration logged yet — sync Intervals Companion, Apple Shortcuts, or tap + Log Sleep.</div>`;
  }

  const W = 540;
  const H = 155;
  const padT = 14;
  const padB = 24;
  const chartH = H - padT - padB;
  const goal = Number(targetHours || 7.5);
  const maxY = Math.max(10.0, goal + 1.5, ...logged.map((d) => Number(d.sleep_hours || 0)));
  const slot = W / Math.max(1, days.length);
  const barW = Math.max(6, Math.min(28, slot * 0.62));
  const goalY = padT + (1 - Math.min(1, goal / maxY)) * chartH;
  const labelEvery = days.length > 16 ? 5 : 2;

  const bars = days
    .map((d, i) => {
      const h = Number(d?.sleep_hours || 0);
      const x = i * slot + (slot - barW) / 2;
      const lbl = String(d?.date || "").slice(5);
      const barH = h > 0 ? Math.max(4, (h / maxY) * chartH) : 3;
      const y = padT + chartH - barH;
      const fill =
        h <= 0
          ? "rgba(148,163,184,0.22)"
          : h >= goal - 0.25
            ? "#10B981"
            : h >= goal - 1.25
              ? "#F59E0B"
              : "#EF4444";
      const tip =
        h > 0
          ? `${d.date}: ${h.toFixed(1)}h${d.sleep_score ? ` (Score ${Math.round(d.sleep_score)})` : ""}`
          : `${d.date}: No sleep data`;
      return `
        <g>
          <rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${barH.toFixed(1)}" rx="3" fill="${fill}">
            <title>${esc(tip)}</title>
          </rect>
          ${i % labelEvery === 0 ? `<text x="${(x + barW / 2).toFixed(1)}" y="${H - 5}" text-anchor="middle" fill="#64748B" font-size="10">${esc(lbl)}</text>` : ""}
        </g>
      `;
    })
    .join("");

  return `
    <svg viewBox="0 0 ${W} ${H}" style="width:100%;height:155px;display:block;">
      <line x1="0" y1="${padT + chartH}" x2="${W}" y2="${padT + chartH}" stroke="rgba(148,163,184,0.22)" />
      <line x1="0" y1="${goalY.toFixed(1)}" x2="${W}" y2="${goalY.toFixed(1)}" stroke="rgba(99,102,241,0.65)" stroke-width="1.5" stroke-dasharray="4 3" />
      <text x="${W - 4}" y="${Math.max(10, goalY - 4).toFixed(1)}" text-anchor="end" fill="#818CF8" font-size="10">${goal.toFixed(1)}h goal</text>
      ${bars}
    </svg>
  `;
}

export function renderBiometricsTrendSVG(series) {
  const days = Array.isArray(series) ? series : [];
  const hrvPts = days.map((d, i) => ({ i, v: Number(d?.hrv_ms || 0), date: d?.date })).filter((p) => p.v > 0);
  const rhrPts = days.map((d, i) => ({ i, v: Number(d?.resting_hr || 0), date: d?.date })).filter((p) => p.v > 0);
  if (hrvPts.length < 2 && rhrPts.length < 2) {
    return `<div class="muted" style="padding:16px 0;text-align:center;font-size:12px;">Sync at least 2 days of HRV or Resting HR to plot trends.</div>`;
  }

  const W = 540;
  const H = 155;
  const padX = 10;
  const padY = 12;
  const plotH = H - padY * 2 - 16;
  const n = Math.max(2, days.length);
  const xFor = (idx) => padX + (idx / (n - 1)) * (W - padX * 2);

  let hrvPoly = "";
  let hrvDots = "";
  if (hrvPts.length >= 2) {
    const minH = Math.min(...hrvPts.map((p) => p.v)) - 5;
    const maxH = Math.max(...hrvPts.map((p) => p.v)) + 5;
    const spanH = Math.max(10, maxH - minH);
    const coords = hrvPts.map((p) => ({
      x: xFor(p.i),
      y: padY + (1 - (p.v - minH) / spanH) * plotH,
      p,
    }));
    hrvPoly = `<polyline fill="none" stroke="#6366F1" stroke-width="2.3" stroke-linejoin="round" points="${coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" ")}" />`;
    hrvDots = coords
      .map((c) => `<circle cx="${c.x.toFixed(1)}" cy="${c.y.toFixed(1)}" r="2.8" fill="#818CF8"><title>${esc(c.p.date)}: HRV ${Math.round(c.p.v)} ms</title></circle>`)
      .join("");
  }

  let rhrPoly = "";
  let rhrDots = "";
  if (rhrPts.length >= 2) {
    const minR = Math.min(...rhrPts.map((p) => p.v)) - 3;
    const maxR = Math.max(...rhrPts.map((p) => p.v)) + 3;
    const spanR = Math.max(6, maxR - minR);
    const coords = rhrPts.map((p) => ({
      x: xFor(p.i),
      y: padY + (1 - (p.v - minR) / spanR) * plotH,
      p,
    }));
    rhrPoly = `<polyline fill="none" stroke="#EF4444" stroke-width="2" stroke-dasharray="4 3" points="${coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" ")}" />`;
    rhrDots = coords
      .map((c) => `<circle cx="${c.x.toFixed(1)}" cy="${c.y.toFixed(1)}" r="2.5" fill="#F87171"><title>${esc(c.p.date)}: Resting HR ${Math.round(c.p.v)} bpm</title></circle>`)
      .join("");
  }

  return `
    <svg viewBox="0 0 ${W} ${H}" style="width:100%;height:155px;display:block;">
      ${hrvPoly}
      ${hrvDots}
      ${rhrPoly}
      ${rhrDots}
      <text x="${padX}" y="${H - 3}" fill="#818CF8" font-size="10">● HRV (ms)</text>
      <text x="${padX + 90}" y="${H - 3}" fill="#F87171" font-size="10">-- Resting HR (bpm)</text>
    </svg>
  `;
}

export function renderReadinessBreakdownHTML(breakdown) {
  if (!Array.isArray(breakdown) || !breakdown.length) return "";
  return `
    <div style="display:flex;flex-direction:column;gap:4px;margin-top:8px;padding-top:8px;border-top:1px solid var(--border);">
      ${breakdown
        .map((item) => {
          const d = Number(item.delta || 0);
          const isBase = item.factor === "base";
          const deltaStr = isBase ? `${Math.round(d)}` : `${d > 0 ? "+" : ""}${d.toFixed(1)}`;
          const cls = isBase ? "muted" : d > 0 ? "emerald" : d < 0 ? "coral" : "muted";
          return `
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;font-size:11px;">
              <span><b>${esc(item.label)}</b> <span class="muted">${esc(item.detail || "")}</span></span>
              <span class="num ${cls}" style="font-weight:700;white-space:nowrap;">${esc(deltaStr)}</span>
            </div>
          `;
        })
        .join("")}
    </div>
  `;
}
