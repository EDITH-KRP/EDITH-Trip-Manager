/* =============================================================================
   EDITH TRIP MANAGER — PORTFOLIO GUEST SHOWCASE & ISOLATED SANDBOX DEMO ENGINE
   Zero database writes, zero real crew PII exposure, zero SMS/AI quota spend.
   ============================================================================= */
(function () {
  const SAMPLE_BILL_SVG =
    "data:image/svg+xml;utf8," +
    encodeURIComponent(
      `<svg xmlns="http://www.w3.org/2000/svg" width="380" height="290" viewBox="0 0 380 290">
        <rect width="380" height="290" rx="10" fill="#0d0d0d" stroke="#2e2e2e"/>
        <text x="190" y="34" fill="#ffffff" font-family="monospace" font-size="14" font-weight="bold" text-anchor="middle">CAFE HIKKIM · SPITI</text>
        <text x="190" y="52" fill="#737373" font-family="monospace" font-size="10" text-anchor="middle">DEMO SAMPLE RECEIPT · INV #402</text>
        <line x1="24" y1="68" x2="356" y2="68" stroke="#262626" stroke-dasharray="4 4"/>
        <text x="26" y="92" fill="#e5e5e5" font-family="monospace" font-size="12">Woodfired Pizza x2        920</text>
        <text x="26" y="118" fill="#e5e5e5" font-family="monospace" font-size="12">Tibetan Thukpa Bowl       380</text>
        <text x="26" y="144" fill="#e5e5e5" font-family="monospace" font-size="12">Sea Buckthorn Smoothie    440</text>
        <text x="26" y="170" fill="#e5e5e5" font-family="monospace" font-size="12">Butter Garlic Naan &amp; Curry 620</text>
        <line x1="24" y1="188" x2="356" y2="188" stroke="#262626"/>
        <text x="26" y="212" fill="#a3a3a3" font-family="monospace" font-size="12">CGST + SGST (5%)          120</text>
        <text x="26" y="244" fill="#ffffff" font-family="monospace" font-size="15" font-weight="bold">GRAND TOTAL            Rs 2480</text>
        <text x="190" y="272" fill="#737373" font-family="monospace" font-size="10" text-anchor="middle">SANDBOX DEMO RECEIPT</text>
      </svg>`
    );

  const MONTH_LABELS = [
    "Nov-2026", "Dec-2026", "Jan-2027", "Feb-2027",
    "Mar-2027", "Apr-2027", "May-2027", "Jun-2027",
    "Jul-2027", "Aug-2027", "Sep-2027", "Oct-2027",
  ];

  function createInitialStore() {
    const members = [
      { id: "demo_u1", name: "Arjun", role: "admin", email: "arjun@demo.edith", phone: "+919800000001" },
      { id: "demo_u2", name: "Rohan", role: "member", email: "rohan@demo.edith", phone: "+919800000002" },
      { id: "demo_u3", name: "Kabir", role: "member", email: "kabir@demo.edith", phone: "+919800000003" },
      { id: "demo_u4", name: "Meera", role: "member", email: "meera@demo.edith", phone: "+919800000004" },
    ];

    const group = {
      id: "demo_grp_1",
      name: "Himalayan Showcase",
      group_code: "DEMO-SPITI-27",
      monthly_contribution: 2000,
      duration_months: 12,
      start_date: "2026-11-01",
      custody_holder_name: "Arjun",
      currency: "INR",
      created_by: "demo_u1",
      trip_title: "Spiti & Manali Circuit 2027",
      trip_destination: "Manali & Spiti Valley",
      trip_start_date: "2027-04-15",
      trip_end_date: "2027-04-23",
      planned_trip_budget: 96000,
      trip_notes: "Demo Sandbox: Switch Admin <-> Member from the top bar to test approvals, itemized receipts, AI routes, and reversals safely.",
      trip_stops: [
        { stop_number: 1, destination: "Chandigarh Hub", arrival_date: "2027-04-15", departure_date: "2027-04-16", nights: 1, transport: "Express Flight / Shatabdi", accommodation: "Sector 17 Stay", notes: "Pickup Innova 4x4 SUV" },
        { stop_number: 2, destination: "Manali & Solang", arrival_date: "2027-04-16", departure_date: "2027-04-18", nights: 2, transport: "SUV via Atal Tunnel", accommodation: "Old Manali Timber Villa", notes: "Acclimatize & gear prep" },
        { stop_number: 3, destination: "Kaza / Spiti Loop", arrival_date: "2027-04-18", departure_date: "2027-04-21", nights: 3, transport: "4x4 SUV", accommodation: "Hikkim Eco Homestay", notes: "Key Monastery & Chandratal" },
        { stop_number: 4, destination: "Shimla Heritage Return", arrival_date: "2027-04-21", departure_date: "2027-04-23", nights: 2, transport: "Highway SUV", accommodation: "Lakkar Bazaar Lodge", notes: "Farewell dinner" },
      ],
    };

    const contributions = [];
    const transactions = [];
    let cid = 1;
    let tid = 1;

    for (let m = 1; m <= 12; m++) {
      const cycle = MONTH_LABELS[m - 1];
      const due = `202${m <= 2 ? "6" : "7"}-${String(((m + 9) % 12) + 1).padStart(2, "0")}-10`;
      members.forEach((mem, idx) => {
        const isPaid = m <= 5;
        const isSubmitted = m === 6 && mem.id === "demo_u4";
        const isRejected = m === 6 && mem.id === "demo_u3";
        const rowId = `demo_c_${cid++}`;
        const row = {
          id: rowId,
          user_id: mem.id,
          user_name: mem.name,
          member_name: mem.name,
          month_index: m,
          cycle_month: cycle,
          due_date: due,
          amount_due: 2000,
          amount_paid: isPaid ? 2000 : (isSubmitted ? 2000 : 0),
          utr_reference: isPaid ? `GPY${m}04${idx + 1}98` : (isSubmitted ? "UTR982104512" : null),
          status: isPaid ? "verified" : (isSubmitted ? "submitted" : (isRejected ? "rejected" : "pending")),
          rejection_reason: isRejected ? "UTR screenshot blurry — please re-enter ref" : null,
          notes: isPaid ? "Verified in group fund" : "",
        };
        contributions.push(row);
        if (isPaid && m >= 4) {
          transactions.push({
            id: `demo_tx_${tid++}`,
            transaction_type: "contribution_credit",
            type: "contribution_inflow",
            amount: 2000,
            category: "monthly_contribution",
            description: `Month ${m} savings received from ${mem.name} (Google Pay)`,
            recipient_name: mem.name,
            status: "active",
            reference_id: rowId,
            created_at: `2027-0${m - 2}-08T10:30:00Z`,
          });
        }
      });
    }

    transactions.unshift({
      id: `demo_tx_${tid++}`,
      transaction_type: "disbursement",
      type: "disbursement",
      amount: 14000,
      category: "stay",
      description: "Manali Timber Villa & Spiti Homestay 50% Advance",
      recipient_name: "Himalayan Stays Co.",
      status: "active",
      disbursement_date: "2027-03-14",
      created_at: "2027-03-14T14:20:00Z",
    });

    const expenses = [
      {
        id: "demo_exp_1",
        title: "Cafe Hikkim Woodfired Dinner",
        category: "Food & Dining",
        amount: 2480,
        paid_by_user_id: "demo_u1",
        split_type: "itemized",
        participant_user_ids: ["demo_u1", "demo_u2", "demo_u3", "demo_u4"],
        receipt_items: [
          { name: "Woodfired Pizza x2", amount: 920, shared_by: ["demo_u1", "demo_u2", "demo_u3", "demo_u4"] },
          { name: "Tibetan Thukpa Bowl", amount: 380, shared_by: ["demo_u2", "demo_u4"] },
          { name: "Sea Buckthorn Smoothie", amount: 440, shared_by: ["demo_u1", "demo_u3"] },
          { name: "Butter Garlic Naan & Curry", amount: 620, shared_by: ["demo_u1", "demo_u2", "demo_u3"] },
        ],
        receipt_image: SAMPLE_BILL_SVG,
        splits: [
          { user_id: "demo_u1", share_amount: 691 },
          { user_id: "demo_u2", share_amount: 660 },
          { user_id: "demo_u3", share_amount: 691 },
          { user_id: "demo_u4", share_amount: 438 },
        ],
        expense_date: "2027-03-18",
        notes: "Itemized restaurant split with proportional 5% GST",
        status: "active",
        created_by: "demo_u1",
      },
      {
        id: "demo_exp_2",
        title: "Innova Fuel & Atal Tunnel Toll",
        category: "Fuel",
        amount: 3600,
        paid_by_user_id: "demo_u2",
        split_type: "equal",
        participant_user_ids: ["demo_u1", "demo_u2", "demo_u3", "demo_u4"],
        splits: [
          { user_id: "demo_u1", share_amount: 900 },
          { user_id: "demo_u2", share_amount: 900 },
          { user_id: "demo_u3", share_amount: 900 },
          { user_id: "demo_u4", share_amount: 900 },
        ],
        expense_date: "2027-03-17",
        notes: "Full tank diesel + green tax",
        status: "active",
        created_by: "demo_u2",
      },
      {
        id: "demo_exp_3",
        title: "Solang Gear & Rohtang Permits",
        category: "Activities",
        amount: 2000,
        paid_by_user_id: "demo_u1",
        split_type: "equal",
        participant_user_ids: ["demo_u1", "demo_u2", "demo_u3", "demo_u4"],
        splits: [
          { user_id: "demo_u1", share_amount: 500 },
          { user_id: "demo_u2", share_amount: 500 },
          { user_id: "demo_u3", share_amount: 500 },
          { user_id: "demo_u4", share_amount: 500 },
        ],
        expense_date: "2027-03-16",
        notes: "Snow boots and permit fees",
        status: "active",
        created_by: "demo_u1",
      },
    ];

    const settlements = [
      {
        id: "demo_set_1",
        from_user_id: "demo_u3",
        from_name: "Kabir",
        to_user_id: "demo_u1",
        to_name: "Arjun",
        amount: 1200,
        status: "confirmed",
        note: "Google Pay instant transfer",
        settlement_date: "2027-03-19",
        created_at: "2027-03-19T11:00:00Z",
      },
    ];

    const auditLogs = [
      { id: "demo_aud_1", actor_name: "Arjun", action: "verify_contribution", timestamp: "2027-03-15T12:10:00Z", notes: "Verified Month 5 contributions for 4 demo members" },
      { id: "demo_aud_2", actor_name: "Arjun", action: "kitty_disbursement", timestamp: "2027-03-14T14:20:00Z", notes: "Disbursed Rs 14,000 for Manali & Spiti stay advance" },
      { id: "demo_aud_3", actor_name: "Arjun", action: "create_expense", timestamp: "2027-03-18T21:15:00Z", notes: "Recorded itemized Cafe Hikkim Dinner Rs 2,480 with bill SVG" },
    ];

    return {
      activeRole: "admin",
      members,
      group,
      contributions,
      transactions,
      expenses,
      settlements,
      auditLogs,
      nextId: 100,
    };
  }

  let store = createInitialStore();

  function activeUser() {
    return store.activeRole === "admin" ? store.members[0] : store.members[1];
  }

  function nameOf(uid) {
    return store.members.find((m) => m.id === uid)?.name || "Member";
  }

  function computeBalances() {
    const net = Object.fromEntries(store.members.map((m) => [m.id, 0]));
    let totalExpenses = 0;
    for (const e of store.expenses) {
      if (e.status === "reversed") continue;
      const amt = Number(e.amount || 0);
      totalExpenses += amt;
      net[e.paid_by_user_id] = (net[e.paid_by_user_id] || 0) + amt;
      for (const s of e.splits || []) {
        net[s.user_id] = (net[s.user_id] || 0) - Number(s.share_amount || 0);
      }
    }
    for (const s of store.settlements) {
      if (s.status === "confirmed") {
        net[s.from_user_id] = (net[s.from_user_id] || 0) + Number(s.amount || 0);
        net[s.to_user_id] = (net[s.to_user_id] || 0) - Number(s.amount || 0);
      }
    }

    const creditors = Object.entries(net).filter(([, b]) => b > 0).map(([u, b]) => [u, b]).sort((a, b) => b[1] - a[1]);
    const debtors = Object.entries(net).filter(([, b]) => b < 0).map(([u, b]) => [u, -b]).sort((a, b) => b[1] - a[1]);
    const transfers = [];
    let i = 0;
    let j = 0;
    while (i < debtors.length && j < creditors.length) {
      const amt = Math.min(debtors[i][1], creditors[j][1]);
      if (amt > 0) {
        transfers.push({
          from_user_id: debtors[i][0],
          from_name: nameOf(debtors[i][0]),
          to_user_id: creditors[j][0],
          to_name: nameOf(creditors[j][0]),
          amount: amt,
        });
      }
      debtors[i][1] -= amt;
      creditors[j][1] -= amt;
      if (debtors[i][1] === 0) i++;
      if (creditors[j][1] === 0) j++;
    }

    return {
      group_code: store.group.group_code,
      total_expenses: totalExpenses,
      balances: net,
      member_balances: store.members.map((m) => ({ user_id: m.id, name: m.name, net_balance: net[m.id] || 0 })),
      suggested_settlements: transfers,
    };
  }

  function buildBootstrap() {
    const me = activeUser();
    const totalVerified = store.contributions.filter((c) => c.status === "verified").reduce((s, c) => s + Number(c.amount_paid || c.amount_due || 0), 0);
    const totalDisbursed = store.transactions.filter((t) => t.status !== "reversed" && t.transaction_type === "disbursement").reduce((s, t) => s + Number(t.amount || 0), 0);
    const target = store.group.monthly_contribution * store.group.duration_months * store.members.length;
    const myContribs = store.contributions.filter((c) => c.user_id === me.id);
    const myVerified = myContribs.filter((c) => c.status === "verified").length;

    return {
      group: store.group,
      members: store.members,
      fund_summary: {
        group_name: store.group.name,
        group_code: store.group.group_code,
        monthly_contribution: store.group.monthly_contribution,
        duration_months: store.group.duration_months,
        member_count: store.members.length,
        fund_target: target,
        fund_collected: totalVerified,
        fund_remaining: Math.max(0, target - totalVerified),
        fund_disbursed: totalDisbursed,
        kitty_balance: totalVerified - totalDisbursed,
        progress_percentage: Number(((totalVerified / target) * 100).toFixed(1)),
        my_stats: { verified_months: myVerified, pending_months: 12 - myVerified, total_months: 12 },
      },
      my_contributions: myContribs,
      all_contributions: me.role === "admin" ? store.contributions : [],
      transactions: store.transactions,
      expenses: store.expenses,
      balances: computeBalances(),
      settlements: store.settlements,
      server_info: { is_supabase: true, database_mode: "demo_sandbox", database_error: null, ai_vision_enabled: true },
    };
  }

  function addAudit(action, notes) {
    store.auditLogs.unshift({
      id: `demo_aud_${store.nextId++}`,
      actor_name: activeUser().name,
      action,
      timestamp: new Date().toISOString(),
      notes,
    });
  }

  function requireAdminRole() {
    if (activeUser().role !== "admin") {
      throw new Error("Administrator access required (switch role to Demo Admin in the top banner to test this action).");
    }
  }

  async function request(path, options = {}, apiBase = "/api/v1") {
    const method = (options.method || "GET").toUpperCase();
    const body = options.body ? JSON.parse(options.body) : {};
    const me = activeUser();

    if (path.endsWith("/bootstrap")) return buildBootstrap();
    if (path === "/groups/mine") return { groups: [store.group] };

    // Stateless Safar AI calculator uses real public backend engine without mutating DB
    if (path.endsWith("/ai/plan-trip") && method === "POST") {
      try {
        const res = await fetch(`${apiBase}/demo/plan-trip`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        });
        if (res.ok) return await res.json();
      } catch {
        // Offline fallback below
      }
      const days = Math.max(1, Number(body.days || 5));
      const travelers = Math.max(1, Number(body.travelers || 4));
      const est = days * travelers * 1950 + 12000;
      return {
        engine: "safar-sandbox-offline",
        origin_city: body.origin_city || "Bengaluru",
        destination: body.destination || "Goa Coastal Escape",
        trip_title: `Demo ${body.destination || "Goa"} Plan`,
        trip_start_date: body.start_date || "2027-04-15",
        trip_end_date: "2027-04-20",
        recommended_mode: "3AC Train / SUV",
        target_budget: Number(body.total_budget || 60000),
        estimated_total: est,
        per_person_cost: Math.round(est / travelers),
        verdict: `Sandbox Estimate: ₹${est.toLocaleString("en-IN")} total`,
        breakdown: { return_travel: 12000, local_transit: days * 1800, accommodation: days * 3200, food_and_dining: days * travelers * 750, activities_and_permits: days * travelers * 300, emergency_buffer: 3000 },
        stops: [
          { destination: body.destination || "North Goa", arrival_date: "2027-04-15", departure_date: "2027-04-18", transport: "Train / SUV", accommodation: "Coastal Stay", notes: "Sandbox generated stop 1" },
          { destination: "Scenic Return Loop", arrival_date: "2027-04-18", departure_date: "2027-04-20", transport: "Cab", accommodation: "Boutique Stay", notes: "Sandbox generated stop 2" },
        ],
        notes: "Generated inside Portfolio Demo Sandbox.",
        recommendations: [{ destination: "Gokarna & Hampi Trail", estimated_total: 42000, fit_label: "Within Budget" }],
      };
    }

    // Parse bill lines in Demo
    if (path.endsWith("/expenses/parse-bill") && method === "POST") {
      if (body.raw_text && body.raw_text.trim()) {
        const items = [];
        let tax = 0;
        for (const line of body.raw_text.split(/\r?\n/)) {
          const m = line.match(/(.+?)\s+(?:rs\.?|inr|₹)?\s*(\d[\d,]*)\s*$/i);
          if (!m) continue;
          const amt = Number(m[2].replace(/,/g, ""));
          if (/gst|tax|delivery|service/i.test(m[1])) tax += amt;
          else items.push({ name: m[1].trim(), amount: amt });
        }
        return { title: "Extracted Demo Bill", category: "Food & Dining", tax_amount: tax, items };
      }
      return {
        title: "Demo Scanned Cafe Bill",
        category: "Food & Dining",
        tax_amount: 85,
        items: [
          { name: "Loaded Nachos", amount: 340 },
          { name: "Margherita Pizza", amount: 460 },
          { name: "Cold Brew x2", amount: 320 },
        ],
      };
    }

    // Kitty collect / verify / submit / revert / disburse
    if (path.endsWith("/kitty/contributions/admin-collect") && method === "POST") {
      requireAdminRole();
      const row = store.contributions.find((c) => c.user_id === body.user_id && c.month_index === Number(body.month_index));
      if (!row) throw new Error("Contribution row not found.");
      if (row.status === "verified") throw new Error(`Month ${row.month_index} for ${row.member_name} is already verified.`);
      const amt = Number(body.amount || 2000);
      Object.assign(row, { status: "verified", amount_paid: amt, amount_due: amt, utr_reference: body.payment_mode || "DIRECT", rejection_reason: null });
      store.transactions.unshift({
        id: `demo_tx_${store.nextId++}`,
        transaction_type: "contribution_credit",
        amount: amt,
        description: `Month ${row.month_index} savings received from ${row.member_name} (${body.payment_mode || "UPI"})`,
        status: "active",
        reference_id: row.id,
        created_at: new Date().toISOString(),
      });
      addAudit("admin_direct_collection", `Recorded Rs ${amt} for ${row.member_name} Month ${row.month_index}`);
      return { message: `Demo: Recorded ₹${amt.toLocaleString("en-IN")} from ${row.member_name}.` };
    }

    const verifyMatch = path.match(/\/kitty\/contributions\/([^/]+)\/verify$/);
    if (verifyMatch && method === "PUT") {
      requireAdminRole();
      const row = store.contributions.find((c) => c.id === verifyMatch[1]);
      if (!row) throw new Error("Contribution not found.");
      if (row.status !== "verified") {
        row.status = "verified";
        row.amount_paid = row.amount_due;
        store.transactions.unshift({
          id: `demo_tx_${store.nextId++}`,
          transaction_type: "contribution_credit",
          amount: row.amount_due,
          description: `Month ${row.month_index} verified for ${row.member_name}`,
          status: "active",
          reference_id: row.id,
          created_at: new Date().toISOString(),
        });
        addAudit("verify_contribution", `Verified Month ${row.month_index} for ${row.member_name}`);
      }
      return { message: "Verified in demo sandbox." };
    }

    const submitMatch = path.match(/\/kitty\/contributions\/([^/]+)\/submit$/);
    if (submitMatch && method === "POST") {
      const row = store.contributions.find((c) => c.id === submitMatch[1]);
      if (!row) throw new Error("Contribution not found.");
      Object.assign(row, { status: "submitted", utr_reference: String(body.utr_reference || "DEMO_UTR").toUpperCase(), rejection_reason: null });
      addAudit("submit_contribution", `${me.name} submitted UTR ${row.utr_reference} for Month ${row.month_index}`);
      return { message: "UTR submitted in sandbox! Switch role to Admin to verify." };
    }

    const revertContribMatch = path.match(/\/kitty\/contributions\/([^/]+)\/revert$/);
    if (revertContribMatch && method === "POST") {
      requireAdminRole();
      const row = store.contributions.find((c) => c.id === revertContribMatch[1]);
      if (!row || row.status !== "verified") throw new Error("Only verified payments can be reverted.");
      const prevAmt = row.amount_paid || 2000;
      Object.assign(row, { status: "pending", amount_paid: 0, amount_due: 2000, utr_reference: null, notes: `Reverted: ${body.reason || "Error"}` });
      store.transactions.forEach((tx) => {
        if (tx.reference_id === row.id) tx.status = "reversed";
      });
      store.transactions.unshift({
        id: `demo_tx_${store.nextId++}`,
        transaction_type: "contribution_reversal",
        amount: prevAmt,
        description: `Reverted Month ${row.month_index} payment for ${row.member_name}`,
        status: "reversed",
        reference_id: row.id,
        created_at: new Date().toISOString(),
      });
      addAudit("revert_contribution", `Reverted Rs ${prevAmt} for ${row.member_name}`);
      return { message: `Reverted Month ${row.month_index} (₹${prevAmt}) in demo.` };
    }

    if (path.endsWith("/kitty/disbursements") && method === "POST") {
      requireAdminRole();
      const boot = buildBootstrap();
      const amt = Number(body.amount || 0);
      if (amt > boot.fund_summary.kitty_balance) {
        throw new Error(`Insufficient demo balance (₹${boot.fund_summary.kitty_balance}).`);
      }
      store.transactions.unshift({
        id: `demo_tx_${store.nextId++}`,
        transaction_type: "disbursement",
        amount: amt,
        category: body.category || "other",
        recipient_name: body.recipient || "Vendor",
        description: body.description || "Fund expense",
        status: "active",
        disbursement_date: body.disbursement_date,
        created_at: new Date().toISOString(),
      });
      addAudit("kitty_disbursement", `Disbursed Rs ${amt} to ${body.recipient}`);
      return { message: "Demo disbursement recorded." };
    }

    const revertDisbMatch = path.match(/\/kitty\/disbursements\/([^/]+)\/revert$/);
    if (revertDisbMatch && method === "POST") {
      requireAdminRole();
      const tx = store.transactions.find((t) => t.id === revertDisbMatch[1]);
      if (!tx) throw new Error("Disbursement not found.");
      tx.status = "reversed";
      addAudit("revert_disbursement", `Reverted Rs ${tx.amount} spending (${tx.description})`);
      return { message: `Reverted ₹${tx.amount} spending in demo.` };
    }

    if (path.endsWith("/kitty/reminders") && method === "POST") {
      requireAdminRole();
      return { message: "Demo Simulation: Automated reminders queued (0 real SMS sent in sandbox)." };
    }

    // Expenses & Settlements
    if (path.endsWith("/expenses") && method === "POST") {
      let splits = body.splits || [];
      if (body.split_type === "equal") {
        const parts = body.participant_user_ids || [];
        const base = Math.floor(body.amount / parts.length);
        const rem = body.amount % parts.length;
        splits = parts.map((uid, idx) => ({ user_id: uid, share_amount: base + (idx < rem ? 1 : 0) }));
      } else if (body.split_type === "percentage") {
        splits = (body.splits || []).map((s) => ({ user_id: s.user_id, share_amount: Math.round((body.amount * s.share_percentage) / 100) }));
      } else if (body.split_type === "itemized") {
        const parts = body.participant_user_ids || store.members.map((m) => m.id);
        const per = Object.fromEntries(parts.map((u) => [u, 0]));
        let sub = 0;
        for (const it of body.receipt_items || []) {
          const amt = Math.round(it.amount);
          sub += amt;
          const cons = it.shared_by || parts;
          const base = Math.floor(amt / cons.length);
          const rem = amt % cons.length;
          cons.forEach((uid, idx) => { per[uid] = (per[uid] || 0) + base + (idx < rem ? 1 : 0); });
        }
        const tax = Math.max(0, Math.round(body.tax_amount || 0));
        if (tax > 0 && sub > 0) {
          parts.forEach((u) => { per[u] += Math.round((tax * per[u]) / sub); });
        }
        const diff = (sub + tax) - Object.values(per).reduce((a, b) => a + b, 0);
        if (parts.length) per[parts[0]] += diff;
        splits = parts.map((u) => ({ user_id: u, share_amount: per[u] }));
      }
      store.expenses.unshift({
        id: `demo_exp_${store.nextId++}`,
        title: body.title,
        category: body.category || "Other",
        amount: Math.round(body.amount),
        paid_by_user_id: body.paid_by_user_id,
        split_type: body.split_type,
        participant_user_ids: body.participant_user_ids,
        receipt_items: body.receipt_items || [],
        receipt_image: body.receipt_image || null,
        splits,
        expense_date: body.expense_date,
        notes: body.notes || "",
        status: "active",
        created_by: me.id,
      });
      addAudit("create_expense", `Added demo expense ${body.title} (Rs ${body.amount})`);
      return { message: "Expense added in demo." };
    }

    const revExpMatch = path.match(/\/expenses\/([^/]+)\/reverse$/);
    if (revExpMatch && method === "POST") {
      const exp = store.expenses.find((x) => x.id === revExpMatch[1]);
      if (!exp) throw new Error("Expense not found.");
      exp.status = "reversed";
      addAudit("reverse_expense", `Reversed demo expense ${exp.title}`);
      return { message: "Expense reversed in demo." };
    }

    if (path.endsWith("/settlements") && method === "POST") {
      store.settlements.unshift({
        id: `demo_set_${store.nextId++}`,
        from_user_id: body.from_user_id,
        from_name: nameOf(body.from_user_id),
        to_user_id: body.to_user_id,
        to_name: nameOf(body.to_user_id),
        amount: Number(body.amount),
        status: "proposed",
        note: body.note || "Demo transfer",
        settlement_date: body.settlement_date,
        created_at: new Date().toISOString(),
      });
      addAudit("propose_settlement", `Proposed settlement Rs ${body.amount}`);
      return { message: "Settlement submitted in demo." };
    }

    const confSetMatch = path.match(/\/settlements\/([^/]+)\/confirm$/);
    if (confSetMatch && method === "PATCH") {
      const s = store.settlements.find((x) => x.id === confSetMatch[1]);
      if (s) s.status = "confirmed";
      addAudit("confirm_settlement", `Confirmed settlement Rs ${s?.amount || 0}`);
      return { message: "Confirmed in demo." };
    }

    const revSetMatch = path.match(/\/settlements\/([^/]+)\/revert$/);
    if (revSetMatch && method === "POST") {
      requireAdminRole();
      const s = store.settlements.find((x) => x.id === revSetMatch[1]);
      if (s) s.status = "reversed";
      addAudit("revert_settlement", `Reverted settlement Rs ${s?.amount || 0}`);
      return { message: `Reverted ₹${s?.amount || 0} settlement in demo.` };
    }

    // Trip Plan
    if (path.endsWith("/trip-plan")) {
      requireAdminRole();
      Object.assign(store.group, {
        trip_title: body.trip_title || store.group.trip_title,
        trip_start_date: body.trip_start_date,
        trip_end_date: body.trip_end_date,
        planned_trip_budget: Number(body.planned_trip_budget || store.group.planned_trip_budget),
        trip_notes: body.notes || "",
        trip_stops: body.stops || [],
      });
      addAudit("update_trip_plan", `Updated itinerary to ${store.group.trip_title}`);
      return store.group;
    }

    // Account, Phones, Audit, Notifications
    if (path.startsWith("/admin/audit-logs")) {
      return { audit_logs: store.auditLogs, count: store.auditLogs.length };
    }
    if (path === "/auth/phone" && method === "PUT") {
      const clean = String(body.phone || "").replace(/\D/g, "").slice(-10);
      me.phone = `+91${clean}`;
      return { message: `Demo phone saved (${me.phone})`, phone: me.phone };
    }
    const admPhoneMatch = path.match(/\/admin\/members\/([^/]+)\/phone$/);
    if (admPhoneMatch && method === "PUT") {
      requireAdminRole();
      const target = store.members.find((m) => m.id === admPhoneMatch[1]);
      const clean = String(body.phone || "").replace(/\D/g, "").slice(-10);
      if (target) target.phone = `+91${clean}`;
      return { message: "Updated in demo", phone: `+91${clean}` };
    }
    if (path === "/auth/change-password") {
      return { message: "Demo Sandbox: Password change UI verified (real passwords untouched)." };
    }
    if (path === "/notifications/status") {
      return { sms_enabled: false, provider: "demo-sandbox", gateway_ok: true, gateway_note: "Simulated TextBee Sandbox", recent_logs: [] };
    }
    if (path === "/notifications/test") {
      return { status: "simulated", simulated: true, message: "Demo Sandbox: Simulated TextBee test SMS (no real SMS sent)." };
    }

    throw new Error(`Unsupported demo endpoint: ${path}`);
  }

  window.EDITH_DEMO = {
    isActive: false,
    getUser: () => activeUser(),
    getGroupCode: () => store.group.group_code,
    getRole: () => store.activeRole,
    toggleRole() {
      store.activeRole = store.activeRole === "admin" ? "member" : "admin";
      return activeUser();
    },
    reset() {
      store = createInitialStore();
      return activeUser();
    },
    request,
  };
})();
