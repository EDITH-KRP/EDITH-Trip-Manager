const API = (window.EDITH_API_BASE || (window.location.port === "5500" ? "http://127.0.0.1:8000/api/v1" : "/api/v1")).replace(/\/$/, "");

const state = {
  isDemo: false,
  token: null,
  user: null,
  groupCode: "EDITH-TRIP-01",
  group: null,
  members: [],
  expenses: [],
  balances: null,
  settlements: [],
  fundSummary: null,
  myContributions: [],
  allContributions: [],
  fundTransactions: [],
  showAllMembersSchedule: false,
  receiptImage: null,
  lastAiPlan: null,
};

const $ = (id) => document.getElementById(id);
const money = (n) => new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 }).format(Number(n || 0));
const dateToday = () => new Date().toISOString().slice(0, 10);

function headers() {
  return {
    "Content-Type": "application/json",
    "Cache-Control": "no-cache",
    ...(state.token ? { Authorization: `Bearer ${state.token}` } : {}),
  };
}

async function api(path, options = {}) {
  if (state.isDemo && window.EDITH_DEMO?.isActive && !path.startsWith("/auth/login")) {
    return await window.EDITH_DEMO.request(path, options, API);
  }
  const res = await fetch(`${API}${path}`, {
    cache: "no-store",
    ...options,
    headers: { ...headers(), ...(options.headers || {}) },
  });
  const data = await res.json().catch(() => ({ detail: "Unexpected server response" }));
  if (res.status === 401 && !path.startsWith("/auth/login")) {
    logout();
    throw new Error(data.detail || "Session expired. Please sign in again.");
  }
  if (!res.ok) throw new Error(data.detail || `Request failed (${res.status})`);
  return data;
}

function toast(message) {
  const el = $("toast");
  el.textContent = message;
  el.classList.add("show");
  setTimeout(() => el.classList.remove("show"), 2800);
}

function initials(name) {
  return (name || "E").trim().split(/\s+/).map(x => x[0]).join("").slice(0, 2).toUpperCase();
}

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function safeImageUrl(url) {
  const s = String(url ?? "").trim();
  if (/^data:image\/(?:jpeg|jpg|png|webp|gif);base64,[A-Za-z0-9+/=]+$/i.test(s)) return s;
  if (/^\/img\/[A-Za-z0-9._-]+\.(?:jpg|jpeg|png|webp|gif)$/i.test(s)) return s;
  return "";
}

function isJwtExpired(token) {
  try {
    const parts = String(token || "").split(".");
    if (parts.length !== 3) return true;
    let b64 = parts[1].replace(/-/g, "+").replace(/_/g, "/");
    while (b64.length % 4) b64 += "=";
    const payload = JSON.parse(atob(b64));
    if (!payload || !payload.sub) return true;
    if (payload.exp && payload.exp * 1000 <= Date.now()) return true;
    return false;
  } catch {
    return true;
  }
}

function clearBootAttrs() {
  document.documentElement.removeAttribute("data-boot-route");
  document.documentElement.removeAttribute("data-boot-has-session");
}

function showView(name) {
  document.querySelectorAll(".view").forEach(x => x.classList.remove("active-view"));
  $(`view-${name}`).classList.add("active-view");
  document.querySelectorAll(".nav-link").forEach(x => x.classList.toggle("active", x.dataset.view === name));
  
  const titles = {
    overview: ["DASHBOARD", "Overview"],
    fund: ["SAVINGS LEDGER", "Trip Fund"],
    expenses: ["EXPENSE SPLITTER", "Split Expenses"],
    trip: ["TRAVEL PLAN", "Trip Itinerary"],
  };
  
  $("page-kicker").textContent = titles[name][0];
  $("page-title").textContent = titles[name][1];
  
  if (name === "fund") renderFund();
  if (name === "expenses") renderExpenses();
  if (name === "trip") renderTrip();
}

function applyRoleUiControls() {
  $("user-name").textContent = state.user.name;
  $("user-role").textContent = state.isDemo
    ? (state.user.role === "admin" ? "Demo Admin" : "Demo Member")
    : (state.user.role === "admin" ? "Administrator" : "Crew Member");
  $("user-avatar").textContent = initials(state.user.name);

  const isAdmin = state.user.role === "admin";
  $("admin-collect-btn")?.classList.toggle("hidden", !isAdmin);
  $("open-disbursement-modal")?.classList.toggle("hidden", !isAdmin);
  $("toggle-all-contributions-btn")?.classList.toggle("hidden", !isAdmin);
  $("send-sms-reminders-btn")?.classList.toggle("hidden", !isAdmin);
  $("manage-phones-btn")?.classList.toggle("hidden", !isAdmin);
  $("audit-btn")?.classList.toggle("hidden", !isAdmin);
  $("edit-trip-btn")?.classList.toggle("hidden", !isAdmin);
  $("demo-mode-banner")?.classList.toggle("hidden", !state.isDemo);
  $("demo-visual-gallery")?.classList.toggle("hidden", !state.isDemo);
  if (state.isDemo && $("demo-role-label")) {
    $("demo-role-label").textContent = `Viewing as ${state.user.name} (${state.user.role === "admin" ? "Demo Admin" : "Demo Member"}) · Edits stay in browser memory & never affect live data.`;
  }
}

function logout() {
  clearBootAttrs();
  if (state.isDemo) {
    exitDemoSession("/");
    return;
  }
  try {
    sessionStorage.clear();
    localStorage.removeItem("edith_token");
    localStorage.removeItem("edith_user");
  } catch {}
  state.token = null;
  state.user = null;
  $("guest-screen")?.classList.add("hidden");
  $("app-shell").classList.add("hidden");
  $("login-screen").classList.remove("hidden");
  if (window.location.pathname !== "/") {
    window.history.replaceState({}, "", "/");
  }
}

function loginSuccess(data) {
  clearBootAttrs();
  state.isDemo = false;
  if (window.EDITH_DEMO) window.EDITH_DEMO.isActive = false;
  state.token = data.access_token;
  state.user = data.user;
  try {
    localStorage.removeItem("edith_token");
    localStorage.removeItem("edith_user");
    sessionStorage.setItem("edith_token", state.token);
    sessionStorage.setItem("edith_user", JSON.stringify(state.user));
  } catch {}

  $("guest-screen")?.classList.add("hidden");
  $("login-screen").classList.add("hidden");
  $("app-shell").classList.remove("hidden");
  applyRoleUiControls();
  loadApp();
}

function showGuestPage(pushHistory = true) {
  clearBootAttrs();
  state.isDemo = false;
  if (window.EDITH_DEMO) window.EDITH_DEMO.isActive = false;
  $("login-screen")?.classList.add("hidden");
  $("app-shell")?.classList.add("hidden");
  $("guest-screen")?.classList.remove("hidden");
  if (pushHistory && window.location.pathname !== "/guest") {
    window.history.pushState({}, "", "/guest");
  }
  loadGuestShowcase();
  initAppleAnimations();
}

function showLoginScreen(pushHistory = true) {
  clearBootAttrs();
  state.isDemo = false;
  if (window.EDITH_DEMO) window.EDITH_DEMO.isActive = false;
  $("guest-screen")?.classList.add("hidden");
  $("app-shell")?.classList.add("hidden");
  $("login-screen")?.classList.remove("hidden");
  if (pushHistory && window.location.pathname !== "/") {
    window.history.pushState({}, "", "/");
  }
}

async function loadGuestShowcase() {
  const badge = $("guest-runtime-badge");
  try {
    const info = await fetch(`${API}/demo/showcase`, { cache: "no-store" }).then((r) => r.json());
    if (badge && info.storage_engine) {
      badge.textContent = `${info.storage_engine} · Isolated Demo`;
    }
  } catch {
    if (badge) badge.textContent = "Portfolio Sandbox Ready";
  }
  const out = $("guest-ai-output");
  if (out && out.classList.contains("hidden")) {
    await runGuestCalculator();
  }
}

async function runGuestCalculator(ev) {
  if (ev) ev.preventDefault();
  const out = $("guest-ai-output");
  const btn = $("guest-ai-submit-btn");
  if (!out) return;
  if (btn) {
    btn.disabled = true;
    btn.textContent = "Calculating Safar Route...";
  }
  try {
    const res = await fetch(`${API}/demo/plan-trip`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        origin_city: $("guest-ai-origin")?.value.trim() || "Bengaluru",
        destination: $("guest-ai-destination")?.value.trim() || "",
        days: Number($("guest-ai-days")?.value || 5),
        travelers: 4,
        total_budget: Number($("guest-ai-budget")?.value || 60000),
        style: $("guest-ai-style")?.value || "balanced",
        season: "regular",
        preferences: "portfolio showcase",
      }),
    });
    const plan = await res.json();
    if (!res.ok) throw new Error(plan.detail || "Could not estimate plan");
    const bd = plan.breakdown || {};
    out.classList.remove("hidden");
    out.innerHTML = `
      <div class="ai-verdict-card">
        <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;">
          <div>
            <span class="eyebrow-accent">${escapeHtml(plan.destination)} · ${escapeHtml(plan.recommended_mode)}</span>
            <h3 style="font-size:16px;margin-top:2px;">${escapeHtml(plan.trip_title)}</h3>
            <p class="muted" style="margin-top:4px;">${escapeHtml(plan.verdict)}</p>
          </div>
          <div style="text-align:right;white-space:nowrap;">
            <small class="muted">EST. TOTAL (4 CREW)</small>
            <strong style="display:block;font-size:18px;">${money(plan.estimated_total)}</strong>
            <small class="muted">${money(plan.per_person_cost)} / person</small>
          </div>
        </div>
      </div>
      <div class="ai-breakdown-grid">
        <div class="ai-breakdown-cell"><small>Return Travel</small><strong>${money(bd.return_travel)}</strong></div>
        <div class="ai-breakdown-cell"><small>Local Transit</small><strong>${money(bd.local_transit)}</strong></div>
        <div class="ai-breakdown-cell"><small>Stays</small><strong>${money(bd.accommodation)}</strong></div>
        <div class="ai-breakdown-cell"><small>Food</small><strong>${money(bd.food_and_dining)}</strong></div>
        <div class="ai-breakdown-cell"><small>Permits &amp; Entry</small><strong>${money(bd.activities_and_permits)}</strong></div>
        <div class="ai-breakdown-cell"><small>Buffer (8%)</small><strong>${money(bd.emergency_buffer)}</strong></div>
      </div>
      <div class="disbursement-list">
        ${(plan.stops || []).map((s, idx) => `
          <div class="disb-card">
            <div>
              <b>Stop ${idx + 1}: ${escapeHtml(s.destination)}</b>
              <small>${escapeHtml(s.transport || "")} · ${escapeHtml(s.accommodation || "")} · ${escapeHtml(s.notes || "")}</small>
            </div>
          </div>
        `).join("")}
      </div>
    `;
  } catch (e) {
    out.classList.remove("hidden");
    out.innerHTML = `<p class="error-text">${escapeHtml(e.message)}</p>`;
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = "✦ Estimate Trip Cost & Route";
    }
  }
}

