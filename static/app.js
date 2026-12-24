const state = {
  token: sessionStorage.getItem("northline_token"),
  user: null,
  seq: 0,
  password: "Northline#2026",
};

const STATUS = {
  DRAFT: "Draft",
  RETURNED: "Returned",
  IN_TRIAGE: "In triage",
  PENDING_APPROVAL: "Pending approval",
  IN_FULFILLMENT: "In fulfillment",
  EXCEPTION: "Exception",
  CLOSED: "Closed",
  REJECTED: "Rejected",
  CANCELLED: "Cancelled",
};
const CATEGORY = { ACCESS: "Access", FINANCE: "Finance", HR: "HR", IT: "IT" };
const ROLE = {
  REQUESTER: "Requester",
  AGENT: "Service desk",
  MANAGER: "Manager",
  FINANCE_APPROVER: "Finance controller",
  SECURITY_APPROVER: "Security",
  ADMIN: "CoE admin",
};
const SLA = {
  ON_TRACK: "On track",
  AT_RISK: "At risk",
  BREACHED: "Breached",
  MET: "Met SLA",
  PAUSED: "Paused",
  STOPPED: "Stopped",
  NONE: "No clock",
};
const REF_LABEL = {
  ACCESS: "Application or role",
  FINANCE: "Invoice or PO",
  HR: "Employee record",
  IT: "Asset or ticket",
};
const DECISIONS = {
  TRIAGE: [["ACCEPT", "Accept triage"], ["RETURN", "Return"]],
  APPROVAL: [["APPROVE", "Approve"], ["REJECT", "Reject"]],
  FULFILLMENT: [["COMPLETE", "Complete fulfillment"]],
  BOT: [["COMPLETE", "Bot succeeded"], ["FAIL", "Bot failed"]],
};

function h(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "class") node.className = value;
    else if (key === "style") node.setAttribute("style", value);
    else if (key.startsWith("on") && typeof value === "function") node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? "" : value);
  }
  for (const child of [].concat(children)) append(node, child);
  return node;
}

function append(node, child) {
  if (child === null || child === undefined || child === false) return;
  if (Array.isArray(child)) {
    child.forEach((item) => append(node, item));
    return;
  }
  node.append(child.nodeType ? child : document.createTextNode(String(child)));
}

function toast(message, bad = false) {
  const node = document.getElementById("toast");
  node.hidden = false;
  node.className = bad ? "toast bad" : "toast";
  node.textContent = message;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { node.hidden = true; }, 3200);
}

function loseSession() {
  state.token = null;
  state.user = null;
  sessionStorage.removeItem("northline_token");
}

async function api(path, opts = {}) {
  const headers = new Headers(opts.headers || {});
  if (state.token) headers.set("Authorization", "Bearer " + state.token);
  const init = { method: opts.method || "GET", headers };
  if (opts.json) {
    headers.set("Content-Type", "application/json");
    init.body = JSON.stringify(opts.json);
  } else if (opts.body) {
    init.body = opts.body;
  }
  const res = await fetch(path, init);
  if (res.status === 401 && !opts.allow401) {
    loseSession();
    if ((location.hash || "") !== "#/login") location.hash = "#/login";
    throw new Error("Sign in required");
  }
  const text = await res.text();
  let data = null;
  if (text) {
    try { data = JSON.parse(text); } catch { data = { detail: text }; }
  }
  if (!res.ok) {
    const detail = data && data.detail;
    throw new Error(typeof detail === "string" ? detail : "Request failed");
  }
  return data;
}

function money(value) {
  return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(Number(value || 0));
}

function fmt(value) {
  if (!value) return "—";
  return new Date(value).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

function dayLabel(value) {
  const [year, month, day] = value.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, day)).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

function pill(text, kind) {
  return h("span", { class: "pill " + kind }, text);
}

function statusPill(status) {
  return pill(STATUS[status] || status, "status-" + status);
}

function slaPill(stateName) {
  return pill(SLA[stateName] || stateName, "sla-" + stateName);
}

function navItems() {
  const role = state.user.role;
  const items = [["#/dashboard", "Command center"], ["#/requests", role === "REQUESTER" ? "My requests" : "Requests"]];
  if (role !== "REQUESTER") items.push(["#/tasks", role === "ADMIN" ? "Open work" : "My queue"]);
  items.push(["#/requests/new", "New request"], ["#/process", "Process model"], ["#/rules", "Decision rules"]);
  if (role === "AGENT" || role === "ADMIN") items.push(["#/bot", "Bot runner"], ["#/integrations", "Integrations"]);
  items.push(["#/directory", "Directory"]);
  if (role === "ADMIN") items.push(["#/audit", "Audit"]);
  return items;
}

function navActive(href) {
  const hash = location.hash || "#/dashboard";
  if (href === "#/requests") return hash === "#/requests" || /^#\/requests\/\d+$/.test(hash);
  return hash === href;
}

