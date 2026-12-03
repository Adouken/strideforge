class APIError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

async function request(path, { method = "GET", body = undefined, formData = undefined } = {}) {
  const opts = {
    method,
    credentials: "same-origin",
    headers: {},
  };
  if (formData !== undefined) {
    opts.body = formData;
  } else if (body !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(path, opts);
  if (res.status === 401) {
    window.dispatchEvent(new CustomEvent("strideforge:unauthorized"));
    throw new APIError(401, "Session expired");
  }
  const text = await res.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  if (!res.ok) {
    const detail = data?.detail || `Request failed (${res.status})`;
    throw new APIError(res.status, detail);
  }
  return data;
}

export const api = {
  authStatus: () => request("/api/v1/auth/status"),
  login: (passphrase) => request("/api/v1/auth/login", { method: "POST", body: { passphrase } }),
  logout: () => request("/api/v1/auth/logout", { method: "POST" }),

  getStateVersion: () => request("/api/v1/state-version"),
  getDashboard: () => request("/api/v1/dashboard"),
  getAnalytics: () => request("/api/v1/analytics"),
  getBaseline: () => request("/api/v1/baseline"),
  getPlanTypes: () => request("/api/v1/plans/types"),

  previewPlan: (body) => request("/api/v1/plans/preview", { method: "POST", body }),
  createPlan: (body) => request("/api/v1/plans", { method: "POST", body }),
  updatePlan: (id, body) => request(`/api/v1/plans/${id}`, { method: "PATCH", body }),

  getRescheduleOptions: (id) => request(`/api/v1/workouts/${id}/reschedule-options`),
  previewRescheduleWorkout: (id, body) => request(`/api/v1/workouts/${id}/reschedule/preview`, { method: "POST", body }),
  rescheduleWorkout: (id, body) => request(`/api/v1/workouts/${id}/reschedule`, { method: "POST", body }),
  setWorkoutStatus: (id, action) => request(`/api/v1/workouts/${id}/status`, { method: "POST", body: { action } }),
  toggleTreadmill: (id, treadmill_mode) => request(`/api/v1/workouts/${id}/treadmill`, { method: "PATCH", body: { treadmill_mode } }),
  getWatchCard: (id) => request(`/api/v1/workouts/${id}/watch-card`),
  getWorkoutSession: (id, equipment = "") =>
    request(`/api/v1/workouts/${id}/session${equipment ? `?equipment=${encodeURIComponent(equipment)}` : ""}`),
  completeStrengthSession: (id, body) =>
    request(`/api/v1/workouts/${id}/complete-strength`, { method: "POST", body }),
  getStrengthLibrary: (equipment = "") =>
    request(`/api/v1/strength/library${equipment ? `?equipment=${encodeURIComponent(equipment)}` : ""}`),
  getStrengthHistory: () => request("/api/v1/strength/history"),

  addLifeEvent: (planId, body) => request(`/api/v1/plans/${planId}/life-events`, { method: "POST", body }),
  deleteLifeEvent: (eventId) => request(`/api/v1/life-events/${eventId}`, { method: "DELETE" }),

  listActivities: (limit = 80, sport = "") =>
    request(`/api/v1/activities?limit=${limit}${sport ? `&sport=${encodeURIComponent(sport)}` : ""}`),
  getActivity: (id) => request(`/api/v1/activities/${id}`),
  refreshActivityTelemetry: (id) => request(`/api/v1/activities/${id}/refresh-telemetry`, { method: "POST" }),
  createActivity: (body) => request("/api/v1/activities", { method: "POST", body }),
  updateActivity: (id, body) => request(`/api/v1/activities/${id}`, { method: "PATCH", body }),
  deleteActivity: (id) => request(`/api/v1/activities/${id}`, { method: "DELETE" }),

  listShoes: () => request("/api/v1/shoes"),
  createShoe: (body) => request("/api/v1/shoes", { method: "POST", body }),
  updateShoe: (id, body) => request(`/api/v1/shoes/${id}`, { method: "PATCH", body }),
  deleteShoe: (id) => request(`/api/v1/shoes/${id}`, { method: "DELETE" }),

  listAdaptations: () => request("/api/v1/adaptations"),
  evaluateAdaptations: () => request("/api/v1/adaptations/evaluate", { method: "POST" }),
  acceptAdaptation: (id) => request(`/api/v1/adaptations/${id}/accept`, { method: "POST" }),
  dismissAdaptation: (id) => request(`/api/v1/adaptations/${id}/dismiss`, { method: "POST" }),

  coachDebrief: (activityId) => request(`/api/v1/coach/debrief/${activityId}`, { method: "POST" }),
  coachChat: (message) => request("/api/v1/coach/chat", { method: "POST", body: { message } }),

  updateSettings: (body) => request("/api/v1/settings", { method: "PUT", body }),
  testIntervals: (body) => request("/api/v1/integrations/intervals/test", { method: "POST", body }),
  syncIntervals: (pull = true, push = true) =>
    request(`/api/v1/integrations/intervals/sync?pull=${pull}&push=${push}`, { method: "POST" }),
  triggerBackup: () => request("/api/v1/backup", { method: "POST" }),
  getHealthCheckin: (date = "") =>
    request(`/api/v1/health/checkin${date ? `?date=${encodeURIComponent(date)}` : ""}`),
  saveHealthCheckin: (body) => request("/api/v1/health/checkin", { method: "POST", body }),

  uploadAppleHealthExport: (file, lookbackDays = 365) => {
    const fd = new FormData();
    fd.append("file", file);
    return request(`/api/v1/ingest/apple-health-export?lookback_days=${lookbackDays}`, { method: "POST", formData: fd });
  },
  uploadActivityFile: (file) => {
    const fd = new FormData();
    fd.append("file", file);
    return request("/api/v1/ingest/activity-file", { method: "POST", formData: fd });
  },
};