async function startDemoSession(pushHistory = true) {
  clearBootAttrs();
  if (!window.EDITH_DEMO) {
    toast("Demo sandbox unavailable.");
    return;
  }
  window.EDITH_DEMO.isActive = true;
  state.isDemo = true;
  state.token = null;
  state.user = window.EDITH_DEMO.getUser();
  state.groupCode = window.EDITH_DEMO.getGroupCode();
  state.showAllMembersSchedule = false;

  $("guest-screen")?.classList.add("hidden");
  $("login-screen")?.classList.add("hidden");
  $("app-shell")?.classList.remove("hidden");
  if (pushHistory && window.location.pathname !== "/demo") {
    window.history.pushState({}, "", "/demo");
  }
  applyRoleUiControls();
  showView("overview");
  await loadApp();
  toast("Interactive Portfolio Demo active (changes stay in memory).");
}

function exitDemoSession(targetPath = "/") {
  clearBootAttrs();
  state.isDemo = false;
  if (window.EDITH_DEMO) window.EDITH_DEMO.isActive = false;
  state.user = null;
  if (targetPath === "/guest") {
    showGuestPage(true);
    return;
  }
  try {
    localStorage.removeItem("edith_token");
    localStorage.removeItem("edith_user");
  } catch {}
  const token = sessionStorage.getItem("edith_token");
  const user = sessionStorage.getItem("edith_user");
  if (token && user && !isJwtExpired(token) && targetPath === "/") {
    window.history.pushState({}, "", "/");
    try {
      loginSuccess({ access_token: token, user: JSON.parse(user) });
      return;
    } catch {
      // fall through to login screen
    }
  }
  showLoginScreen(true);
}

function applyBootstrapPayload(data) {
  state.group = data.group;
  state.groupCode = data.group.group_code;
  state.members = data.members || [];
  state.fundSummary = data.fund_summary;
  state.myContributions = data.my_contributions || [];
  state.allContributions = data.all_contributions || [];
  state.fundTransactions = data.transactions || [];
  state.expenses = data.expenses || [];
  state.balances = data.balances?.balances || {};
  state._lastBalancesData = data.balances || {};
  state.settlements = data.settlements || [];

  $("group-code-label").textContent = state.groupCode;
  if ($("mobile-group-code")) $("mobile-group-code").textContent = state.groupCode;

  const serverInfo = data.server_info;
  const banner = $("db-mode-banner");
  const isLocalHost = ["127.0.0.1", "localhost", ""].includes(window.location.hostname);
  if (banner && serverInfo && !serverInfo.is_supabase && !isLocalHost) {
    const errSuffix = serverInfo.database_error ? ` Reason: ${serverInfo.database_error}` : "";
    $("db-mode-text").textContent =
      `⚠ Running on temporary container storage (Supabase DB is disconnected). Recorded data resets when Render restarts — configure a valid IPv4 Session Pooler SUPABASE_DB_URL in Render Environment.${errSuffix}`;
    banner.classList.remove("hidden");
  } else if (banner) {
    banner.classList.add("hidden");
  }

  populateDropdowns();
  renderOverview();
  renderFund();
  renderExpenses(state._lastBalancesData);
  renderTrip();
}

async function syncDashboard() {
  try {
    const data = await api(`/groups/${encodeURIComponent(state.groupCode)}/bootstrap`);
    applyBootstrapPayload(data);
    return true;
  } catch (e) {
    if (e.message && e.message.includes("not found")) {
      return false;
    }
    throw e;
  }
}

async function loadApp() {
  try {
    const ok = await syncDashboard();
    if (!ok) {
      const groups = await api("/groups/mine");
      const group = groups.groups[0];
      if (!group) {
        toast("You are not assigned to a trip group yet.");
        return;
      }
      state.groupCode = group.group_code;
      await syncDashboard();
    }
  } catch (e) {
    toast(e.message || "Failed to refresh dashboard data.");
  }
}

function populateDropdowns() {
  // Populate collect-user-id dropdown for Admin
  const adminSelect = $("collect-user-id");
  if (adminSelect) {
    adminSelect.innerHTML = '<option value="">Choose member...</option>' + 
      state.members.map(m => `<option value="${m.id}">${escapeHtml(m.name)}</option>`).join("");
  }

  // Populate expense payer & participant chips
  const opts = state.members.map(m => `<option value="${m.id}">${escapeHtml(m.name)}</option>`).join("");
  $("expense-payer").innerHTML = opts;
  $("expense-participants").innerHTML = opts;
  [...$("expense-participants").options].forEach(o => o.selected = true);
  renderParticipantChips();
}

/* ==================== OVERVIEW MODULE ==================== */

function renderOverview() {
  const g = state.group || {};
  const titleTxt = g.trip_title || g.name || "EDITH Annual Trip";
  const stopNames = (g.trip_stops || []).map(s => s.destination_name || s.destination).filter(Boolean);
  const stopSummary = stopNames.slice(0, 2).join(", ");
  let destTxt = g.trip_destination || stopSummary || "Manali & Spiti Valley";
  if (
    destTxt === "Manali & Spiti Valley"
    && !/manali|spiti/i.test(`${titleTxt} ${stopNames.join(" ")}`)
    && (stopSummary || g.trip_title)
  ) {
    destTxt = stopSummary || g.trip_title;
  }
  $("overview-trip-title").textContent = titleTxt;
  $("overview-destination").textContent = destTxt;
  
  if (g.trip_start_date && g.trip_end_date) {
    $("overview-dates").textContent = `${g.trip_start_date} to ${g.trip_end_date}`;
  } else {
    $("overview-dates").textContent = "Travel dates not finalized";
  }

  const target = state.fundSummary?.fund_target || 96000;
  const collected = state.fundSummary?.fund_collected || 0;
  const balance = state.fundSummary?.kitty_balance ?? (collected - (state.fundSummary?.fund_disbursed || 0));

  $("stat-collected").textContent = money(collected);
  $("stat-balance").textContent = money(balance);
  $("stat-target-meta").textContent = `Target: ${money(target)} (₹2,000/mo × 4 members)`;
  $("stat-members").textContent = `${state.members.length} / 4`;
  if ($("stat-members-names")) {
    $("stat-members-names").textContent = state.members.map(m => m.name).join(", ") || "No crew members";
  }

  const pct = target > 0 ? Math.min(100, Math.max(0, (collected / target) * 100)) : 0;
  const remaining = Math.max(0, target - collected);

  $("fund-progress").style.width = `${pct}%`;
  $("fund-progress-label").textContent = `${pct.toFixed(1)}% Collected`;
  $("fund-remaining").textContent = `${money(remaining)} Remaining`;

  renderOverviewBalances();
}

function renderOverviewBalances() {
  const box = $("overview-balances");
  if (!state.balances || !Object.keys(state.balances).length) {
    box.innerHTML = '<p class="muted">No shared expenses logged yet.</p>';
    return;
  }
  box.innerHTML = Object.entries(state.balances).map(([userId, bal]) => {
    const mem = state.members.find(m => m.id === userId);
    const name = mem ? mem.name : "Member";
    const isPos = bal > 0;
    const isZero = bal === 0;
    const colorClass = isZero ? "muted" : (isPos ? "positive-text" : "negative-text");
    const sign = isPos ? "+" : "";
    return `
      <div class="balance-mini-card">
        <b>${escapeHtml(name)}</b>
        <strong class="${colorClass}">${sign}${money(bal)}</strong>
      </div>
    `;
  }).join("");
}

/* ==================== TRIP FUND MODULE ==================== */

async function refreshFund() {
  await syncDashboard();
}

function renderFund() {
  const fs = state.fundSummary || {};
  const collected = fs.fund_collected || 0;
  const disbursed = fs.fund_disbursed || 0;
  const balance = fs.kitty_balance ?? (collected - disbursed);

  $("fund-balance-large").textContent = money(balance);
  $("fund-total-large").textContent = money(collected);
  $("fund-disbursed-large").textContent = money(disbursed);

  // Badge count for verified payments
  const myVerifiedCount = state.myContributions.filter(c => c.status === "verified").length;
  $("my-verified-badge").textContent = `${myVerifiedCount} / 12 Paid`;

  // Render Member Contributions
  const isAdmin = state.user?.role === "admin";
  const recordsToRender = (isAdmin && state.showAllMembersSchedule) ? state.allContributions : state.myContributions;

  $("schedule-section-title").textContent = (isAdmin && state.showAllMembersSchedule)
    ? "All 4 Members' Savings Schedule"
    : "My Monthly Contributions";

  if (!recordsToRender.length) {
    $("my-contributions-list").innerHTML = '<p class="muted">No savings schedule generated yet.</p>';
  } else {
    $("my-contributions-list").innerHTML = recordsToRender.map(c => {
      const isPaid = c.status === "verified";
      const isSubmitted = c.status === "submitted";
      const isRejected = c.status === "rejected";
      const badgeHtml = isPaid
        ? '<span class="badge-paid">✓ Paid</span>'
        : isSubmitted
          ? '<span class="badge-pending">Submitted (Review)</span>'
          : isRejected
            ? '<span class="badge-pending">Rejected</span>'
            : '<span class="badge-pending">Pending</span>';

      // Admin fast 1-click verify/revert/WhatsApp or member submit action (delegated data-action, no inline JS)
      let actionBtn = "";
      const isOwner = !c.user_id || c.user_id === state.user?.id;
      const displayName = c.member_name || c.user_name || "Member";
      if (isAdmin && !isPaid) {
        actionBtn = `
          <div style="display:flex;gap:4px;">
            <button type="button" class="secondary-btn btn-sm" data-action="wa-fund" data-uid="${escapeHtml(c.user_id || '')}" data-name="${escapeHtml(displayName)}" data-month="${Number(c.month_index || 1)}" data-amount="${Number(c.amount_due || 2000)}" title="Free WhatsApp Reminder">WA</button>
            <button type="button" class="secondary-btn btn-sm" data-action="verify-contrib" data-id="${escapeHtml(c.id)}">✓ Mark Paid</button>
          </div>
        `;
      } else if (isAdmin && isPaid) {
        actionBtn = `<button type="button" class="secondary-btn btn-sm" data-action="revert-contrib" data-id="${escapeHtml(c.id)}" title="Undo mistakenly recorded payment">↺ Revert</button>`;
      } else if (!isPaid && !isSubmitted && isOwner) {
        const label = isRejected ? "Resubmit UTR" : "Submit UTR";
        actionBtn = `<button type="button" class="secondary-btn btn-sm" data-action="open-submit" data-id="${escapeHtml(c.id)}" data-month="${Number(c.month_index || 1)}" data-amount="${Number(c.amount_due || 2000)}">${label}</button>`;
      }

      const memberName = (state.showAllMembersSchedule && c.member_name)
        ? `<span class="contrib-member-name">${escapeHtml(c.member_name)}</span>`
        : (state.showAllMembersSchedule && c.user_name ? `<span class="contrib-member-name">${escapeHtml(c.user_name)}</span>` : "");

      const footerNote = isRejected && c.rejection_reason
        ? `Rejected: ${escapeHtml(c.rejection_reason)}`
        : (c.utr_reference ? `Ref: ${escapeHtml(c.utr_reference)}` : (c.notes && c.notes.startsWith("Reverted:") ? escapeHtml(c.notes) : 'Due: 10th of month'));

      return `
        <div class="contrib-card">
          <div class="contrib-card-head">
            <span class="contrib-month">Month ${c.month_index} (${c.cycle_month || '2026'})</span>
            ${badgeHtml}
          </div>
          <div class="contrib-amount-row">
            <span class="contrib-amount">${money(c.amount_due || c.amount || 2000)}</span>
            ${memberName}
          </div>
          <div class="contrib-card-footer">
            <small class="muted">${footerNote}</small>
            ${actionBtn}
          </div>
        </div>
      `;
    }).join("");
  }

  // Render Fund Ledger (Inflows, Spending & Reversals)
  if (!state.fundTransactions.length) {
    $("fund-transactions-list").innerHTML = '<p class="muted">No fund activity recorded yet.</p>';
  } else {
    $("fund-transactions-list").innerHTML = state.fundTransactions.map(tx => {
      const txType = tx.transaction_type || tx.type || "";
      const isReversed = tx.status === "reversed" || txType === "contribution_reversal";
      const isInflow = txType === "contribution_inflow" || txType === "contribution_credit" || (txType === "adjustment" && tx.adjustment_type === "credit");
      const sign = isInflow ? "+" : "-";
      const cls = isInflow ? "positive-text" : "disb-amount-negative";
      const canRevertDisb = isAdmin && txType === "disbursement" && tx.status !== "reversed";
      const kindLabel = txType === "contribution_reversal"
        ? "Reverted"
        : isInflow
          ? (isReversed ? "Inflow · Reversed" : "Contribution Inflow")
          : (isReversed ? "Spending · Reversed" : "Fund Spending");
      return `
        <div class="disb-card" style="${isReversed ? 'opacity:0.55;' : ''}">
          <div>
            <b style="${isReversed ? 'text-decoration:line-through;' : ''}">${escapeHtml(tx.description || tx.recipient_name || 'Fund Transaction')}</b>
            <small>${tx.created_at ? tx.created_at.slice(0, 10) : ''} · ${kindLabel}</small>
          </div>
          <div style="display:flex;align-items:center;gap:8px;">
            <span class="${cls}" style="${isReversed ? 'text-decoration:line-through;' : ''}">${sign}${money(tx.amount)}</span>
            ${canRevertDisb ? `<button type="button" class="secondary-btn btn-sm" data-action="revert-disb" data-id="${escapeHtml(tx.id)}">↺ Revert</button>` : ''}
          </div>
        </div>
      `;
    }).join("");
  }
}

