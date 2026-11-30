import { api } from "../api.js";
import { esc, fmtDate } from "../format.js";

const chatLog = [];

export async function renderCoach(root, dash, ctx) {
  const proposals = await api.listAdaptations();
  const aiEnabled = Boolean(dash.profile?.ai_enabled);
  const r = dash.readiness || {};

  const historyHtml = proposals.length
    ? proposals
        .map((p) => {
          const badgeCls =
            p.status === "accepted" ? "badge-emerald" : p.status === "dismissed" ? "badge-muted" : "badge-amber";
          return `
            <div class="row-item">
              <div style="min-width:0;">
                <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                  <span class="badge ${badgeCls}">${esc(p.status.toUpperCase())}</span>
                  <span class="row-title">${esc(p.title)}</span>
                </div>
                <div class="row-sub" style="margin-top:4px;">${esc(p.summary)}</div>
                <div class="dim" style="font-size:11px;margin-top:4px;">Created ${fmtDate(p.created_at)}</div>
              </div>
              ${
                p.status === "pending"
                  ? `<div class="row-right">
                       <button class="btn btn-primary btn-sm btn-c-accept" data-id="${esc(p.id)}">Accept</button>
                       <button class="btn btn-sm btn-c-dismiss" data-id="${esc(p.id)}">Dismiss</button>
                     </div>`
                  : ""
              }
            </div>
          `;
        })
        .join("")
    : `<div class="muted" style="font-size:13px;">No adaptation events yet. As you complete workouts and sync Apple Health metrics, Pace Insights &amp; Recovery Guardrails appear here.</div>`;

  const chatRows = chatLog
    .map(
      (msg) => `
      <div class="row-item" style="flex-direction:column;align-items:stretch;">
        <div class="kpi-label">${msg.role === "user" ? "You" : "StrideForge Coach"}</div>
        <div style="font-size:13px;">${esc(msg.text)}</div>
      </div>
    `
    )
    .join("");

  root.innerHTML = `
    <div class="glass-card">
      <div class="card-head">
        <div>
          <div class="card-title">Deterministic Adaptation Engine</div>
          <div class="card-sub">Current Readiness: ${Math.round(r.readiness_score ?? 80)}/100 (${esc(r.readiness_status ?? "good")}) · ACWR ${Number(r.acwr ?? 1.0).toFixed(2)}</div>
        </div>
        <button class="btn btn-primary btn-sm" id="btn-run-eval">↻ Re-Evaluate Plan Now</button>
      </div>
      <p class="muted" style="font-size:13px;margin:0;">
        StrideForge continuously compares completed runs against prescribed splits/HR targets and blends Apple Health HRV, Resting HR, Sleep, and cross-sport load (Padel/Gym/Cycling) to propose 1-tap pace upgrades or fatigue guardrails.
      </p>
    </div>

    <div class="glass-card">
      <div class="card-head">
        <div>
          <div class="card-title">Conversational Coach ${aiEnabled ? `<span class="badge badge-emerald">AI Active</span>` : `<span class="badge badge-muted">Optional AI</span>`}</div>
          <div class="card-sub">${aiEnabled ? "Ask for schedule tweaks, recovery advice, or explain how your legs feel." : "Set GEMINI_API_KEY or OPENAI_API_KEY in .env to enable LLM debriefs & chat."}</div>
        </div>
      </div>
      ${chatRows ? `<div class="list-stack" style="margin-bottom:12px;">${chatRows}</div>` : ""}
      <form id="coach-chat-form" style="display:flex;gap:8px;flex-wrap:wrap;">
        <input type="text" name="message" style="flex:1;min-width:220px;background:rgba(255,255,255,0.05);border:1px solid var(--border-strong);border-radius:10px;color:var(--text);padding:10px 12px;font-size:14px;" placeholder='e.g. "My calves are tight from padel, ease off this week"' required />
        <button type="submit" class="btn btn-indigo">Ask Coach</button>
      </form>
    </div>

    <div class="glass-card">
      <div class="card-head"><div class="card-title">Adaptation Proposals &amp; Audit Timeline</div></div>
      <div class="list-stack">${historyHtml}</div>
    </div>
  `;

  root.querySelector("#btn-run-eval").addEventListener("click", async () => {
    try {
      const res = await api.evaluateAdaptations();
      ctx.showToast(res.created ? `Created ${res.created} new Coach Insight!` : "No new adjustments needed right now");
      await ctx.refreshDashboard();
    } catch (err) {
      ctx.showToast(err.message);
    }
  });

  root.querySelectorAll(".btn-c-accept").forEach((b) => {
    b.addEventListener("click", async () => {
      await api.acceptAdaptation(b.dataset.id);
      ctx.showToast("Adaptation accepted & applied");
      await ctx.refreshDashboard();
    });
  });

  root.querySelectorAll(".btn-c-dismiss").forEach((b) => {
    b.addEventListener("click", async () => {
      await api.dismissAdaptation(b.dataset.id);
      ctx.showToast("Proposal dismissed");
      await ctx.refreshDashboard();
    });
  });

  root.querySelector("#coach-chat-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const msg = String(fd.get("message") || "").trim();
    if (!msg) return;
    chatLog.push({ role: "user", text: msg });
    try {
      const res = await api.coachChat(msg);
      chatLog.push({ role: "coach", text: res.reply });
      if (res.proposal) {
        ctx.showToast(`Coach proposed: ${res.proposal.title}`);
      }
      await ctx.refreshDashboard();
    } catch (err) {
      ctx.showToast(err.message);
    }
  });
}