function shell(title, body) {
  return h("div", { class: "shell" }, [
    h("aside", { class: "nav" }, [
      h("div", { class: "brand" }, [
        h("div", { class: "mark" }, "N"),
        h("div", {}, [h("strong", {}, "NORTHLINE"), h("span", {}, "Sample tenant")]),
      ]),
      h("nav", { class: "nav-links" }, navItems().map(([href, label]) => h("a", { href, class: navActive(href) ? "active" : "" }, label))),
      h("div", { class: "user-chip" }, [
        h("strong", {}, state.user.name),
        h("span", {}, `${ROLE[state.user.role] || state.user.role} · ${state.user.department ? state.user.department.name : ""}`),
        h("div", { class: "actions" }, [
          h("button", { class: "btn ghost", style: "color:#efe6d8;border-color:#efe6d8", onclick: signOut }, "Sign out"),
        ]),
      ]),
    ]),
    h("div", { class: "main" }, [
      h("header", { class: "topbar" }, [
        h("h1", {}, title),
        h("a", { href: "/docs", class: "small" }, "API docs"),
      ]),
      h("div", { class: "content" }, body),
    ]),
  ]);
}

function signOut() {
  loseSession();
  location.hash = "#/login";
}

function requestTable(rows) {
  if (!rows.length) return h("p", { class: "empty" }, "No requests match this view.");
  return h("table", {}, [
    h("thead", {}, h("tr", {}, ["Reference", "Title", "Category", "Status", "SLA", "Requester"].map((label) => h("th", {}, label)))),
    h("tbody", {}, rows.map((row) => h("tr", {
      class: "clickable",
      onclick: () => { location.hash = "#/requests/" + row.id; },
    }, [
      h("td", { class: "mono" }, row.reference),
      h("td", {}, row.title),
      h("td", {}, CATEGORY[row.category] || row.category),
      h("td", {}, statusPill(row.status)),
      h("td", {}, slaPill(row.sla_state)),
      h("td", {}, row.requester ? row.requester.name : "—"),
    ]))),
  ]);
}

async function loginPage() {
  let people = [];
  try {
    const data = await api("/api/auth/personas", { allow401: true });
    people = data.people || [];
    state.password = data.password || state.password;
  } catch (err) {
    return h("div", { class: "login-panel" }, h("p", { class: "error" }, err.message));
  }
  const email = h("input", { id: "email", type: "email", autocomplete: "username" });
  const password = h("input", { id: "password", type: "password", autocomplete: "current-password", value: state.password });
  const error = h("p", { class: "error" });
  async function submit(event) {
    event.preventDefault();
    error.textContent = "";
    try {
      const data = await api("/api/auth/login", { method: "POST", json: { email: email.value, password: password.value }, allow401: true });
      state.token = data.token;
      state.user = data.user;
      sessionStorage.setItem("northline_token", data.token);
      location.hash = "#/dashboard";
    } catch (err) {
      error.textContent = err.message;
    }
  }
  async function enterAs(person) {
    email.value = person.email;
    password.value = state.password;
    await submit({ preventDefault() {} });
  }
  return h("div", { class: "login" }, [
    h("section", { class: "login-story" }, [
      h("div", {}, [
        h("div", { class: "brand" }, [h("div", { class: "mark" }, "N"), h("div", {}, [h("strong", {}, "NORTHLINE"), h("span", {}, "Enterprise workflow")])]),
        h("h1", {}, "One record for the whole case."),
        h("p", {}, "Service, finance, and access requests move through triage, published rules, approval, and fulfillment. Every handoff stays on the case."),
        h("ul", { class: "rules-list" }, [
          h("li", {}, [h("b", {}, "01"), h("span", {}, "The requester files one record. The desk does not retype it.")]),
          h("li", {}, [h("b", {}, "02"), h("span", {}, "Decision rules pick the route, the clock, and whether a bot finishes the work.")]),
          h("li", {}, [h("b", {}, "03"), h("span", {}, "A failed budget check or bot run stays visible. It does not disappear into email.")]),
        ]),
      ]),
      h("p", { class: "small" }, "Fictional tenant for demonstration. Sample password is filled in for each persona."),
    ]),
    h("section", { class: "login-panel" }, [
      h("h2", {}, "Sign in"),
      h("p", { class: "muted" }, "Choose a persona, or type an email."),
      h("div", { class: "persona-grid" }, people.map((person) => h("button", { class: "persona", type: "button", onclick: () => enterAs(person) }, [
        h("strong", {}, person.name),
        h("span", {}, `${ROLE[person.role] || person.role} · ${person.title}`),
      ]))),
      h("form", { onsubmit: submit }, [
        h("div", { class: "field" }, [h("label", { for: "email" }, "Email"), email]),
        h("div", { class: "field" }, [h("label", { for: "password" }, "Password"), password]),
        error,
        h("button", { class: "btn", type: "submit" }, "Enter the tenant"),
      ]),
    ]),
  ]);
}

function barChart(series) {
  const max = Math.max(1, ...series.map((item) => Math.max(item.opened, item.closed)));
  return h("div", { class: "bars" }, series.map((item) => h("div", { class: "bar-col" }, [
    h("div", { class: "bar-stack" }, [
      h("div", { class: "bar open", style: `height:${(item.opened / max) * 100}%`, title: `${item.opened} opened` }),
      h("div", { class: "bar", style: `height:${(item.closed / max) * 100}%`, title: `${item.closed} closed` }),
    ]),
    h("span", {}, dayLabel(item.date)),
  ])));
}

function categoryBars(counts) {
  const max = Math.max(1, ...Object.values(counts));
  return h("div", {}, Object.entries(counts).map(([key, value]) => h("div", { class: "hbar" }, [
    h("span", {}, CATEGORY[key] || key),
    h("i", { style: `width:${(value / max) * 100}%` }),
    h("span", {}, String(value)),
  ])));
}