window.directVerifyContribution = async function(contribId) {
  try {
    await api(`/groups/${encodeURIComponent(state.groupCode)}/kitty/contributions/${contribId}/verify`, {
      method: "PUT",
    });
    toast("Payment marked as verified and added to fund!");
    await syncDashboard();
  } catch (e) {
    toast(e.message);
  }
};

window.revertContribution = async function(contribId) {
  const reason = window.prompt("Reason for reverting this verified payment (leave default or edit):", "Recorded in error");
  if (reason === null) return;
  try {
    const res = await api(`/groups/${encodeURIComponent(state.groupCode)}/kitty/contributions/${contribId}/revert`, {
      method: "POST",
      body: JSON.stringify({ reason: reason.trim() || "Recorded in error" }),
    });
    toast(res.message || "Payment reverted and fund balance updated.");
    await syncDashboard();
  } catch (e) {
    toast(e.message);
  }
};

window.revertDisbursement = async function(txId) {
  const reason = window.prompt("Reason for reverting this fund spending:", "Recorded in error");
  if (reason === null) return;
  try {
    const res = await api(`/groups/${encodeURIComponent(state.groupCode)}/kitty/disbursements/${txId}/revert`, {
      method: "POST",
      body: JSON.stringify({ reason: reason.trim() || "Recorded in error" }),
    });
    toast(res.message || "Fund spending reverted.");
    await syncDashboard();
  } catch (e) {
    toast(e.message);
  }
};

// Admin Direct Collection Modal
function openAdminCollectModal() {
  $("admin-collect-error").textContent = "";
  $("admin-collect-dialog").showModal();
}

async function submitAdminCollection(ev) {
  ev.preventDefault();
  const error = $("admin-collect-error");
  error.textContent = "";

  const userId = $("collect-user-id").value;
  if (!userId) {
    error.textContent = "Please select a member.";
    return;
  }

  const submitBtn = ev.target.querySelector('button[type="submit"]');
  if (submitBtn) submitBtn.disabled = true;

  try {
    const payload = {
      user_id: userId,
      month_index: Number($("collect-month-index").value),
      amount: Number($("collect-amount").value),
      payment_mode: $("collect-mode").value,
      notes: $("collect-notes").value.trim() || "Collected directly by Admin",
    };

    const res = await api(`/groups/${encodeURIComponent(state.groupCode)}/kitty/contributions/admin-collect`, {
      method: "POST",
      body: JSON.stringify(payload),
    });

    $("admin-collect-dialog").close();
    $("collect-notes").value = "";
    toast(res.message || "Payment recorded successfully!");
    await syncDashboard();
  } catch (e) {
    error.textContent = e.message;
  } finally {
    if (submitBtn) submitBtn.disabled = false;
  }
}

// Member UTR Reference Submission
window.openFundSubmitModal = function(contribId, monthIndex, amount) {
  $("submit-contrib-id").value = contribId;
  $("submit-contrib-desc").textContent = `Month ${monthIndex} payment of ${money(amount)}. Enter transaction reference.`;
  $("submit-date").value = dateToday();
  $("submit-utr").value = "";
  $("submit-notes").value = "";
  $("fund-submit-error").textContent = "";
  $("fund-submit-dialog").showModal();
};

async function submitFundReference(ev) {
  ev.preventDefault();
  const id = $("submit-contrib-id").value;
  const error = $("fund-submit-error");
  error.textContent = "";

  try {
    await api(`/groups/${encodeURIComponent(state.groupCode)}/kitty/contributions/${id}/submit`, {
      method: "POST",
      body: JSON.stringify({
        utr_reference: $("submit-utr").value.trim(),
        payment_date: $("submit-date").value,
        notes: $("submit-notes").value.trim(),
      }),
    });
    $("fund-submit-dialog").close();
    toast("Reference submitted! Admin will confirm.");
    await syncDashboard();
  } catch (e) {
    error.textContent = e.message;
  }
}

// Fund Spending Disbursement Form
function openDisbursementModal() {
  $("disb-date").value = dateToday();
  $("fund-disb-error").textContent = "";
  $("fund-disbursement-dialog").showModal();
}

async function submitDisbursement(ev) {
  ev.preventDefault();
  const error = $("fund-disb-error");
  error.textContent = "";

  try {
    await api(`/groups/${encodeURIComponent(state.groupCode)}/kitty/disbursements`, {
      method: "POST",
      body: JSON.stringify({
        amount: Number($("disb-amount").value),
        category: $("disb-category").value,
        recipient: $("disb-recipient").value.trim(),
        description: $("disb-desc").value.trim(),
        disbursement_date: $("disb-date").value,
      }),
    });
    $("fund-disbursement-dialog").close();
    toast("Payment recorded and deducted from fund balance.");
    await syncDashboard();
  } catch (e) {
    error.textContent = e.message;
  }
}

/* ==================== EXPENSE SPLITTER MODULE ==================== */

async function refreshExpenses() {
  await syncDashboard();
}

