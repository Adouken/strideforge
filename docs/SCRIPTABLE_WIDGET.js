// StrideForge — iPhone Home Screen & Lock Screen Widget for Scriptable (Free iOS App)
//
// Setup:
// 1. Install "Scriptable" from the iOS App Store (free).
// 2. Create a new script in Scriptable and paste this entire file.
// 3. Set SERVER_URL and API_TOKEN below to match your Unraid server & API_TOKEN variable.
// 4. Add a Scriptable widget (Small, Medium, or Lock Screen Circular/Rectangular) and select this script.

const SERVER_URL = "http://192.168.0.50:8090"; // Or https://your-tailscale-or-domain
const API_TOKEN = "change-me-long-random-token";

const CACHE_FILE = "strideforge-widget-cache.json";

function fmtPace(secPerUnit, unitSystem) {
  if (!secPerUnit || secPerUnit <= 0) return "--:--";
  const mins = Math.floor(secPerUnit / 60);
  const secs = Math.round(secPerUnit % 60);
  const padded = String(secs === 60 ? 0 : secs).padStart(2, "0");
  const adjMins = secs === 60 ? mins + 1 : mins;
  return `${adjMins}:${padded}/${unitSystem === "mi" ? "mi" : "km"}`;
}

async function loadSummary() {
  const fm = FileManager.local();
  const cachePath = fm.joinPath(fm.documentsDirectory(), CACHE_FILE);

  try {
    const req = new Request(`${SERVER_URL.replace(/\/+$/, "")}/api/v1/widget-summary`);
    req.timeoutInterval = 8;
    req.headers = { Authorization: `Bearer ${API_TOKEN}` };
    const data = await req.loadJSON();
    if (data && typeof data.readiness_score === "number") {
      fm.writeString(cachePath, JSON.stringify(data));
      return { data, offline: false };
    }
  } catch (_err) {
    // Fall back to cached snapshot when away from LAN/offline
  }

  if (fm.fileExists(cachePath)) {
    try {
      const cached = JSON.parse(fm.readString(cachePath));
      return { data: cached, offline: true };
    } catch (_err) {}
  }

  return {
    data: {
      unit_system: "km",
      plan_name: "StrideForge",
      days_to_race: null,
      predicted_race_label: "—",
      weekly_done_dist: 0,
      weekly_target_dist: 0,
      readiness_score: 75,
      readiness_status: "good",
      acwr: 1.0,
      pending_adaptations: 0,
      next_workout: null,
    },
    offline: true,
  };
}

function readinessColor(score) {
  if (score >= 80) return new Color("#10B981");
  if (score >= 65) return new Color("#14B8A6");
  if (score >= 50) return new Color("#F59E0B");
  return new Color("#EF4444");
}