async function pageDashboard() {
  const data = await api("/api/dashboard");
  const breach = data.oldest_breach
    ? h("div", { class: "banner bad" }, [
        h("strong", {}, "Oldest breach. "),
        h("a", { href: "#/requests/" + data.oldest_breach.id }, `${data.oldest_breach.reference} · ${data.oldest_breach.title}`),
        h("span", {}, ` · ${data.oldest_breach.hours_over} hours over`),
      ])
    : null;
  return shell("Command center", [
    breach,
    h("div", { class: "stats" }, [
      h("div", { class: "stat" }, [h("span", {}, "Open work"), h("b", {}, String(data.open_count))]),
      h("div", { class: "stat" }, [h("span", {}, "Breached"), h("b", {}, String(data.breached_count))]),
      h("div", { class: "stat" }, [h("span", {}, "At risk"), h("b", {}, String(data.at_risk_count))]),
      h("div", { class: "stat" }, [h("span", {}, "On-time close"), h("b", {}, data.on_time_rate == null ? "—" : data.on_time_rate + "%")]),
    ]),
    h("div", { class: "grid-2" }, [
      h("section", { class: "card" }, [
        h("h2", {}, "Last 14 days"),
        h("p", { class: "small" }, "Copper is opened. Pine is closed."),
        barChart(data.series),
        h("p", { class: "small" }, data.avg_cycle_hours == null ? "No closed cases yet." : `Average cycle time ${data.avg_cycle_hours} hours. ${data.my_task_count} tasks are waiting on you.`),
      ]),
      h("section", { class: "card" }, [
        h("h2", {}, "Volume by category"),
        categoryBars(data.by_category),
      ]),
    ]),
    h("div", { class: "grid-2", style: "margin-top:14px" }, [
      h("section", { class: "card" }, [h("h2", {}, "Recent records"), requestTable(data.recent)]),
      h("section", { class: "card" }, [
        h("h2", {}, "Waiting on you"),
        data.my_tasks.length ? data.my_tasks.map((task) => h("div", { class: "task-card" }, [
          h("a", { href: "#/requests/" + task.request.id }, `${task.request.reference} · ${task.request.title}`),
          h("div", { class: "small" }, `${task.label} · ${STATUS[task.request.status] || task.request.status}`),
        ])) : h("p", { class: "empty" }, "Nothing is waiting on you."),
      ]),
    ]),
  ]);
}

async function pageRequests() {
  const params = new URLSearchParams();
  const q = sessionStorage.getItem("nl_q") || "";
  const status = sessionStorage.getItem("nl_status") || "";
  const category = sessionStorage.getItem("nl_category") || "";
  if (q) params.set("q", q);
  if (status) params.set("status", status);
  if (category) params.set("category", category);
  const data = await api("/api/requests" + (params.toString() ? "?" + params.toString() : ""));
  const search = h("input", { value: q, placeholder: "Search title, reference, or ticket" });
  const statusSelect = h("select", {}, [h("option", { value: "" }, "All statuses"), ...Object.entries(STATUS).map(([value, label]) => h("option", { value, selected: value === status }, label))]);
  const categorySelect = h("select", {}, [h("option", { value: "" }, "All categories"), ...Object.entries(CATEGORY).map(([value, label]) => h("option", { value, selected: value === category }, label))]);
  statusSelect.value = status;
  categorySelect.value = category;
  function apply() {
    sessionStorage.setItem("nl_q", search.value);
    sessionStorage.setItem("nl_status", statusSelect.value);
    sessionStorage.setItem("nl_category", categorySelect.value);
    render();
  }
  return shell(state.user.role === "REQUESTER" ? "My requests" : "Requests", [
    h("div", { class: "filters" }, [
      search,
      statusSelect,
      categorySelect,
      h("button", { class: "btn", onclick: apply }, "Filter"),
    ]),
    h("section", { class: "card" }, requestTable(data.requests)),
  ]);
}

function formValues(form) {
  const category = form.category.value;
  return {
    title: form.title.value,
    description: form.description.value,
    category,
    priority: form.priority.value,
    amount: category === "FINANCE" ? form.amount.value : 0,
    risk_level: category === "ACCESS" ? form.risk.value : "",
    external_ref: form.external_ref.value,
    department_id: form.department ? form.department.value : state.user.department.id,
  };
}

async function refreshPreview(form, box) {
  try {
    const data = await api("/api/rules/simulate", { method: "POST", json: formValues(form) });
    box.replaceChildren(
      h("strong", {}, data.rule_name),
      h("p", {}, data.summary),
      h("p", { class: "small" }, data.explanation),
      h("p", { class: "small" }, data.assignees.map((item) => `${item.label}: ${item.who}`).join(" · ")),
    );
  } catch (err) {
    box.replaceChildren(h("p", { class: "error" }, err.message));
  }
}