function renderExpenses(balData = state._lastBalancesData || {}) {
  const activeExpenses = state.expenses.filter(x => x.status !== "reversed");
  const total = activeExpenses.reduce((s, x) => s + Number(x.amount || 0), 0);
  $("stat-expenses").textContent = money(total);
  $("expense-total").textContent = money(total);

  const myId = state.user?.id;
  const isAdmin = state.user?.role === "admin";
  const myBal = Number((state.balances || {})[myId] || 0);
  $("you-are-owed").textContent = myBal > 0 ? money(myBal) : "₹0";
  $("you-owe").textContent = myBal < 0 ? money(Math.abs(myBal)) : "₹0";

  // Render Expense List
  const listEl = $("expense-list");
  if (!state.expenses.length) {
    listEl.innerHTML = '<p class="muted">No shared expenses logged yet. Tap "+ Add Expense" to get started.</p>';
  } else {
    listEl.innerHTML = state.expenses.map(e => {
      const payer = state.members.find(m => m.id === e.paid_by_user_id);
      const payerName = payer ? payer.name : "Member";
      const isReversed = e.status === "reversed";
      const categoryIcons = {
        "Food & Dining": "◈",
        "Accommodation": "⌂",
        "Fuel": "▲",
        "Transport / Cab": "◬",
        "Activities": "◎",
        "Shopping": "◇",
        "Other": "○"
      };
      const icon = categoryIcons[e.category] || "○";
      const canReverse = !isReversed && (e.created_by === myId || isAdmin);
      const safeImg = safeImageUrl(e.receipt_image);
      const hasReceiptOrItems = Boolean(safeImg || (e.receipt_items && e.receipt_items.length));
      return `
        <div class="expense-row-item" style="${isReversed ? 'opacity:0.55;' : ''}">
          <div class="expense-icon-badge">${icon}</div>
          <div class="expense-main-info">
            <b style="${isReversed ? 'text-decoration:line-through;' : ''}">${escapeHtml(e.title)}</b>
            <small>Paid by ${escapeHtml(payerName)} · ${e.expense_date ? escapeHtml(String(e.expense_date).slice(0, 10)) : ''} · ${escapeHtml(e.category || 'Expense')}${e.split_type === 'itemized' ? ' · Itemized' : ''}${isReversed ? ' · Reversed' : ''}</small>
          </div>
          ${safeImg ? `<button type="button" class="expense-receipt-thumb-btn" data-action="view-receipt" data-id="${escapeHtml(e.id)}" title="View bill photo"><img src="${escapeHtml(safeImg)}" alt="Receipt" class="expense-receipt-thumb"></button>` : ''}
          <div class="expense-amount-side">
            <strong>${money(e.amount)}</strong>
            <div style="display:flex;gap:4px;justify-content:flex-end;margin-top:4px;">
              ${hasReceiptOrItems ? `<button type="button" class="secondary-btn btn-sm" style="padding:2px 7px;min-height:22px;font-size:10px;" data-action="view-receipt" data-id="${escapeHtml(e.id)}">Bill</button>` : ''}
              ${canReverse ? `<button type="button" class="secondary-btn btn-sm" style="padding:2px 7px;min-height:22px;font-size:10px;" data-action="reverse-exp" data-id="${escapeHtml(e.id)}">Reverse</button>` : ''}
            </div>
          </div>
        </div>
      `;
    }).join("");
  }

  // Render Balances List
  const balBox = $("balance-list");
  const entries = Object.entries(state.balances || {});
  if (!entries.length) {
    balBox.innerHTML = '<p class="muted">Balances will calculate once expenses are added.</p>';
  } else {
    balBox.innerHTML = entries.map(([uid, bal]) => {
      const mem = state.members.find(m => m.id === uid);
      const name = mem ? mem.name : "Member";
      const isPos = bal > 0;
      const isZero = bal === 0;
      const colorClass = isZero ? "muted" : (isPos ? "positive-text" : "negative-text");
      const sign = isPos ? "+" : "";
      return `
        <div class="balance-item-row">
          <span>${escapeHtml(name)}</span>
          <b class="${colorClass}">${sign}${money(bal)}</b>
        </div>
      `;
    }).join("");
  }

  // Render Suggested Settlements
  const settlements = balData?.suggested_settlements || [];
  const setBox = $("settlement-list");
  if (!settlements.length) {
    setBox.innerHTML = '<p class="muted">All balances are settled up.</p>';
  } else {
    setBox.innerHTML = settlements.map(s => {
      const fromMem = state.members.find(m => m.id === s.from_user_id);
      const toMem = state.members.find(m => m.id === s.to_user_id);
      const fromName = fromMem ? fromMem.name : "Member";
      const toName = toMem ? toMem.name : "Member";
      return `
        <div class="settle-item">
          <span><b>${escapeHtml(fromName)}</b> pays <b>${escapeHtml(toName)}</b></span>
          <div style="display:flex;align-items:center;gap:6px;">
            <strong class="negative-text">${money(s.amount)}</strong>
            <button type="button" class="secondary-btn btn-sm" data-action="wa-debt" data-from-id="${escapeHtml(s.from_user_id)}" data-from-name="${escapeHtml(fromName)}" data-to-name="${escapeHtml(toName)}" data-amount="${Number(s.amount || 0)}" title="Free WhatsApp Reminder">WA</button>
            <button type="button" class="settle-btn" data-action="open-settle" data-from-id="${escapeHtml(s.from_user_id)}" data-to-id="${escapeHtml(s.to_user_id)}" data-amount="${Number(s.amount || 0)}" data-from-name="${escapeHtml(fromName)}" data-to-name="${escapeHtml(toName)}">Settle</button>
          </div>
        </div>
      `;
    }).join("");
  }

  // Render Recorded Settlements & Confirmations / Reversals
  const recBox = $("recorded-settlements-list");
  if (recBox) {
    if (!state.settlements.length) {
      recBox.innerHTML = '<p class="muted">No settlement records yet.</p>';
    } else {
      recBox.innerHTML = state.settlements.map(s => {
        const isConfirmed = s.status === "confirmed";
        const isReversed = s.status === "reversed";
        const canConfirm = !isConfirmed && !isReversed && (s.to_user_id === myId || isAdmin);
        const canRevert = !isReversed && isAdmin;
        const statusTxt = isReversed ? "Reversed" : (isConfirmed ? "Confirmed" : "Pending");
        return `
          <div class="settle-item" style="${isReversed ? 'opacity:0.55;' : ''}">
            <span><b>${escapeHtml(s.from_name)}</b> → <b>${escapeHtml(s.to_name)}</b> <small class="muted">(${statusTxt})</small></span>
            <div style="display:flex;align-items:center;gap:6px;">
              <strong style="${isReversed ? 'text-decoration:line-through;' : ''}">${money(s.amount)}</strong>
              ${canConfirm ? `<button type="button" class="settle-btn" data-action="confirm-settle" data-id="${escapeHtml(s.id)}">Confirm</button>` : ''}
              ${canRevert ? `<button type="button" class="secondary-btn btn-sm" style="padding:2px 7px;min-height:22px;font-size:10px;" data-action="revert-settle" data-id="${escapeHtml(s.id)}">↺ Revert</button>` : ''}
            </div>
          </div>
        `;
      }).join("");
    }
  }
}

window.reverseExpense = async function(expenseId) {
  try {
    await api(`/groups/${encodeURIComponent(state.groupCode)}/expenses/${expenseId}/reverse`, {
      method: "POST",
    });
    toast("Expense reversed and balances recalculated.");
    await syncDashboard();
  } catch (e) {
    toast(e.message);
  }
};

window.confirmSettlement = async function(settlementId) {
  try {
    await api(`/groups/${encodeURIComponent(state.groupCode)}/settlements/${settlementId}/confirm`, {
      method: "PATCH",
    });
    toast("Settlement confirmed and balances updated!");
    await syncDashboard();
  } catch (e) {
    toast(e.message);
  }
};

window.revertSettlement = async function(settlementId) {
  const reason = window.prompt("Reason for reverting this settlement:", "Recorded in error");
  if (reason === null) return;
  try {
    const res = await api(`/groups/${encodeURIComponent(state.groupCode)}/settlements/${settlementId}/revert`, {
      method: "POST",
      body: JSON.stringify({ reason: reason.trim() || "Recorded in error" }),
    });
    toast(res.message || "Settlement reverted and balances recalculated.");
    await syncDashboard();
  } catch (e) {
    toast(e.message);
  }
};

window.viewExpenseReceipt = function(expenseId) {
  const e = state.expenses.find(x => x.id === expenseId);
  if (!e) return;
  $("receipt-view-title").textContent = `${e.title} (${money(e.amount)})`;
  const parts = [];
  const safeReceipt = safeImageUrl(e.receipt_image);
  if (safeReceipt) {
    parts.push(`<img src="${escapeHtml(safeReceipt)}" alt="Receipt photo" class="bill-thumb" style="max-height:360px;margin-bottom:12px;">`);
  }
  if (e.receipt_items && e.receipt_items.length) {
    parts.push(`<span class="eyebrow-accent">WHO ATE WHAT BREAKDOWN</span>`);
    parts.push(
      e.receipt_items.map(it => {
        const who = (it.shared_by || []).map(uid => state.members.find(m => m.id === uid)?.name || "Member").join(", ");
        return `<div class="disb-card"><div><b>${escapeHtml(it.name)}</b><small>Shared by: ${escapeHtml(who)}</small></div><strong>${money(it.amount)}</strong></div>`;
      }).join("")
    );
  }
  if (e.splits && e.splits.length) {
    parts.push(`<span class="eyebrow-accent" style="margin-top:12px;">FINAL MEMBER SHARES</span>`);
    parts.push(
      e.splits.map(sp => {
        const nm = state.members.find(m => m.id === sp.user_id)?.name || "Member";
        return `<div class="balance-item-row"><span>${escapeHtml(nm)}</span><b>${money(sp.share_amount)}</b></div>`;
      }).join("")
    );
  }
  $("receipt-view-body").innerHTML = parts.join("") || '<p class="muted">No receipt details stored.</p>';
  $("receipt-view-dialog").showModal();
};

// Participant Chips Selection
function renderParticipantChips() {
  const container = $("expense-participants-chips");
  if (!container) return;
  const select = $("expense-participants");
  const selectedValues = new Set([...select.selectedOptions].map(o => o.value));

  container.innerHTML = state.members.map(m => {
    const isSel = selectedValues.has(m.id);
    return `
      <div class="participant-chip ${isSel ? 'selected' : ''}" data-user-id="${m.id}" role="button" tabindex="0">
        <span class="chip-avatar">${initials(m.name)}</span>
        <span class="chip-name">${escapeHtml(m.name)}</span>
        <span class="chip-check">✓</span>
      </div>
    `;
  }).join("");

  container.querySelectorAll(".participant-chip").forEach(chip => {
    chip.addEventListener("click", () => {
      const uid = chip.dataset.userId;
      const opt = [...select.options].find(o => o.value === uid);
      if (opt) {
        opt.selected = !opt.selected;
        chip.classList.toggle("selected", opt.selected);
        renderSplitEditor();
      }
    });
  });
}

function selectAllParticipants(selectState = true) {
  const select = $("expense-participants");
  [...select.options].forEach(o => o.selected = selectState);
  document.querySelectorAll(".participant-chip").forEach(chip => {
    chip.classList.toggle("selected", selectState);
  });
  renderSplitEditor();
}

function renderSplitEditor() {
  const mode = $("split-type").value;
  const selected = [...$("expense-participants").selectedOptions];
  const box = $("custom-splits");
  const itemBox = $("itemized-editor");

  if (mode === "itemized") {
    box.classList.add("hidden");
    box.innerHTML = "";
    itemBox?.classList.remove("hidden");
    if ($("itemized-rows") && !$("itemized-rows").children.length) {
      addBillItemRow({ name: "", amount: "" });
    }
    recalculateItemizedBill();
    return;
  }

  itemBox?.classList.add("hidden");
  if (mode === "equal") {
    box.classList.add("hidden");
    box.innerHTML = "";
    return;
  }
  box.classList.remove("hidden");
  box.innerHTML = selected.map(o => `
    <div class="split-row">
      <span>${escapeHtml(o.text)}</span>
      <input type="number" min="0" step="${mode === "percentage" ? "0.01" : "1"}" data-split-user="${o.value}" placeholder="${mode === "percentage" ? "%" : "₹"}" required>
    </div>
  `).join("") || '<small class="muted">Select participants first.</small>';
}

function addBillItemRow(item = {}) {
  const container = $("itemized-rows");
  if (!container) return;
  const allIds = state.members.map(m => m.id);
  const selectedConsumers = new Set(item.shared_by && item.shared_by.length ? item.shared_by : allIds);

  const row = document.createElement("div");
  row.className = "itemized-row";
  row.innerHTML = `
    <div class="itemized-row-top">
      <input type="text" class="bill-item-name" placeholder="Dish / Item (e.g. Pasta)" value="${escapeHtml(item.name || '')}">
      <input type="number" min="1" step="1" class="bill-item-price" placeholder="₹" value="${Number(item.amount) || ''}">
      <button type="button" class="secondary-btn btn-sm bill-item-remove-btn" style="padding:0;justify-content:center;" aria-label="Remove item">×</button>
    </div>
    <div class="itemized-members-row">
      ${state.members.map(m => `
        <button type="button" class="item-chip ${selectedConsumers.has(m.id) ? 'selected' : ''}" data-uid="${escapeHtml(m.id)}">${escapeHtml(m.name)}</button>
      `).join("")}
    </div>
  `;
  row.querySelector(".bill-item-remove-btn")?.addEventListener("click", () => {
    row.remove();
    recalculateItemizedBill();
  });
  row.querySelectorAll(".item-chip").forEach(btn => {
    btn.addEventListener("click", () => {
      btn.classList.toggle("selected");
      recalculateItemizedBill();
    });
  });
  row.querySelector(".bill-item-price").addEventListener("input", recalculateItemizedBill);
  container.appendChild(row);
  recalculateItemizedBill();
}

