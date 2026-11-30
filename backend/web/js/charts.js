import { esc, fmtPace } from "./format.js";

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