async function pageNew(existing) {
  const directory = state.user.role === "ADMIN" ? await api("/api/directory") : null;
  const form = h("form", { class: "card" });
  const title = h("input", { name: "title", value: existing ? existing.request.title : "", required: true });
  const category = h("select", { name: "category" }, Object.entries(CATEGORY).map(([value, label]) => h("option", { value }, label)));
  const priority = h("select", { name: "priority" }, ["LOW", "MEDIUM", "HIGH", "CRITICAL"].map((value) => h("option", { value }, value)));
  const amount = h("input", { name: "amount", type: "number", min: "0", step: "0.01", value: existing ? existing.request.amount : "" });
  const risk = h("select", { name: "risk" }, ["LOW", "MEDIUM", "HIGH"].map((value) => h("option", { value }, value)));
  const external = h("input", { name: "external_ref", value: existing ? existing.request.external_ref : "" });
  const description = h("textarea", { name: "description" }, existing ? existing.request.description : "");
  if (existing) {
    category.value = existing.request.category;
    priority.value = existing.request.priority;
    risk.value = existing.request.risk_level || "LOW";
  }
  const department = state.user.role === "ADMIN"
    ? h("select", { name: "department" }, directory.departments.map((item) => h("option", { value: item.id }, item.name)))
    : null;
  if (department && existing) department.value = String(existing.request.department.id);
  const amountField = h("div", { class: "field" }, [h("label", {}, "Amount"), amount]);
  const riskField = h("div", { class: "field" }, [h("label", {}, "Risk"), risk]);
  const refLabel = h("label", {}, REF_LABEL[category.value] || "Reference");
  const preview = h("div", { class: "preview" }, "Route preview appears here.");
  const error = h("p", { class: "error" });
  function syncFields() {
    amountField.hidden = category.value !== "FINANCE";
    riskField.hidden = category.value !== "ACCESS";
    refLabel.textContent = REF_LABEL[category.value] || "Reference";
    refreshPreview(form, preview);
  }
  category.addEventListener("change", syncFields);
  priority.addEventListener("change", () => refreshPreview(form, preview));
  amount.addEventListener("change", () => refreshPreview(form, preview));
  risk.addEventListener("change", () => refreshPreview(form, preview));
  form.append(
    h("div", { class: "field" }, [h("label", {}, "Title"), title]),
    h("div", { class: "split" }, [
      h("div", { class: "field" }, [h("label", {}, "Category"), category]),
      h("div", { class: "field" }, [h("label", {}, "Priority"), priority]),
    ]),
    department ? h("div", { class: "field" }, [h("label", {}, "Department"), department]) : h("p", { class: "small" }, `Department: ${state.user.department.name}`),
    amountField,
    riskField,
    h("div", { class: "field" }, [refLabel, external]),
    h("div", { class: "field" }, [h("label", {}, "What needs to happen"), description]),
    preview,
    error,
    h("div", { class: "actions" }, [
      h("button", { class: "btn ghost", type: "button", onclick: () => save(false) }, "Save draft"),
      h("button", { class: "btn", type: "button", onclick: () => save(true) }, "Submit"),
    ]),
  );
  async function save(submit) {
    error.textContent = "";
    const payload = { ...formValues(form), submit };
    try {
      const data = existing
        ? await api("/api/requests/" + existing.request.id, { method: "PATCH", json: payload })
        : await api("/api/requests", { method: "POST", json: payload });
      location.hash = "#/requests/" + data.request.id;
    } catch (err) {
      error.textContent = err.message;
    }
  }
  syncFields();
  return shell(existing ? "Edit request" : "New request", form);
}

function rail(steps) {
  return h("div", { class: "rail" }, steps.map((step) => h("div", { class: "step " + step.state }, [
    h("strong", {}, step.label),
    h("div", { class: "small" }, step.state === "done" ? "Done" : step.state === "current" ? "Current" : step.state === "failed" ? "Stopped" : step.state === "skipped" ? "Skipped" : "Next"),
  ])));
}