function collectBillItems() {
  const items = [];
  document.querySelectorAll(".itemized-row").forEach(row => {
    const name = row.querySelector(".bill-item-name")?.value.trim() || "";
    const amount = Number(row.querySelector(".bill-item-price")?.value || 0);
    const sharedBy = [...row.querySelectorAll(".item-chip.selected")].map(b => b.dataset.uid);
    if (name && amount > 0 && sharedBy.length) {
      items.push({ name, amount: Math.round(amount), shared_by: sharedBy });
    }
  });
  return items;
}

window.recalculateItemizedBill = function() {
  const mode = $("split-type")?.value;
  if (mode !== "itemized") return;
  const preview = $("itemized-summary-preview");
  const items = collectBillItems();
  const tax = Math.max(0, Math.round(Number($("itemized-tax")?.value || 0)));

  if (!items.length) {
    if (preview) preview.textContent = "Add dishes/items and tap who ate each one.";
    return;
  }

  const perUser = Object.fromEntries(state.members.map(m => [m.id, 0]));
  let itemsTotal = 0;
  items.forEach(it => {
    itemsTotal += it.amount;
    const base = Math.floor(it.amount / it.shared_by.length);
    const rem = it.amount % it.shared_by.length;
    it.shared_by.forEach((uid, idx) => {
      if (uid in perUser) perUser[uid] += base + (idx < rem ? 1 : 0);
    });
  });

  if (tax > 0 && itemsTotal > 0) {
    const taxAlloc = state.members.map(m => {
      const exact = tax * (perUser[m.id] / itemsTotal);
      const floored = Math.floor(exact);
      return { id: m.id, floored, frac: exact - floored };
    });
    const remTax = tax - taxAlloc.reduce((s, x) => s + x.floored, 0);
    [...taxAlloc].sort((a, b) => b.frac - a.frac).slice(0, remTax).forEach(x => { x.floored += 1; });
    taxAlloc.forEach(x => { perUser[x.id] += x.floored; });
  }

  const grandTotal = itemsTotal + tax;
  $("expense-amount").value = grandTotal;
  const breakdown = state.members
    .filter(m => perUser[m.id] > 0)
    .map(m => `${escapeHtml(m.name)}: <b>${money(perUser[m.id])}</b>`)
    .join(" · ");
  if (preview) preview.innerHTML = `Total: <b>${money(grandTotal)}</b><br>${breakdown || 'Select members on items'}`;
};

function compressBillImage(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("Could not read bill image."));
    reader.onload = () => {
      const img = new Image();
      img.onerror = () => reject(new Error("Invalid image file."));
      img.onload = () => {
        const maxDim = 720;
        let { width, height } = img;
        if (width > maxDim || height > maxDim) {
          const ratio = Math.min(maxDim / width, maxDim / height);
          width = Math.round(width * ratio);
          height = Math.round(height * ratio);
        }
        const canvas = document.createElement("canvas");
        canvas.width = width;
        canvas.height = height;
        const ctx = canvas.getContext("2d");
        ctx.drawImage(img, 0, 0, width, height);
        resolve(canvas.toDataURL("image/jpeg", 0.58));
      };
      img.src = reader.result;
    };
    reader.readAsDataURL(file);
  });
}

function clearBillPhoto() {
  state.receiptImage = null;
  if ($("expense-receipt-input")) $("expense-receipt-input").value = "";
  $("bill-photo-preview-wrap")?.classList.add("hidden");
  $("scan-bill-btn")?.classList.add("hidden");
  $("clear-bill-photo-btn")?.classList.add("hidden");
}

async function scanOrExtractBill(useImage = false) {
  const error = $("expense-form-error");
  error.textContent = "";
  const rawText = $("bill-paste-text")?.value || "";
  if (useImage && !state.receiptImage) {
    error.textContent = "Upload a bill photo first.";
    return;
  }
  if (!useImage && !rawText.trim() && !state.receiptImage) {
    error.textContent = "Paste bill text or upload a bill photo first.";
    return;
  }

  try {
    toast("Extracting bill items...");
    const res = await api(`/groups/${encodeURIComponent(state.groupCode)}/expenses/parse-bill`, {
      method: "POST",
      body: JSON.stringify({
        receipt_image: useImage ? state.receiptImage : null,
        raw_text: rawText,
      }),
    });
    if (res.title && !$("expense-title").value.trim()) {
      $("expense-title").value = res.title;
    }
    if (res.category) {
      $("expense-category").value = res.category;
    }
    $("split-type").value = "itemized";
    if (res.items && res.items.length) {
      $("itemized-rows").innerHTML = "";
      res.items.forEach(it => addBillItemRow(it));
      if ($("itemized-tax")) $("itemized-tax").value = res.tax_amount || 0;
      toast(`Extracted ${res.items.length} item(s). Tap who ate what below!`);
    } else if (res.note) {
      toast(res.note);
    } else {
      toast("No lines detected — add dishes below while viewing the uploaded photo.");
    }
    renderSplitEditor();
  } catch (e) {
    error.textContent = e.message;
  }
}

function openExpenseModal() {
  if (!state.members.length) {
    toast("Member list is loading...");
    return;
  }
  $("expense-title").value = "";
  $("expense-amount").value = "";
  $("expense-notes").value = "";
  $("expense-date").value = dateToday();
  $("split-type").value = "equal";
  $("expense-form-error").textContent = "";
  if ($("itemized-rows")) $("itemized-rows").innerHTML = "";
  if ($("itemized-tax")) $("itemized-tax").value = 0;
  if ($("bill-paste-text")) $("bill-paste-text").value = "";
  clearBillPhoto();
  selectAllParticipants(true);
  $("expense-dialog").showModal();
}

async function submitExpense(ev) {
  ev.preventDefault();
  const error = $("expense-form-error");
  error.textContent = "";
  const submitBtn = ev.target.querySelector('button[type="submit"]');
  if (submitBtn) submitBtn.disabled = true;

  try {
    const participants = [...$("expense-participants").selectedOptions].map(o => o.value);
    const splitType = $("split-type").value;
    const payload = {
      title: $("expense-title").value.trim(),
      category: $("expense-category").value,
      amount: Number($("expense-amount").value),
      paid_by_user_id: $("expense-payer").value,
      split_type: splitType,
      participant_user_ids: participants,
      receipt_image: state.receiptImage || null,
      expense_date: $("expense-date").value,
      notes: $("expense-notes").value.trim(),
    };

    if (splitType === "itemized") {
      recalculateItemizedBill();
      const billItems = collectBillItems();
      const tax = Math.max(0, Math.round(Number($("itemized-tax")?.value || 0)));
      if (!billItems.length) {
        error.textContent = "Add at least one bill item and assign who shared it.";
        return;
      }
      const derivedSet = new Set([payload.paid_by_user_id]);
      billItems.forEach(it => it.shared_by.forEach(uid => derivedSet.add(uid)));
      payload.participant_user_ids = [...derivedSet];
      payload.receipt_items = billItems;
      payload.tax_amount = tax;
      payload.amount = Number($("expense-amount").value);
    } else if (!payload.participant_user_ids.length) {
      error.textContent = "Select at least one participant sharing this expense.";
      return;
    }

    if (splitType === "custom") {
      const splits = [];
      let sum = 0;
      document.querySelectorAll("[data-split-user]").forEach(inp => {
        const amt = Number(inp.value || 0);
        sum += amt;
        splits.push({ user_id: inp.dataset.splitUser, share_amount: amt });
      });
      if (Math.abs(sum - payload.amount) > 0.01) {
        error.textContent = `Custom shares sum to ₹${sum}, but expense amount is ₹${payload.amount}.`;
        return;
      }
      payload.splits = splits;
    } else if (splitType === "percentage") {
      const splits = [];
      let sum = 0;
      document.querySelectorAll("[data-split-user]").forEach(inp => {
        const pct = Number(inp.value || 0);
        sum += pct;
        splits.push({ user_id: inp.dataset.splitUser, share_percentage: pct });
      });
      if (Math.abs(sum - 100) > 0.01) {
        error.textContent = `Percentages sum to ${sum}%, must equal 100%.`;
        return;
      }
      payload.splits = splits;
    }

    await api(`/groups/${encodeURIComponent(state.groupCode)}/expenses`, {
      method: "POST",
      body: JSON.stringify(payload),
    });

    $("expense-dialog").close();
    toast("Expense saved and balances updated!");
    await syncDashboard();
  } catch (e) {
    error.textContent = e.message;
  } finally {
    if (submitBtn) submitBtn.disabled = false;
  }
}

// Settle Debt Modal
window.openSettleModal = function(fromId, toId, amount, fromName, toName) {
  $("settle-from-id").value = fromId;
  $("settle-to-id").value = toId;
  $("settle-direction-desc").textContent = `${fromName} paying ${toName}`;
  $("settle-amount").value = amount;
  $("settle-date").value = dateToday();
  $("settle-note").value = "";
  $("settle-error").textContent = "";
  $("settle-dialog").showModal();
};

async function submitSettlement(ev) {
  ev.preventDefault();
  const error = $("settle-error");
  error.textContent = "";

  try {
    await api(`/groups/${encodeURIComponent(state.groupCode)}/settlements`, {
      method: "POST",
      body: JSON.stringify({
        from_user_id: $("settle-from-id").value,
        to_user_id: $("settle-to-id").value,
        amount: Number($("settle-amount").value),
        settlement_date: $("settle-date").value,
        note: $("settle-note").value.trim(),
      }),
    });
    $("settle-dialog").close();
    toast("Settlement recorded. Balances refreshed.");
    await syncDashboard();
  } catch (e) {
    error.textContent = e.message;
  }
}

/* ==================== ITINERARY MODULE ==================== */

function renderTrip() {
  const g = state.group || {};
  $("trip-title-display").textContent = g.trip_title || g.name || "EDITH Annual Trip";
  $("trip-budget-display").textContent = money(g.planned_trip_budget || 96000);
  $("trip-notes-display").textContent = g.trip_notes || "No notes added yet.";

  if (g.trip_start_date && g.trip_end_date) {
    $("trip-dates-display").textContent = `${g.trip_start_date} to ${g.trip_end_date}`;
  } else {
    $("trip-dates-display").textContent = "Set travel dates";
  }

  const stops = g.trip_stops || [];
  const container = $("trip-stops");
  if (!stops.length) {
    container.innerHTML = '<div class="empty-state">No destinations added yet. Tap "Edit Route" to plan your stops.</div>';
  } else {
    container.innerHTML = stops.map((s, idx) => `
      <div class="stop-card">
        <div>
          <h3>Stop ${s.stop_number || idx + 1}: ${escapeHtml(s.destination_name || s.destination)}</h3>
          <p>${s.arrival_date ? `Arrives: ${s.arrival_date}` : ''} ${s.nights ? `· ${s.nights} nights` : (s.notes ? `· ${escapeHtml(s.notes)}` : '')} ${s.transit_mode || s.transport ? `· Transit: ${escapeHtml(s.transit_mode || s.transport)}` : ''}</p>
        </div>
      </div>
    `).join("");
  }
}