function buildWidget(summary, offline) {
  const w = new ListWidget();
  w.url = SERVER_URL;
  w.refreshAfterDate = new Date(Date.now() + 30 * 60 * 1000);

  const family = config.widgetFamily || "medium";
  const unit = summary.unit_system || "km";
  const emerald = new Color("#10B981");
  const indigo = new Color("#6366F1");
  const textPrimary = new Color("#F8FAFC");
  const textMuted = new Color("#94A3B8");
  const rColor = readinessColor(summary.readiness_score ?? 75);

  if (family === "accessoryCircular") {
    const scoreTxt = w.addText(`${Math.round(summary.readiness_score ?? 0)}`);
    scoreTxt.font = Font.boldSystemFont(15);
    scoreTxt.centerAlignText();
    const lbl = w.addText(summary.next_workout ? `${summary.next_workout.dist_label}` : "REST");
    lbl.font = Font.mediumSystemFont(9);
    lbl.centerAlignText();
    return w;
  }

  if (family === "accessoryRectangular") {
    const line1 = w.addText(
      summary.next_workout ? `Next: ${summary.next_workout.title}` : "StrideForge · Rest Day"
    );
    line1.font = Font.boldSystemFont(12);
    line1.lineLimit = 1;

    const paceStr = summary.next_workout?.target_pace_sec
      ? ` @ ${fmtPace(summary.next_workout.target_pace_sec, unit)}`
      : "";
    const line2 = w.addText(
      summary.next_workout ? `${summary.next_workout.dist_label}${paceStr}` : `Ready ${Math.round(summary.readiness_score)}%`
    );
    line2.font = Font.mediumSystemFont(11);

    const line3 = w.addText(
      `Wk ${summary.weekly_done_dist}/${summary.weekly_target_dist} ${unit} · Rdy ${Math.round(summary.readiness_score)}%`
    );
    line3.font = Font.systemFont(10);
    return w;
  }

  const grad = new LinearGradient();
  grad.colors = [new Color("#0B0E14"), new Color("#151B26")];
  grad.locations = [0, 1];
  w.backgroundGradient = grad;
  w.setPadding(14, 14, 14, 14);

  const header = w.addStack();
  header.layoutHorizontally();
  header.centerAlignContent();
  const title = header.addText(offline ? "STRIDEFORGE · CACHE" : "STRIDEFORGE");
  title.font = Font.boldSystemFont(10);
  title.textColor = indigo;
  header.addSpacer();

  if (summary.days_to_race !== null && summary.days_to_race !== undefined) {
    const race = header.addText(`${summary.days_to_race}d to race`);
    race.font = Font.semiboldSystemFont(10);
    race.textColor = textMuted;
  }

  w.addSpacer(6);

  if (family === "small") {
    const nextW = summary.next_workout;
    const wTitle = w.addText(nextW ? nextW.title : "Rest & Recover");
    wTitle.font = Font.boldSystemFont(15);
    wTitle.textColor = textPrimary;
    wTitle.lineLimit = 2;
    w.addSpacer(4);

    const meta = w.addText(
      nextW
        ? `${nextW.dist_label}${nextW.target_pace_sec ? ` · ${fmtPace(nextW.target_pace_sec, unit)}` : ""}`
        : `Readiness ${Math.round(summary.readiness_score)}%`
    );
    meta.font = Font.semiboldSystemFont(12);
    meta.textColor = emerald;
    w.addSpacer();

    const foot = w.addText(`Wk ${summary.weekly_done_dist}/${summary.weekly_target_dist} ${unit}`);
    foot.font = Font.mediumSystemFont(11);
    foot.textColor = textMuted;
    return w;
  }

  // Medium widget
  const body = w.addStack();
  body.layoutHorizontally();
  body.centerAlignContent();

  const left = body.addStack();
  left.layoutVertically();
  const nextW = summary.next_workout;
  const lbl = left.addText(nextW ? `NEXT · ${nextW.date_label}` : "TODAY");
  lbl.font = Font.boldSystemFont(10);
  lbl.textColor = textMuted;

  const wName = left.addText(nextW ? nextW.title : "Rest Day");
  wName.font = Font.boldSystemFont(17);
  wName.textColor = textPrimary;
  wName.lineLimit = 1;

  const wDetail = left.addText(
    nextW
      ? `${nextW.dist_label}${nextW.target_pace_sec ? ` · ${fmtPace(nextW.target_pace_sec, unit)}` : ""}`
      : "No scheduled run today"
  );
  wDetail.font = Font.semiboldSystemFont(12);
  wDetail.textColor = emerald;

  body.addSpacer();

  const right = body.addStack();
  right.layoutVertically();
  const rHead = right.addText("READINESS");
  rHead.font = Font.boldSystemFont(9);
  rHead.textColor = textMuted;
  const rVal = right.addText(`${Math.round(summary.readiness_score)}%`);
  rVal.font = Font.boldSystemFont(22);
  rVal.textColor = rColor;
  const acwrTxt = right.addText(`ACWR ${Number(summary.acwr || 1.0).toFixed(2)}`);
  acwrTxt.font = Font.mediumSystemFont(10);
  acwrTxt.textColor = textMuted;

  w.addSpacer(8);

  const footer = w.addStack();
  footer.layoutHorizontally();
  const wkTxt = footer.addText(
    `Week: ${summary.weekly_done_dist} / ${summary.weekly_target_dist} ${unit}`
  );
  wkTxt.font = Font.mediumSystemFont(11);
  wkTxt.textColor = textMuted;
  footer.addSpacer();
  const insTxt = footer.addText(
    summary.pending_adaptations > 0
      ? `${summary.pending_adaptations} Coach Insight`
      : summary.predicted_race_label !== "—"
        ? `Pred ${summary.predicted_race_label}`
        : ""
  );
  insTxt.font = Font.semiboldSystemFont(11);
  insTxt.textColor = summary.pending_adaptations > 0 ? new Color("#F59E0B") : indigo;

  return w;
}

const { data, offline } = await loadSummary();
const widget = buildWidget(data, offline);
if (config.runsInWidget) {
  Script.setWidget(widget);
} else {
  await widget.presentMedium();
}
Script.complete();
