export const KM_TO_MI = 1.609344;

export const state = {
  theme: localStorage.getItem("sf_theme") || "dark",
  dashboard: null,
  analytics: null,
  adaptations: null,
  activities: null,
};

export function esc(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

export function unitSystem() {
  return state.dashboard?.profile?.unit_system || "km";
}

export function fmtDist(km, { decimals = 1 } = {}) {
  const val = Number(km || 0);
  const u = unitSystem();
  const disp = u === "mi" ? val / KM_TO_MI : val;
  return `${disp.toFixed(decimals)} ${u}`;
}

export function fmtDistFromMeters(meters, opts) {
  return fmtDist(Number(meters || 0) / 1000, opts);
}

export function fmtPace(secPerKm) {
  const s = Number(secPerKm || 0);
  if (!s || s <= 0) return "—";
  const u = unitSystem();
  const secUnit = u === "mi" ? s * KM_TO_MI : s;
  const total = Math.round(secUnit);
  const mins = Math.floor(total / 60);
  const secs = total % 60;
  return `${mins}:${String(secs).padStart(2, "0")}/${u}`;
}

export function fmtPaceRange(fastSecKm, slowSecKm) {
  if (!fastSecKm && !slowSecKm) return "Easy / Open";
  if (fastSecKm && slowSecKm) {
    const u = unitSystem();
    const factor = u === "mi" ? KM_TO_MI : 1;
    const f = Math.round(fastSecKm * factor);
    const s = Math.round(slowSecKm * factor);
    return `${Math.floor(f / 60)}:${String(f % 60).padStart(2, "0")}–${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}/${u}`;
  }
  return fmtPace(fastSecKm || slowSecKm);
}

export function fmtTreadmill(secPerKm, inclinePct = 1.0) {
  const s = Number(secPerKm || 0);
  if (!s || s <= 0) return "—";
  const baseKmh = 3600 / s;
  const adjKmh = Math.max(3.5, baseKmh - Math.max(0, inclinePct - 1.0) * 0.25);
  const u = unitSystem();
  if (u === "mi") {
    return `${(adjKmh / KM_TO_MI).toFixed(1)} mph @ ${inclinePct.toFixed(1)}%`;
  }
  return `${adjKmh.toFixed(1)} km/h @ ${inclinePct.toFixed(1)}%`;
}

export function fmtDuration(seconds) {
  if (seconds === null || seconds === undefined) return "—";
  const total = Math.round(Number(seconds));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  if (h > 0) return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  return `${m}:${String(s).padStart(2, "0")}`;
}

export function parseTimeToSeconds(raw) {
  const txt = String(raw ?? "").trim();
  if (!txt) return null;
  const parts = txt.split(":").map((p) => Number(p.trim()));
  if (parts.some((n) => !Number.isFinite(n) || n < 0)) return null;
  if (parts.length === 2) return Math.round(parts[0] * 60 + parts[1]);
  if (parts.length === 3) return Math.round(parts[0] * 3600 + parts[1] * 60 + parts[2]);
  return null;
}

export function goalFeasibilityBadge(feasibility) {
  const m = {
    on_track: { cls: "badge-emerald", label: "On Track" },
    achievable: { cls: "badge-teal", label: "Achievable" },
    stretch: { cls: "badge-amber", label: "Stretch Goal" },
    ambitious: { cls: "badge-coral", label: "Ambitious" },
  };
  return m[feasibility] || { cls: "badge-muted", label: feasibility || "Goal" };
}

export function fmtDate(iso) {
  if (!iso) return "—";
  const d = new Date(`${iso.slice(0, 10)}T00:00:00`);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

export function fmtDayPill(iso) {
  const d = new Date(`${iso.slice(0, 10)}T00:00:00`);
  if (Number.isNaN(d.getTime())) return { dow: "—", dom: "—" };
  return {
    dow: d.toLocaleDateString("en-GB", { weekday: "short" }),
    dom: d.getDate(),
  };
}

export function todayISO() {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}

export function workoutBadge(workoutType, category = "run") {
  if (category === "strength") return { cls: "badge-indigo", label: "Strength", color: "#6366F1" };
  if (category === "mobility") return { cls: "badge-teal", label: "Mobility", color: "#14B8A6" };
  const map = {
    easy: { cls: "badge-emerald", label: "Easy", color: "#10B981" },
    easy_strides: { cls: "badge-emerald", label: "Easy + Strides", color: "#10B981" },
    recovery: { cls: "badge-teal", label: "Recovery", color: "#14B8A6" },
    run_walk: { cls: "badge-emerald", label: "Run/Walk", color: "#10B981" },
    tempo: { cls: "badge-amber", label: "Tempo", color: "#F59E0B" },
    intervals: { cls: "badge-violet", label: "Intervals", color: "#A855F7" },
    hills: { cls: "badge-violet", label: "Hills", color: "#A855F7" },
    long_easy: { cls: "badge-emerald", label: "Long Easy", color: "#10B981" },
    long_progressive: { cls: "badge-amber", label: "Progressive Long", color: "#F59E0B" },
    long_race_pace: { cls: "badge-amber", label: "Race Pace Long", color: "#F59E0B" },
    race_a: { cls: "badge-coral", label: "Goal Race", color: "#EF4444" },
    race_b: { cls: "badge-coral", label: "B-Race", color: "#EF4444" },
  };
  return map[workoutType] || { cls: "badge-muted", label: workoutType || "Run", color: "#94A3B8" };
}

export function readinessBadge(status) {
  const m = {
    optimal: "badge-emerald",
    good: "badge-teal",
    caution: "badge-amber",
    recover: "badge-coral",
  };
  return m[status] || "badge-muted";
}

export function sportIcon(sportType) {
  const m = {
    running: "🏃",
    padel: "🎾",
    tennis: "🎾",
    squash: "🏸",
    cycling: "🚴",
    strength: "🏋️",
    hiit: "🔥",
    swimming: "🏊",
    walking: "🚶",
    hiking: "🥾",
    mobility: "🧘",
  };
  return m[sportType] || "⚡";
}

export function getAppVersion() {
  return document.querySelector('meta[name="strideforge-version"]')?.content || "dev";
}