function openTripDialog() {
  const g = state.group || {};
  $("trip-title-input").value = g.trip_title || g.name || "";
  $("trip-start").value = g.trip_start_date || "";
  $("trip-end").value = g.trip_end_date || "";
  $("trip-budget-input").value = g.planned_trip_budget || 96000;
  $("trip-notes-input").value = g.trip_notes || "";
  $("trip-form-error").textContent = "";

  const container = $("stop-editor");
  container.innerHTML = "";
  const stops = g.trip_stops || [];
  stops.forEach(addStopInputRow);
  $("trip-dialog").showModal();
}

function addStopInputRow(stop = {}) {
  const container = $("stop-editor");
  const div = document.createElement("div");
  div.className = "stop-edit-card";
  const parsedNights = stop.nights ?? (stop.notes ? parseInt(stop.notes, 10) : null) ?? 1;
  div.innerHTML = `
    <div style="display:flex;justify-content:space-between;margin-bottom:8px;">
      <b style="font-size:12px;">Stop Destination</b>
      <button type="button" class="secondary-btn btn-sm stop-remove-btn">Remove</button>
    </div>
    <input class="stop-name" placeholder="Destination name" value="${escapeHtml(stop.destination_name || stop.destination || '')}" required>
    <div class="form-row" style="margin-top:8px;">
      <input type="date" class="stop-date" value="${escapeHtml(stop.arrival_date || '')}">
      <input type="number" class="stop-nights" min="0" placeholder="Nights" value="${Number.isNaN(parsedNights) ? 1 : parsedNights}">
    </div>
  `;
  div.querySelector(".stop-remove-btn")?.addEventListener("click", () => div.remove());
  container.appendChild(div);
}

async function submitTripPlan(ev) {
  ev.preventDefault();
  const error = $("trip-form-error");
  error.textContent = "";

  const stops = [];
  document.querySelectorAll(".stop-edit-card").forEach((card, idx) => {
    const dest = card.querySelector(".stop-name").value.trim();
    if (dest) {
      stops.push({
        stop_number: idx + 1,
        destination_name: dest,
        arrival_date: card.querySelector(".stop-date").value || null,
        nights: Number(card.querySelector(".stop-nights").value || 1),
      });
    }
  });

  try {
    const tripTitle = $("trip-title-input").value.trim();
    const derivedDest = stops.slice(0, 2).map(s => s.destination_name).filter(Boolean).join(", ") || tripTitle;
    await api(`/groups/${encodeURIComponent(state.groupCode)}/trip-plan`, {
      method: "PATCH",
      body: JSON.stringify({
        trip_title: tripTitle,
        trip_destination: derivedDest,
        trip_start_date: $("trip-start").value || null,
        trip_end_date: $("trip-end").value || null,
        planned_trip_budget: Number($("trip-budget-input").value || 0),
        notes: $("trip-notes-input").value.trim(),
        stops: stops.map(s => ({
          destination: s.destination_name,
          arrival_date: s.arrival_date,
          departure_date: null,
          transport: "",
          accommodation: "",
          notes: `${s.nights} nights`,
        })),
      }),
    });
    $("trip-dialog").close();
    toast("Trip details saved!");
    await syncDashboard();
  } catch (e) {
    error.textContent = e.message;
  }
}

/* ==================== SAFAR AI TRIP & BUDGET PLANNER ==================== */

function openAiPlannerDialog() {
  const g = state.group || {};
  $("ai-budget").value = g.planned_trip_budget || state.fundSummary?.fund_target || 96000;
  $("ai-travelers").value = state.members.length || 4;
  $("ai-start-date").value = g.trip_start_date || dateToday();
  $("ai-planner-error").textContent = "";
  $("ai-planner-dialog").showModal();
}

async function runAiPlanner(ev, overrideDestination = null) {
  if (ev) ev.preventDefault();
  const error = $("ai-planner-error");
  error.textContent = "";
  const btn = $("ai-generate-btn");
  if (btn) {
    btn.disabled = true;
    btn.textContent = "Generating Safar Plan...";
  }

  try {
    const dest = overrideDestination !== null ? overrideDestination : $("ai-destination").value.trim();
    if (overrideDestination !== null) $("ai-destination").value = overrideDestination;
    const plan = await api(`/groups/${encodeURIComponent(state.groupCode)}/ai/plan-trip`, {
      method: "POST",
      body: JSON.stringify({
        origin_city: $("ai-origin").value.trim() || "Bengaluru",
        destination: dest,
        days: Number($("ai-days").value || 6),
        travelers: Number($("ai-travelers").value || 4),
        total_budget: Number($("ai-budget").value || 96000),
        start_date: $("ai-start-date").value || null,
        style: $("ai-style").value,
        season: $("ai-season").value,
        preferences: $("ai-preferences").value.trim(),
      }),
    });
    state.lastAiPlan = plan;
    renderAiPlanOutput(plan);
  } catch (e) {
    error.textContent = e.message;
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = "✦ Calculate Budget & Generate Plan";
    }
  }
}

function renderAiPlanOutput(plan) {
  const out = $("ai-plan-output");
  if (!out) return;
  const bd = plan.breakdown || {};
  const isAdmin = state.user?.role === "admin";
  out.classList.remove("hidden");
  out.innerHTML = `
    <div class="ai-verdict-card">
      <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;">
        <div>
          <span class="eyebrow-accent">${escapeHtml(plan.engine)} · ${escapeHtml(plan.recommended_mode)}</span>
          <h3 style="font-size:16px;margin-top:2px;">${escapeHtml(plan.trip_title)}</h3>
          <p class="muted" style="margin-top:4px;">${escapeHtml(plan.verdict)}</p>
        </div>
        <div style="text-align:right;white-space:nowrap;">
          <small class="muted">EST. TOTAL</small>
          <strong style="display:block;font-size:18px;">${money(plan.estimated_total)}</strong>
          <small class="muted">${money(plan.per_person_cost)} / person</small>
        </div>
      </div>
    </div>

    <div class="ai-breakdown-grid">
      <div class="ai-breakdown-cell"><small>Return Travel</small><strong>${money(bd.return_travel)}</strong></div>
      <div class="ai-breakdown-cell"><small>Local Cab / SUV</small><strong>${money(bd.local_transit)}</strong></div>
      <div class="ai-breakdown-cell"><small>Accommodation</small><strong>${money(bd.accommodation)}</strong></div>
      <div class="ai-breakdown-cell"><small>Food &amp; Cafes</small><strong>${money(bd.food_and_dining)}</strong></div>
      <div class="ai-breakdown-cell"><small>Permits &amp; Entry</small><strong>${money(bd.activities_and_permits)}</strong></div>
      <div class="ai-breakdown-cell"><small>Safety Buffer</small><strong>${money(bd.emergency_buffer)}</strong></div>
    </div>

    <div>
      <span class="eyebrow-accent">SUGGESTED STOPS (${plan.stops?.length || 0})</span>
      <div class="disbursement-list" style="margin-top:6px;">
        ${(plan.stops || []).map((s, idx) => `
          <div class="disb-card">
            <div>
              <b>Stop ${idx + 1}: ${escapeHtml(s.destination)}</b>
              <small>${s.arrival_date || ''} → ${s.departure_date || ''} · ${escapeHtml(s.transport || '')} · ${escapeHtml(s.accommodation || '')}</small>
              <small>${escapeHtml(s.notes || '')}</small>
            </div>
          </div>
        `).join("")}
      </div>
    </div>

    ${plan.recommendations && plan.recommendations.length ? `
      <div>
        <span class="eyebrow-accent">WHERE ELSE CAN WE GO FOR ${money(plan.target_budget)}?</span>
        <div class="ai-reco-list" style="margin-top:6px;">
          ${plan.recommendations.map(r => `
            <button type="button" class="ai-reco-chip" data-action="ai-reco" data-dest="${escapeHtml(r.destination)}">
              <b>${escapeHtml(r.destination)}</b> · ${money(r.estimated_total)} <small class="muted">(${escapeHtml(r.fit_label)})</small>
            </button>
          `).join("")}
        </div>
      </div>
    ` : ''}

    ${isAdmin ? `<button type="button" class="primary-btn full" data-action="ai-apply">✓ Apply Route &amp; Budget to Trip Itinerary</button>` : ''}
  `;
}

window.selectAiReco = function(dest) {
  runAiPlanner(null, dest);
};

window.applyAiPlanToTrip = async function() {
  if (!state.lastAiPlan) return;
  const p = state.lastAiPlan;
  try {
    await api(`/groups/${encodeURIComponent(state.groupCode)}/trip-plan`, {
      method: "PATCH",
      body: JSON.stringify({
        trip_title: p.trip_title,
        trip_destination: p.destination || p.trip_title,
        trip_start_date: p.trip_start_date,
        trip_end_date: p.trip_end_date,
        planned_trip_budget: p.estimated_total,
        notes: p.notes,
        stops: (p.stops || []).map(s => ({
          destination: s.destination,
          arrival_date: s.arrival_date,
          departure_date: s.departure_date,
          transport: s.transport || "",
          accommodation: s.accommodation || "",
          notes: s.notes || "",
        })),
      }),
    });
    $("ai-planner-dialog").close();
    toast("Safar AI plan applied to group itinerary!");
    await syncDashboard();
    renderTrip();
  } catch (e) {
    $("ai-planner-error").textContent = e.message;
  }
};

/* ==================== AUDIT LOGS ==================== */

async function openAuditDialog() {
  $("audit-dialog").showModal();
  const stream = $("audit-log-stream");
  stream.innerHTML = '<p class="muted">Loading audit history...</p>';

  try {
    const res = await api("/admin/audit-logs?limit=40");
    const logs = res.audit_logs || res.logs || [];
    if (!logs.length) {
      stream.innerHTML = '<p class="muted">No audit events recorded yet.</p>';
      return;
    }
    stream.innerHTML = logs.map(l => `
      <div class="audit-item">
        <div style="display:flex;justify-content:space-between;color:var(--muted);margin-bottom:4px;">
          <span><b>${escapeHtml(l.actor_name || 'System')}</b> (${escapeHtml(l.action)})</span>
          <span>${l.timestamp ? l.timestamp.slice(0, 19).replace('T', ' ') : ''}</span>
        </div>
        <p style="margin:0;">${escapeHtml(l.notes || '')}</p>
      </div>
    `).join("");
  } catch (e) {
    stream.innerHTML = `<p class="error-text">${escapeHtml(e.message)}</p>`;
  }
}

/* ==================== SECURITY & PASSWORD CHANGE ==================== */