async function downloadAttachment(id, name) {
  const res = await fetch("/api/attachments/" + id, { headers: { Authorization: "Bearer " + state.token } });
  if (!res.ok) {
    toast("Could not download that file", true);
    return;
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const link = h("a", { href: url, download: name });
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

function decisionPanel(dossier, reload) {
  const box = h("section", { class: "card" }, [h("h2", {}, "Your move")]);
  const note = h("textarea", { placeholder: "Comment" });
  const error = h("p", { class: "error" });
  box.append(note, error);
  async function run(fn) {
    error.textContent = "";
    try {
      await fn();
      await reload();
    } catch (err) {
      error.textContent = err.message;
    }
  }
  for (const task of dossier.actions.my_tasks) {
    box.append(h("p", {}, task.label));
    const buttons = (DECISIONS[task.task_type] || []).map(([decision, label]) => h("button", {
      class: decision === "REJECT" || decision === "RETURN" || decision === "FAIL" ? "btn danger" : "btn",
      onclick: () => run(() => api("/api/tasks/" + task.id + "/complete", { method: "POST", json: { decision, comment: note.value } })),
    }, label));
    box.append(h("div", { class: "actions" }, buttons));
  }
  if (dossier.actions.can_recover) {
    box.append(h("div", { class: "actions" }, [
      h("button", { class: "btn", onclick: () => run(() => api("/api/requests/" + dossier.request.id + "/recover", { method: "POST", json: { mode: "retry", comment: note.value } })) }, "Retry bot"),
      h("button", { class: "btn ghost", onclick: () => run(() => api("/api/requests/" + dossier.request.id + "/recover", { method: "POST", json: { mode: "manual", comment: note.value } })) }, "Close by hand"),
    ]));
  }
  if (!dossier.actions.my_tasks.length && !dossier.actions.can_recover) {
    box.append(h("p", { class: "empty" }, "This case is not waiting on you."));
  }
  return box;
}

async function pageCase(id) {
  const dossier = await api("/api/requests/" + id);
  if (dossier.actions.can_edit && (dossier.request.status === "DRAFT" || dossier.request.status === "RETURNED")) {
    return pageNew(dossier);
  }
  const request = dossier.request;
  const reload = () => render();
  const comment = h("textarea", { placeholder: "Add a note to the record" });
  const file = h("input", { type: "file" });
  const banner = request.integration_warning
    ? h("div", { class: "banner" }, request.integration_warning)
    : request.status === "CLOSED"
      ? h("div", { class: "banner " + (request.sla_state === "MET" ? "good" : "bad") }, request.sla_state === "MET" ? "Closed inside the SLA." : "Closed after the SLA.")
      : request.status === "EXCEPTION"
        ? h("div", { class: "banner bad" }, "The bot failed. Retry it, or close the case by hand with a note.")
        : null;
  return shell(request.reference, [
    h("div", { class: "row", style: "margin-bottom:10px" }, [
      h("a", { href: "#/requests" }, "Back to requests"),
      statusPill(request.status),
      slaPill(request.sla_state),
      pill(request.priority, ""),
    ]),
    h("h2", { style: "font-family:Palatino,Georgia,serif;margin:0 0 6px" }, request.title),
    h("p", { class: "muted" }, request.waiting_on || "No open task."),
    banner,
    rail(dossier.rail),
    h("div", { class: "case-grid" }, [
      h("section", { class: "card" }, [
        h("h2", {}, "Record"),
        h("dl", { class: "kv" }, [
          h("dt", {}, "Category"), h("dd", {}, CATEGORY[request.category]),
          h("dt", {}, "Department"), h("dd", {}, request.department ? `${request.department.name} · ${request.department.cost_center}` : "—"),
          h("dt", {}, "Requester"), h("dd", {}, request.requester ? request.requester.name : "—"),
          h("dt", {}, "Reference"), h("dd", {}, request.external_ref || "—"),
          h("dt", {}, "Amount"), h("dd", {}, request.category === "FINANCE" ? money(request.amount) : "—"),
          h("dt", {}, "Risk"), h("dd", {}, request.risk_level || "—"),
          h("dt", {}, "Rule"), h("dd", {}, request.matched_rule_name || "—"),
          h("dt", {}, "SLA due"), h("dd", {}, fmt(request.sla_due_at)),
        ]),
        h("p", {}, request.description),
        h("p", { class: "small" }, dossier.rule_explanation || ""),
        h("div", { class: "actions" }, [
          dossier.actions.can_escalate ? h("button", { class: "btn ghost", onclick: async () => {
            try {
              await api("/api/requests/" + id + "/escalate", { method: "POST", json: { comment: comment.value } });
              toast("Escalated");
              render();
            } catch (err) { toast(err.message, true); }
          } }, "Escalate") : null,
          dossier.actions.can_cancel ? h("button", { class: "btn danger", onclick: async () => {
            try {
              await api("/api/requests/" + id + "/cancel", { method: "POST", json: { comment: comment.value } });
              toast("Cancelled");
              render();
            } catch (err) { toast(err.message, true); }
          } }, "Cancel") : null,
        ]),
      ]),
      decisionPanel(dossier, reload),
    ]),
    h("div", { class: "split", style: "margin-top:14px" }, [
      h("section", { class: "card" }, [
        h("h2", {}, "Tasks"),
        dossier.tasks.length ? dossier.tasks.map((task) => h("div", { class: "task-card" }, [
          h("strong", {}, task.label),
          h("div", { class: "small" }, `${task.status}${task.decision ? " · " + task.decision : ""} · ${task.assignee ? task.assignee.name : (task.assignee_role || "")}`),
          task.comment ? h("p", { class: "quote" }, task.comment) : null,
        ])) : h("p", { class: "empty" }, "No tasks yet."),
      ]),
      h("section", { class: "card" }, [
        h("h2", {}, "Timeline"),
        h("ul", { class: "timeline" }, dossier.events.map((event) => h("li", {}, [
          h("strong", {}, event.summary),
          h("div", { class: "small" }, fmt(event.created_at)),
          event.comment ? h("p", { class: "quote" }, event.comment) : null,
        ]))),
        h("div", { class: "field", style: "margin-top:12px" }, [comment]),
        h("button", { class: "btn ghost", onclick: async () => {
          try {
            await api("/api/requests/" + id + "/comment", { method: "POST", json: { comment: comment.value } });
            render();
          } catch (err) { toast(err.message, true); }
        } }, "Add comment"),
      ]),
    ]),
    h("div", { class: "split", style: "margin-top:14px" }, [
      h("section", { class: "card" }, [
        h("h2", {}, "Attachments"),
        dossier.attachments.length ? dossier.attachments.map((item) => h("div", { class: "task-card" }, [
          h("button", { class: "btn ghost", onclick: () => downloadAttachment(item.id, item.filename) }, item.filename),
          h("div", { class: "small" }, `${item.size} bytes · ${fmt(item.created_at)}`),
        ])) : h("p", { class: "empty" }, "No files on this record."),
        h("div", { class: "actions" }, [
          file,
          h("button", { class: "btn", onclick: async () => {
            if (!file.files[0]) return toast("Choose a file first", true);
            const body = new FormData();
            body.append("file", file.files[0]);
            try {
              await api("/api/requests/" + id + "/attachments", { method: "POST", body });
              render();
            } catch (err) { toast(err.message, true); }
          } }, "Attach"),
        ]),
      ]),
      h("section", { class: "card" }, [
        h("h2", {}, "Integrations"),
        dossier.integrations.length ? dossier.integrations.map((item) => h("div", { class: "task-card" }, [
          h("strong", {}, `${item.system} · ${item.status_code}`),
          h("div", { class: "small" }, `${item.direction} ${item.endpoint} · ${item.success ? "ok" : "exception"} · ${fmt(item.created_at)}`),
        ])) : h("p", { class: "empty" }, "No integration calls yet."),
      ]),
    ]),
  ]);
}

async function pageTasks() {
  const data = await api("/api/tasks");
  return shell(state.user.role === "ADMIN" ? "Open work" : "My queue", h("section", { class: "card" }, data.tasks.length ? data.tasks.map((task) => h("div", { class: "task-card" }, [
    h("a", { href: "#/requests/" + task.request.id }, `${task.request.reference} · ${task.request.title}`),
    h("div", { class: "row" }, [statusPill(task.request.status), slaPill(task.request.sla_state), h("span", { class: "small" }, task.label)]),
  ])) : h("p", { class: "empty" }, "Nothing is waiting on you.")));
}

async function pageProcess() {
  const data = await api("/api/dashboard");
  const stages = [
    ["Submitted", "The requester files the record. Directory and budget checks run here."],
    ["Triage", "The service desk accepts the case or sends it back with a reason."],
    ["Approval", "The matched rule opens one step, a sequence, or two steps in parallel."],
    ["Fulfillment", "The service desk finishes the work, or UiPath does after approval."],
    ["Closed", "The record keeps the timeline, the SLA result, and the integration log."],
  ];
  return shell("Process model", [
    h("section", { class: "card" }, [
      h("h2", {}, "Happy path"),
      h("div", { class: "rail" }, stages.map(([label]) => h("div", { class: "step current" }, h("strong", {}, label)))),
      stages.map(([label, copy]) => h("p", {}, [h("strong", {}, label + ". "), copy])),
    ]),
    h("div", { class: "split", style: "margin-top:14px" }, [
      h("section", { class: "card" }, [
        h("h2", {}, "Side paths"),
        h("p", {}, "Return sends the record back to the requester. The SLA clock pauses."),
        h("p", {}, "Reject stops the case and cancels any sibling approval that is still open."),
        h("p", {}, "A bot failure opens an exception. The desk can retry the bot or close the case by hand."),
        h("p", {}, "Escalate raises the priority. If the clock has already breached, it is reset by 8 hours."),
      ]),
      h("section", { class: "card" }, [
        h("h2", {}, "Where cases sit now"),
        Object.entries(data.by_status).map(([status, count]) => h("div", { class: "hbar" }, [
          h("span", {}, STATUS[status] || status),
          h("i", { style: `width:${Math.min(100, count * 12)}%` }),
          h("span", {}, String(count)),
        ])),
      ]),
    ]),
  ]);
}

function ruleForm(rule, onSaved) {
  const name = h("input", { value: rule ? rule.name : "" });
  const description = h("textarea", {}, rule ? rule.description : "");
  const sort = h("input", { type: "number", value: rule ? rule.sort_order : 100 });
  const sla = h("input", { type: "number", value: rule ? rule.sla_hours : 24 });
  const category = h("select", {}, [h("option", { value: "" }, "Any category"), ...Object.entries(CATEGORY).map(([value, label]) => h("option", { value }, label))]);
  const priority = h("select", {}, [h("option", { value: "" }, "Any priority"), ...["LOW", "MEDIUM", "HIGH", "CRITICAL"].map((value) => h("option", { value }, value))]);
  const risk = h("select", {}, [h("option", { value: "" }, "Any risk"), ...["LOW", "MEDIUM", "HIGH"].map((value) => h("option", { value }, value))]);
  const minAmount = h("input", { type: "number", value: rule && rule.conditions.min_amount != null ? rule.conditions.min_amount : "" });
  const mode = h("select", {}, [h("option", { value: "sequential" }, "Sequential"), h("option", { value: "parallel" }, "Parallel")]);
  const step1 = h("select", {}, [["MANAGER", "Department manager"], ["FINANCE_APPROVER", "Finance controller"], ["SECURITY_APPROVER", "Security"]].map(([value, label]) => h("option", { value }, label)));
  const step2 = h("select", {}, [h("option", { value: "" }, "No second step"), ["MANAGER", "Department manager"], ["FINANCE_APPROVER", "Finance controller"], ["SECURITY_APPROVER", "Security"]].map((item) => Array.isArray(item) ? h("option", { value: item[0] }, item[1]) : item));
  const fulfillment = h("select", {}, [h("option", { value: "agent" }, "Service desk"), h("option", { value: "bot" }, "UiPath bot")]);
  const active = h("input", { type: "checkbox" });
  active.checked = rule ? rule.active : true;
  if (rule) {
    category.value = rule.conditions.category || "";
    priority.value = (rule.conditions.priority && rule.conditions.priority[0]) || "";
    risk.value = (rule.conditions.risk && rule.conditions.risk[0]) || "";
    mode.value = rule.route.mode;
    step1.value = rule.route.steps[0].role;
    if (rule.route.steps[1]) step2.value = rule.route.steps[1].role;
    fulfillment.value = rule.route.fulfillment;
  }
  const error = h("p", { class: "error" });
  const labels = { MANAGER: "Department manager", FINANCE_APPROVER: "Finance controller", SECURITY_APPROVER: "Security review" };
  return h("form", { class: "card", onsubmit: async (event) => {
    event.preventDefault();
    const conditions = {};
    if (category.value) conditions.category = category.value;
    if (priority.value) conditions.priority = [priority.value];
    if (risk.value) conditions.risk = [risk.value];
    if (minAmount.value !== "") conditions.min_amount = Number(minAmount.value);
    const steps = [{ role: step1.value, label: labels[step1.value] }];
    if (step2.value) steps.push({ role: step2.value, label: labels[step2.value] });
    const payload = {
      name: name.value,
      description: description.value,
      sort_order: Number(sort.value),
      sla_hours: Number(sla.value),
      active: active.checked,
      conditions,
      route: { mode: mode.value, steps, fulfillment: fulfillment.value },
    };
    try {
      if (rule) await api("/api/rules/" + rule.id, { method: "PUT", json: payload });
      else await api("/api/rules", { method: "POST", json: payload });
      toast("Rule saved");
      onSaved();
    } catch (err) {
      error.textContent = err.message;
    }
  } }, [
    h("h2", {}, rule ? "Edit rule" : "New rule"),
    h("div", { class: "field" }, [h("label", {}, "Name"), name]),
    h("div", { class: "field" }, [h("label", {}, "Description"), description]),
    h("div", { class: "split" }, [
      h("div", { class: "field" }, [h("label", {}, "Order"), sort]),
      h("div", { class: "field" }, [h("label", {}, "SLA hours"), sla]),
    ]),
    h("div", { class: "split" }, [
      h("div", { class: "field" }, [h("label", {}, "Category"), category]),
      h("div", { class: "field" }, [h("label", {}, "Priority"), priority]),
    ]),
    h("div", { class: "split" }, [
      h("div", { class: "field" }, [h("label", {}, "Risk"), risk]),
      h("div", { class: "field" }, [h("label", {}, "Minimum amount"), minAmount]),
    ]),
    h("div", { class: "split" }, [
      h("div", { class: "field" }, [h("label", {}, "Mode"), mode]),
      h("div", { class: "field" }, [h("label", {}, "Fulfillment"), fulfillment]),
    ]),
    h("div", { class: "split" }, [
      h("div", { class: "field" }, [h("label", {}, "First step"), step1]),
      h("div", { class: "field" }, [h("label", {}, "Second step"), step2]),
    ]),
    h("label", {}, [active, " Active"]),
    error,
    h("div", { class: "actions" }, h("button", { class: "btn", type: "submit" }, "Save rule")),
  ]);
}

async function pageRules() {
  const data = await api("/api/rules");
  const category = h("select", {}, Object.entries(CATEGORY).map(([value, label]) => h("option", { value }, label)));
  const priority = h("select", {}, ["LOW", "MEDIUM", "HIGH", "CRITICAL"].map((value) => h("option", { value }, value)));
  const amount = h("input", { type: "number", value: "8200" });
  const risk = h("select", {}, ["LOW", "MEDIUM", "HIGH"].map((value) => h("option", { value }, value)));
  const result = h("div", { class: "preview" }, "Run a sample to see which rule wins.");
  async function simulate() {
    try {
      const answer = await api("/api/rules/simulate", {
        method: "POST",
        json: {
          category: category.value,
          priority: priority.value,
          amount: amount.value,
          risk_level: risk.value,
          department_id: state.user.department.id,
        },
      });
      result.replaceChildren(h("strong", {}, answer.rule_name), h("p", {}, answer.summary), h("p", { class: "small" }, answer.explanation));
    } catch (err) {
      result.replaceChildren(h("p", { class: "error" }, err.message));
    }
  }
  const list = h("section", { class: "card" }, [
    h("h2", {}, "Published rules"),
    ...data.rules.map((rule) => h("article", { class: "rule" }, [
      h("div", { class: "row" }, [
        h("strong", {}, `${rule.sort_order}. ${rule.name}`),
        pill(rule.active ? "Active" : "Off", rule.active ? "sla-ON_TRACK" : "sla-STOPPED"),
      ]),
      h("p", { class: "small" }, rule.description),
      h("p", {}, rule.explanation),
      h("p", { class: "small" }, `${rule.sla_hours} hour SLA · ${rule.route.mode} · ${rule.route.fulfillment === "bot" ? "bot" : "service desk"}`),
    ])),
  ]);
  const side = [
    h("section", { class: "card" }, [
      h("h2", {}, "Simulate"),
      h("div", { class: "field" }, [h("label", {}, "Category"), category]),
      h("div", { class: "field" }, [h("label", {}, "Priority"), priority]),
      h("div", { class: "field" }, [h("label", {}, "Amount"), amount]),
      h("div", { class: "field" }, [h("label", {}, "Risk"), risk]),
      h("button", { class: "btn", onclick: simulate }, "See the route"),
      result,
    ]),
  ];
  if (state.user.role === "ADMIN") side.push(ruleForm(null, () => render()));
  return shell("Decision rules", h("div", { class: "case-grid" }, [list, h("div", {}, side)]));
}

async function pageBot() {
  const data = await api("/api/tasks");
  const bots = data.tasks.filter((task) => task.task_type === "BOT");
  const note = h("textarea", { placeholder: "What the bot found" });
  return shell("Bot runner", h("section", { class: "card" }, [
    h("p", { class: "muted" }, "This console stands in for the UiPath job. External callers use the integration key on the callback endpoint."),
    note,
    bots.length ? bots.map((task) => h("div", { class: "task-card" }, [
      h("a", { href: "#/requests/" + task.request.id }, `${task.request.reference} · ${task.request.title}`),
      h("div", { class: "actions" }, [
        h("button", { class: "btn", onclick: () => runBot(task.id, "success", note.value || "Bot completed the fulfillment checks.") }, "Run success"),
        h("button", { class: "btn danger", onclick: () => runBot(task.id, "failed", note.value) }, "Run failure"),
      ]),
    ])) : h("p", { class: "empty" }, "No bot jobs are queued."),
  ]));
}

async function runBot(taskId, outcome, detail) {
  try {
    await api("/api/integrations/uipath/callback", { method: "POST", json: { task_id: taskId, outcome, detail } });
    toast(outcome === "success" ? "Bot closed the case" : "Bot failure recorded");
    render();
  } catch (err) {
    toast(err.message, true);
  }
}

async function pageDirectory() {
  const data = await api("/api/directory");
  return shell("Directory", h("div", { class: "dept-grid" }, data.departments.map((dept) => {
    const used = dept.quarterly_budget ? Math.min(100, (dept.committed_spend / dept.quarterly_budget) * 100) : 0;
    return h("section", { class: "card" }, [
      h("h2", {}, dept.name),
      h("p", { class: "small" }, `${dept.cost_center} · Manager ${dept.manager ? dept.manager.name : "unassigned"}`),
      h("p", {}, `${money(dept.committed_spend)} committed of ${money(dept.quarterly_budget)} · ${money(dept.remaining)} left`),
      h("div", { class: "meter" }, h("span", { style: `width:${used}%` })),
      h("ul", { class: "people" }, dept.people.map((person) => h("li", {}, `${person.name} · ${person.title}`))),
    ]);
  })));
}

async function pageIntegrations() {
  const data = await api("/api/integrations");
  return shell("Integrations", h("section", { class: "card" }, [
    h("table", {}, [
      h("thead", {}, h("tr", {}, ["When", "System", "Call", "Result"].map((label) => h("th", {}, label)))),
      h("tbody", {}, data.integrations.map((item) => h("tr", {}, [
        h("td", {}, fmt(item.created_at)),
        h("td", {}, item.system),
        h("td", { class: "mono" }, item.endpoint),
        h("td", {}, item.success ? String(item.status_code) : `${item.status_code} exception`),
      ]))),
    ]),
  ]));
}

async function pageAudit() {
  const data = await api("/api/audit");
  return shell("Audit", h("section", { class: "card" }, [
    h("table", {}, [
      h("thead", {}, h("tr", {}, ["When", "Actor", "Action", "Detail"].map((label) => h("th", {}, label)))),
      h("tbody", {}, data.audit.map((item) => h("tr", {}, [
        h("td", {}, fmt(item.created_at)),
        h("td", {}, item.actor ? item.actor.name : "System"),
        h("td", {}, item.action),
        h("td", {}, item.detail),
      ]))),
    ]),
  ]));
}

async function render() {
  const token = ++state.seq;
  const app = document.getElementById("app");
  const hash = location.hash || "";
  if (!state.user && hash !== "#/login") {
    location.hash = "#/login";
    return;
  }
  if (state.user && (hash === "#/login" || hash === "" || hash === "#")) {
    location.hash = "#/dashboard";
    return;
  }
  try {
    let node;
    if (hash === "#/login") node = await loginPage();
    else if (hash === "#/dashboard") node = await pageDashboard();
    else if (hash === "#/requests") node = await pageRequests();
    else if (hash === "#/requests/new") node = await pageNew(null);
    else if (/^#\/requests\/\d+$/.test(hash)) node = await pageCase(hash.split("/").pop());
    else if (hash === "#/tasks") node = await pageTasks();
    else if (hash === "#/process") node = await pageProcess();
    else if (hash === "#/rules") node = await pageRules();
    else if (hash === "#/bot") node = await pageBot();
    else if (hash === "#/directory") node = await pageDirectory();
    else if (hash === "#/integrations") node = await pageIntegrations();
    else if (hash === "#/audit") node = await pageAudit();
    else node = shell("Not found", h("section", { class: "card" }, "That page is not in this tenant."));
    if (token !== state.seq) return;
    app.replaceChildren(node);
    document.title = hash === "#/login" ? "Northline" : "Northline · " + (hash.replace("#/", "") || "home");
  } catch (err) {
    if (token !== state.seq) return;
    if (!state.user) {
      app.replaceChildren(await loginPage());
      return;
    }
    app.replaceChildren(shell("Could not load", h("section", { class: "card" }, h("p", { class: "error" }, err.message))));
  }
}

async function boot() {
  if (state.token) {
    try {
      state.user = await api("/api/me", { allow401: true });
    } catch {
      loseSession();
    }
  }
  window.addEventListener("hashchange", () => { render(); });
  render();
}

boot();