function openPasswordModal() {
  $("pwd-phone").value = state.user?.phone ? state.user.phone.replace("+91", "") : "";
  $("pwd-current").value = "";
  $("pwd-new").value = "";
  $("pwd-confirm").value = "";
  $("pwd-current").type = "password";
  $("pwd-new").type = "password";
  $("pwd-confirm").type = "password";
  const toggle = $("pwd-toggle-visibility");
  if (toggle) toggle.checked = false;
  $("password-form-error").textContent = "";
  const label = $("password-user-label");
  if (label) {
    label.textContent = state.user?.name ? `Signed in as ${state.user.name} (${state.user.email || ""})` : "Signed in";
  }
  const adminSection = $("admin-crew-phones-section");
  if (adminSection) {
    const isAdmin = state.user?.role === "admin";
    adminSection.classList.toggle("hidden", !isAdmin);
    if (isAdmin) {
      renderCrewPhoneRows();
      loadSmsGatewayStatus();
    }
  }
  $("password-dialog").showModal();
}

async function loadSmsGatewayStatus() {
  const statusEl = $("sms-gateway-status-text");
  const resultEl = $("test-sms-result");
  if (!statusEl) return;
  statusEl.textContent = "Checking SMS gateway...";
  if (resultEl) resultEl.textContent = "";
  try {
    const res = await api("/notifications/status");
    if (!res.sms_enabled) {
      statusEl.textContent = `Simulation Mode (${res.provider}) — set SMS_ENABLED=true in Render`;
    } else if (res.gateway_ok) {
      statusEl.textContent = `Live: ${res.provider.toUpperCase()} · ${res.gateway_note || "Connected"}`;
    } else {
      statusEl.textContent = `${res.provider.toUpperCase()}: ${res.gateway_note || "Check device/key"}`;
    }
    const last = (res.recent_logs || [])[0];
    if (resultEl && last) {
      resultEl.textContent = last.error_detail
        ? `Last log (${last.status}): ${last.error_detail}`
        : `Last log: ${last.template || "SMS"} to ${last.phone || "crew"} -> ${last.status}`;
    }
  } catch (e) {
    statusEl.textContent = "Could not load SMS status.";
  }
}

async function sendAdminTestSms() {
  const resultEl = $("test-sms-result");
  const phone = $("pwd-phone")?.value.trim() || state.user?.phone || "";
  if (!phone || phone.replace(/\D/g, "").length < 10) {
    if (resultEl) resultEl.textContent = "Save a valid 10-digit mobile number above first.";
    toast("Enter your 10-digit mobile number above first.");
    return;
  }
  const btn = $("send-test-sms-btn");
  if (btn) btn.disabled = true;
  if (resultEl) resultEl.textContent = "Sending test SMS...";
  try {
    const res = await api("/notifications/test", {
      method: "POST",
      body: JSON.stringify({ phone }),
    });
    if (resultEl) resultEl.textContent = res.message || "Test SMS complete.";
    toast(res.message || "Test SMS complete.");
  } catch (e) {
    if (resultEl) resultEl.textContent = e.message;
    toast(e.message || "Test SMS failed.");
  } finally {
    if (btn) btn.disabled = false;
  }
}

function renderCrewPhoneRows() {
  const box = $("crew-phone-rows");
  if (!box) return;
  box.innerHTML = (state.members || []).map(m => `
    <div class="crew-phone-row">
      <span class="crew-phone-name">${escapeHtml(m.name)}</span>
      <input type="tel" placeholder="10-digit mobile" value="${escapeHtml((m.phone || '').replace('+91', ''))}">
      <button type="button" class="secondary-btn btn-sm" data-action="save-member-phone" data-uid="${escapeHtml(m.id)}" data-name="${escapeHtml(m.name)}">Save</button>
    </div>
  `).join("");
}

window.saveCrewMemberPhone = async function(userId, memberName, inputEl = null) {
  const phone = inputEl ? inputEl.value.trim() : "";
  if (!phone) {
    toast(`Enter a 10-digit mobile number for ${memberName}.`);
    return;
  }
  try {
    const res = await api(`/admin/members/${encodeURIComponent(userId)}/phone`, {
      method: "PUT",
      body: JSON.stringify({ phone }),
    });
    const mem = state.members.find(m => m.id === userId);
    if (mem) mem.phone = res.phone;
    if (state.user && state.user.id === userId) {
      state.user.phone = res.phone;
      $("pwd-phone").value = res.phone.replace("+91", "");
      try {
        sessionStorage.setItem("edith_user", JSON.stringify(state.user));
      } catch {}
    }
    toast(`${memberName}'s mobile saved (${res.phone}) for SMS automation!`);
  } catch (e) {
    toast(e.message || "Failed to update phone");
  }
};

async function savePhoneNumber() {
  const phone = $("pwd-phone").value.trim();
  if (!phone) {
    toast("Please enter a 10-digit mobile number.");
    return;
  }
  try {
    const res = await api("/auth/phone", {
      method: "PUT",
      body: JSON.stringify({ phone }),
    });
    if (state.user) {
      state.user.phone = res.phone;
      try {
        sessionStorage.setItem("edith_user", JSON.stringify(state.user));
      } catch {}
    }
    toast("Mobile number saved for automated SMS!");
  } catch (e) {
    toast(e.message || "Failed to save phone number");
  }
}

async function triggerSmsReminders() {
  const btn = $("send-sms-reminders-btn");
  if (btn) btn.disabled = true;
  try {
    toast("Dispatching automated SMS reminders...");
    const res = await api(`/groups/${encodeURIComponent(state.groupCode)}/kitty/reminders`, {
      method: "POST",
    });
    toast(res.message || "SMS Reminders dispatched successfully!");
  } catch (e) {
    toast(e.message || "Failed to dispatch reminders");
  } finally {
    if (btn) btn.disabled = false;
  }
}

async function submitChangePassword(ev) {
  ev.preventDefault();
  const error = $("password-form-error");
  error.textContent = "";

  const current = $("pwd-current").value;
  const newPwd = $("pwd-new").value;
  const confirm = $("pwd-confirm").value;

  if (!current) {
    error.textContent = "Please enter your current password.";
    return;
  }
  if (!newPwd || newPwd.length < 6) {
    error.textContent = "New password must be at least 6 characters long.";
    return;
  }
  if (newPwd !== confirm) {
    error.textContent = "New password and confirmation do not match.";
    return;
  }
  if (current === newPwd) {
    error.textContent = "New password must be different from current password.";
    return;
  }

  try {
    const res = await api("/auth/change-password", {
      method: "POST",
      body: JSON.stringify({
        current_password: current,
        new_password: newPwd,
      }),
    });

    if (res.access_token) {
      state.token = res.access_token;
      try {
        sessionStorage.setItem("edith_token", state.token);
      } catch {}
    }

    $("password-dialog").close();
    toast(res.message || "Password updated successfully!");
  } catch (e) {
    error.textContent = e.message;
  }
}

/* ==================== EVENT LISTENERS ==================== */

// Login Form
$("login-form")?.addEventListener("submit", async ev => {
  ev.preventDefault();
  const error = $("login-error");
  error.textContent = "";

  try {
    const data = await api("/auth/login", {
      method: "POST",
      body: JSON.stringify({
        email: $("login-email").value.trim(),
        password: $("login-password").value,
      }),
    });
    loginSuccess(data);
  } catch (e) {
    error.textContent = e.message;
  }
});

// Logout Buttons
$("logout-btn")?.addEventListener("click", logout);
$("mobile-logout-btn")?.addEventListener("click", logout);

// Navigation
document.querySelectorAll(".nav-link").forEach(b => b.addEventListener("click", () => showView(b.dataset.view)));
document.querySelectorAll("[data-go]").forEach(b => b.addEventListener("click", () => showView(b.dataset.go)));
$("refresh-btn")?.addEventListener("click", async () => {
  await loadApp();
  toast("Synced with database");
});

// Expense Form, Bill Upload & Itemized Participants
$("open-expense-modal")?.addEventListener("click", openExpenseModal);
$("expense-form")?.addEventListener("submit", submitExpense);
$("split-type")?.addEventListener("change", renderSplitEditor);
$("select-all-participants")?.addEventListener("click", () => selectAllParticipants(true));
$("clear-participants")?.addEventListener("click", () => selectAllParticipants(false));
$("add-bill-item-btn")?.addEventListener("click", () => addBillItemRow({ name: "", amount: "" }));
$("itemized-tax")?.addEventListener("input", recalculateItemizedBill);
$("scan-bill-btn")?.addEventListener("click", () => scanOrExtractBill(true));
$("extract-text-bill-btn")?.addEventListener("click", () => scanOrExtractBill(false));
$("clear-bill-photo-btn")?.addEventListener("click", clearBillPhoto);
$("expense-receipt-input")?.addEventListener("change", async (ev) => {
  const file = ev.target.files?.[0];
  if (!file) {
    clearBillPhoto();
    return;
  }
  try {
    const compressed = await compressBillImage(file);
    const verifiedImg = safeImageUrl(compressed);
    if (!verifiedImg) throw new Error("Unsupported image format.");
    state.receiptImage = verifiedImg;
    $("bill-photo-preview").src = verifiedImg;
    $("bill-photo-preview-wrap")?.classList.remove("hidden");
    $("scan-bill-btn")?.classList.remove("hidden");
    $("clear-bill-photo-btn")?.classList.remove("hidden");
    toast("Bill photo attached! Tap 'Scan Bill' or assign items.");
  } catch (e) {
    toast(e.message);
    clearBillPhoto();
  }
});

// Admin Direct Collection Modal
$("admin-collect-btn")?.addEventListener("click", openAdminCollectModal);
$("admin-collect-form")?.addEventListener("submit", submitAdminCollection);

// Fund Spending Disbursement
$("open-disbursement-modal")?.addEventListener("click", openDisbursementModal);
$("fund-disbursement-form")?.addEventListener("submit", submitDisbursement);

// Member UTR Form
$("fund-submit-form")?.addEventListener("submit", submitFundReference);

// Toggle All Members in Fund Schedule
$("toggle-all-contributions-btn")?.addEventListener("click", () => {
  state.showAllMembersSchedule = !state.showAllMembersSchedule;
  $("toggle-all-contributions-btn").textContent = state.showAllMembersSchedule ? "Show My Schedule Only" : "Show All 4 Members";
  renderFund();
});

// Settlement Form
$("settle-form")?.addEventListener("submit", submitSettlement);

// Trip Plan & Safar AI Planner
$("edit-trip-btn")?.addEventListener("click", openTripDialog);
$("open-ai-planner-btn")?.addEventListener("click", openAiPlannerDialog);
$("ai-planner-form")?.addEventListener("submit", runAiPlanner);
$("add-stop-btn")?.addEventListener("click", () => addStopInputRow());
$("trip-form")?.addEventListener("submit", submitTripPlan);

// Password Change & Crew SMS Roster
function buildWhatsAppUrl(userId, messageText) {
  const mem = state.members.find(m => m.id === userId);
  const digits = String(mem?.phone || "").replace(/\D/g, "").slice(-10);
  const target = digits.length === 10 ? `91${digits}` : "";
  return `https://wa.me/${target}?text=${encodeURIComponent(messageText)}`;
}

window.openWhatsAppFundReminder = function(userId, memberName, monthIndex, amount) {
  const holder = state.group?.custody_holder_name || "Prajwal";
  const msg = `EDITH Trip Fund: Hi ${memberName}, gentle reminder for Month ${monthIndex} contribution of Rs ${amount}. Please send via UPI/GPay to ${holder}.`;
  window.open(buildWhatsAppUrl(userId, msg), "_blank", "noopener");
};

window.openWhatsAppDebtReminder = function(fromUserId, fromName, toName, amount) {
  const msg = `EDITH Split Expenses: Hi ${fromName}, your pending settlement is Rs ${amount} to ${toName}. Let's settle via UPI when free.`;
  window.open(buildWhatsAppUrl(fromUserId, msg), "_blank", "noopener");
};

function shareFundWhatsAppSummary() {
  const fs = state.fundSummary || {};
  const list = (state.user?.role === "admin" && state.allContributions.length) ? state.allContributions : state.myContributions;
  const pendingM1 = list.filter(c => c.status !== "verified").slice(0, 6).map(c => `- ${c.member_name || c.user_name}: Month ${c.month_index} (Rs ${c.amount_due})`).join("\n");
  const msg = [
    `EDITH Trip Fund Update (${state.groupCode})`,
    `Collected: ${money(fs.fund_collected || 0)} / ${money(fs.fund_target || 96000)}`,
    `Available Balance: ${money(fs.kitty_balance ?? 0)}`,
    pendingM1 ? `\nNext Pending:\n${pendingM1}` : "\nAll scheduled contributions paid!",
  ].join("\n");
  window.open(`https://wa.me/?text=${encodeURIComponent(msg)}`, "_blank", "noopener");
}

function shareExpensesWhatsAppSummary() {
  const sug = state._lastBalancesData?.suggested_settlements || [];
  const lines = sug.map(s => `- ${s.from_name} pays ${s.to_name}: Rs ${s.amount}`).join("\n");
  const msg = [
    `EDITH Split Expenses (${state.groupCode})`,
    `Total Shared Spending: ${$("expense-total")?.textContent || "₹0"}`,
    lines ? `\nSettle Up:\n${lines}` : "\nEveryone is settled up!",
  ].join("\n");
  window.open(`https://wa.me/?text=${encodeURIComponent(msg)}`, "_blank", "noopener");
}

$("open-password-btn")?.addEventListener("click", openPasswordModal);
$("manage-phones-btn")?.addEventListener("click", openPasswordModal);
$("share-fund-wa-btn")?.addEventListener("click", shareFundWhatsAppSummary);
$("share-expenses-wa-btn")?.addEventListener("click", shareExpensesWhatsAppSummary);
$("sidebar-password-btn")?.addEventListener("click", openPasswordModal);
$("quick-action-password")?.addEventListener("click", openPasswordModal);
$("sidebar-profile-card")?.addEventListener("click", openPasswordModal);
$("password-form")?.addEventListener("submit", submitChangePassword);
$("save-phone-btn")?.addEventListener("click", savePhoneNumber);
$("send-test-sms-btn")?.addEventListener("click", sendAdminTestSms);
$("send-sms-reminders-btn")?.addEventListener("click", triggerSmsReminders);
$("pwd-toggle-visibility")?.addEventListener("change", (e) => {
  const t = e.target.checked ? "text" : "password";
  $("pwd-current").type = t;
  $("pwd-new").type = t;
  $("pwd-confirm").type = t;
});

// Audit Dialog & Close Buttons
$("audit-btn")?.addEventListener("click", openAuditDialog);
document.querySelectorAll("[data-close]").forEach(b => b.addEventListener("click", () => $(b.dataset.close).close()));

// Delegated safe action dispatcher (eliminates inline HTML onclick attributes for strict CSP)
document.addEventListener("click", (ev) => {
  const btn = ev.target?.closest?.("[data-action]");
  if (!btn) return;
  const act = btn.dataset.action;
  if (act === "wa-fund") {
    openWhatsAppFundReminder(btn.dataset.uid || "", btn.dataset.name || "Member", Number(btn.dataset.month || 1), Number(btn.dataset.amount || 2000));
  } else if (act === "verify-contrib") {
    directVerifyContribution(btn.dataset.id || "");
  } else if (act === "revert-contrib") {
    revertContribution(btn.dataset.id || "");
  } else if (act === "open-submit") {
    openFundSubmitModal(btn.dataset.id || "", Number(btn.dataset.month || 1), Number(btn.dataset.amount || 2000));
  } else if (act === "revert-disb") {
    revertDisbursement(btn.dataset.id || "");
  } else if (act === "view-receipt") {
    viewExpenseReceipt(btn.dataset.id || "");
  } else if (act === "reverse-exp") {
    reverseExpense(btn.dataset.id || "");
  } else if (act === "wa-debt") {
    openWhatsAppDebtReminder(btn.dataset.fromId || "", btn.dataset.fromName || "Member", btn.dataset.toName || "Member", Number(btn.dataset.amount || 0));
  } else if (act === "open-settle") {
    openSettleModal(btn.dataset.fromId || "", btn.dataset.toId || "", Number(btn.dataset.amount || 0), btn.dataset.fromName || "Member", btn.dataset.toName || "Member");
  } else if (act === "confirm-settle") {
    confirmSettlement(btn.dataset.id || "");
  } else if (act === "revert-settle") {
    revertSettlement(btn.dataset.id || "");
  } else if (act === "ai-reco") {
    selectAiReco(btn.dataset.dest || "");
  } else if (act === "ai-apply") {
    applyAiPlanToTrip();
  } else if (act === "save-member-phone") {
    const inp = btn.closest(".crew-phone-row")?.querySelector("input");
    saveCrewMemberPhone(btn.dataset.uid || "", btn.dataset.name || "Member", inp || null);
  }
});

// Apple-style GPU Scroll Reveal & Hero Parallax Choreography
let _appleAnimState = { observer: null, scrollBound: false, ticking: false };

function initAppleAnimations() {
  const reducedMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const targets = document.querySelectorAll("#guest-screen .reveal-up");
  if (reducedMotion || !("IntersectionObserver" in window)) {
    targets.forEach(el => el.classList.add("is-visible"));
    return;
  }

  if (!_appleAnimState.observer) {
    _appleAnimState.observer = new IntersectionObserver((entries) => {
      entries.forEach(entry => {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-visible");
          _appleAnimState.observer.unobserve(entry.target);
        }
      });
    }, { threshold: 0.12, rootMargin: "0px 0px -24px 0px" });
  }

  targets.forEach(el => {
    if (el.classList.contains("is-visible")) return;
    const rect = el.getBoundingClientRect();
    if (rect.top < window.innerHeight * 0.94 && rect.bottom > 0) {
      requestAnimationFrame(() => el.classList.add("is-visible"));
    } else {
      _appleAnimState.observer.observe(el);
    }
  });

  if (!_appleAnimState.scrollBound) {
    _appleAnimState.scrollBound = true;
    window.addEventListener("scroll", () => {
      if (_appleAnimState.ticking) return;
      _appleAnimState.ticking = true;
      requestAnimationFrame(() => {
        _appleAnimState.ticking = false;
        const guest = $("guest-screen");
        if (!guest || guest.classList.contains("hidden")) return;
        const heroBg = guest.querySelector(".guest-hero-bg");
        if (heroBg) {
          const offset = Math.min(Math.max(window.scrollY || 0, 0), 480) * 0.22;
          heroBg.style.setProperty("--hero-parallax-y", `${offset.toFixed(1)}px`);
        }
      });
    }, { passive: true });
  }
}

// Portfolio Guest Page & Demo Mode Navigation
$("open-guest-btn")?.addEventListener("click", () => showGuestPage(true));
$("open-demo-btn")?.addEventListener("click", () => startDemoSession(true));
$("guest-login-btn")?.addEventListener("click", () => exitDemoSession("/"));
document.querySelectorAll("[data-guest-login]").forEach(btn => btn.addEventListener("click", () => exitDemoSession("/")));
$("guest-launch-demo-btn")?.addEventListener("click", () => startDemoSession(true));
$("guest-hero-demo-btn")?.addEventListener("click", () => startDemoSession(true));
$("guest-hero-calc-btn")?.addEventListener("click", () => $("guest-calc-section")?.scrollIntoView({ behavior: "smooth" }));
document.querySelectorAll("[data-launch-demo]").forEach(btn => btn.addEventListener("click", () => startDemoSession(true)));
document.querySelectorAll("[data-guest-scroll]").forEach(btn => btn.addEventListener("click", () => $(btn.dataset.guestScroll)?.scrollIntoView({ behavior: "smooth" })));
$("demo-card-bill")?.addEventListener("click", () => {
  if (typeof window.viewExpenseReceipt === "function") window.viewExpenseReceipt("demo_exp_1");
});
$("guest-ai-form")?.addEventListener("submit", runGuestCalculator);

$("demo-switch-role-btn")?.addEventListener("click", async () => {
  if (!state.isDemo || !window.EDITH_DEMO) return;
  state.user = window.EDITH_DEMO.toggleRole();
  state.showAllMembersSchedule = false;
  if ($("toggle-all-contributions-btn")) $("toggle-all-contributions-btn").textContent = "Show All 4 Members";
  applyRoleUiControls();
  await loadApp();
  toast(`Switched to ${state.user.name} (${state.user.role === "admin" ? "Demo Admin" : "Demo Member"})`);
});
$("demo-reset-btn")?.addEventListener("click", async () => {
  if (!state.isDemo || !window.EDITH_DEMO) return;
  state.user = window.EDITH_DEMO.reset();
  applyRoleUiControls();
  await loadApp();
  toast("Demo sandbox reset to initial sample trip.");
});
$("demo-to-guest-btn")?.addEventListener("click", () => exitDemoSession("/guest"));
$("demo-exit-btn")?.addEventListener("click", () => exitDemoSession("/"));

window.addEventListener("popstate", () => {
  const path = window.location.pathname.toLowerCase();
  if (path === "/guest") showGuestPage(false);
  else if (path === "/demo") startDemoSession(false);
  else showLoginScreen(false);
});

window.addEventListener("pageshow", (ev) => {
  if (ev.persisted && !state.isDemo && window.location.pathname === "/" && !sessionStorage.getItem("edith_token")) {
    logout();
  }
});

// Initial route dispatch (/guest, /demo, or active-tab session restore on /)
(async () => {
  try {
    localStorage.removeItem("edith_token");
    localStorage.removeItem("edith_user");
  } catch {}
  const path = window.location.pathname.toLowerCase();
  const mode = new URLSearchParams(window.location.search).get("mode");
  if (path === "/guest" || mode === "guest") {
    showGuestPage(false);
    return;
  }
  if (path === "/demo" || mode === "demo") {
    await startDemoSession(false);
    return;
  }
  const token = sessionStorage.getItem("edith_token");
  const user = sessionStorage.getItem("edith_user");
  if (token && user && !isJwtExpired(token)) {
    try {
      loginSuccess({ access_token: token, user: JSON.parse(user) });
      return;
    } catch {
      logout();
      return;
    }
  }
  showLoginScreen(false);
})();
