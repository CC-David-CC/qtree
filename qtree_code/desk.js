"use strict";
const $ = (id) => document.getElementById(id);
const token = location.hash.slice(1) || sessionStorage.getItem("session");
if (location.hash) {
  sessionStorage.setItem("session", token);
  history.replaceState(null, "", location.pathname);
}
const paths = {
  projects:
    "M2 6a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2zM2 10h20",
  basic: "M3 4h18v16H3zM3 9h18M10 9v11",
  fleet: "M4 3h6v7H3V3h1M14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
  jobs: "M9 5h12M9 12h12M9 19h12M3 5l1 1 2-3M3 12l1 1 2-3M3 19l1 1 2-3",
  move: "M4 7h16l-4-4m4 4-4 4M20 17H4l4 4m-4-4 4-4",
  code: "M7 7l-5 5 5 5M17 7l5 5-5 5M14 4l-4 16",
  branch:
    "M6 8v8M6 16c0-6 12-1 12-8M6 8a3 3 0 1 0 0-6 3 3 0 1 0 0 6M6 22a3 3 0 1 0 0-6 3 3 0 1 0 0 6M18 8a3 3 0 1 0 0-6 3 3 0 1 0 0 6",
  cpu: "M5 5h14v14H5zM9 9h6v6H9zM9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M2 15h3M19 9h3M19 15h3",
  server: "M3 4h18v6H3zM3 14h18v6H3zM7 7h.1M7 17h.1",
  computer: "M3 4h18v13H3zM12 17v3M8 21h8",
  pulse: "M2 12h5l3-8 4 16 3-8h5",
  play: "M6 4l13 8-13 8z",
  pause: "M8 5v14M16 5v14",
  refresh: "M20 9a8 8 0 1 0 0 7m0-13v6h-6",
  x: "M6 6l12 12M18 6 6 18",
  plus: "M5 12h14M12 5v14",
  term: "M3 4h18v16H3zM7 8l4 4-4 4M13 16h4",
  info: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 11v5M12 7.5v.2",
  guide: "M12 6Q6 3 2 5v14q5-2 10 1 5-3 10-1V5Q18 3 12 6v14",
  arrow: "M9 6l6 6-6 6",
  disk: "M3 13l3-9h12l3 9v6H3zM3 13h18M7 16h.1",
};
const icon = (k) =>
  `<svg class="i" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[k]}"/></svg>`;
const esc = (v) =>
  String(v ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const btn = (name, action, id = "", cl = "", tip = "", disabled = false) =>
  `<button type="button" class="${cl}" data-act="${action}" data-id="${esc(id)}" ${tip ? 'data-tip="' + esc(tip) + '"' : ""} ${disabled ? "disabled" : ""}>${name}</button>`;
const hint = (t) =>
  `<button type="button" class="hint" data-tip="${esc(t)}" aria-label="${esc(t)}">${icon("info")}</button>`;
const opt = (v, name = v, yes = false) =>
  `<option value="${esc(v)}" ${yes ? "selected" : ""}>${esc(name)}</option>`;
const chip = (value, style = "") =>
  `<span class="pill ${style || (["completed", "verified", "responding", "online", "installed", "passed", "evidence_checked"].includes(value) ? "good" : ["active", "running", "queued", "settling"].includes(value) ? "active" : ["failed", "rejected", "unavailable", "offline", "blocked", "error"].includes(value) ? "bad" : ["preview", "paused", "waiting", "inconclusive"].includes(value) ? "pending" : "")}"><i class="dot"></i>${esc(value)}</span>`;
const badge = (k, cl = "") => `<span class="badgeicon ${cl}">${icon(k)}</span>`;
const head = (name, desc = "", a = "") =>
  `<div class="sectionhead"><div><h2>${name}</h2>${desc ? "<p>" + desc + "</p>" : ""}</div>${a}</div>`;
const empty = (title, desc = "", k = "jobs") =>
  `<div class="empty">${badge(k)}<strong>${esc(title)}</strong>${esc(desc)}</div>`;
const dl = (items) =>
  `<dl class="details">${Object.entries(items)
    .filter(([, v]) => v !== undefined && v !== null)
    .map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`)
    .join("")}</dl>`;
const raw = (label, data, open = false) =>
  data && Object.keys(data).length
    ? `<details ${open ? "open" : ""}><summary>${esc(label)}</summary><pre>${esc(JSON.stringify(data, null, 2))}</pre></details>`
    : "";
const table = (cols, body) =>
  `<div class="tablewrap"><table><thead><tr>${cols.map((x) => "<th>" + x + "</th>").join("")}</tr></thead><tbody>${body}</tbody></table></div>`;
const num = (v) => Number(v || 0).toLocaleString();
const clock = (t) =>
  new Date(t * 1000).toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
const amount = (n) =>
  n >= 1073741824
    ? (n / 1073741824).toFixed(n < 10737418240 ? 1 : 0) + " GiB"
    : Math.round(n / 1048576) + " MiB";
const spend = (r) => num(r.charged) + " CC";
const tabs = {
  projects: [
    "Projects",
    "Projects",
    "Create a folder or pick up where you left off on this computer.",
  ],
  basic: [
    "Overview",
    "Overview",
    "Edit files in this folder. Run tests when you’re ready.",
  ],
  fleet: [
    "Fleet",
    "Fleet overview",
    "App servers, active sessions and available compute across your network.",
  ],
  jobs: [
    "Jobs",
    "Project jobs",
    "Review exact edits, track checks and open tested results.",
  ],
  move: [
    "Placement",
    "Job placement",
    "Move a tested workspace, its dedicated session, or both. Keep one run ID.",
  ],
  code: [
    "Source",
    "Source explorer",
    "Inspect registered project files and relationships at a pinned revision.",
  ],
  guide: [
    "Interface guide",
    "How the pieces fit",
    "Choose a control surface and see what each one can change.",
  ],
};
let state = {},
  project = "",
  page = "fleet",
  generation = 0,
  live = true,
  dragging = false,
  hosts = [],
  jobs = [],
  workers = [],
  gauges = {},
  current = null,
  toastTimer,
  pending = false,
  latest = 0;
let computeError = "",
  sourceRid = "",
  formHandler = null,
  info = null,
  filter = "";
const human = () => !state.agent;
const disconnected = new Error(
  "This window lost contact with Desk. Start Desk again and use the new window. Keep the launch terminal open. Check Jobs before submitting again.",
);
async function api(op, extra = {}) {
  const options = {
    method: "POST",
    headers: {
      Authorization: "Bearer " + token,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ op, ...(project ? { project } : {}), ...extra }),
  };
  let resp, data;
  try {
    resp = await fetch("/api", options);
    data = await resp.json();
  } catch (e) {
    if (!(e instanceof TypeError)) throw e;
    $("connection").textContent = disconnected.message;
    $("connection").hidden = false;
    $("stamp").textContent = "Disconnected";
    throw disconnected;
  }
  if (!$("connection").hidden) {
    $("connection").hidden = true;
    stamp();
  }
  if (!resp.ok) throw new Error(data.error || "Request failed");
  return data;
}
function toast(text) {
  clearTimeout(toastTimer);
  $("toast").hidden = false;
  $("toast").textContent = text;
  toastTimer = setTimeout(() => ($("toast").hidden = true), 5200);
}
function error(e) {
  const msg = e.message || String(e);
  if ($("modal").open) {
    $("issue").textContent = msg;
    $("issue").scrollIntoView({ block: "nearest" });
  } else if (e === disconnected) {
    $("connection").scrollIntoView({ block: "nearest" });
  } else toast(msg);
}
function dialog(title, body, actions, fn = null) {
  formHandler = fn;
  $("modal-title").textContent = title;
  $("fields").innerHTML = '<div class="stack">' + body + "</div>";
  $("issue").textContent = "";
  $("actions").innerHTML = actions || btn("Done", "close");
  if (!$("modal").open) $("modal").showModal();
  $("modal").scrollTop = 0;
}
function closeModal() {
  $("modal").close();
  current = null;
  formHandler = null;
}
function stamp() {
  if (!$("connection").hidden) return;
  $("stamp").innerHTML =
    `<i class="dot ${live ? "live" : ""}"></i>${live ? "Updated " + clock(Date.now() / 1000) : "Updates paused"}`;
}
function meter(r, label = "RAM") {
  if (!r?.total) return "—";
  const pct = Math.round((100 * (r.total - r.free)) / r.total);
  return `<div class="resources" tabindex="0" data-tip="${esc(label)} · ${pct}% used · ${amount(r.free)} available of ${amount(r.total)}"><span class="${pct >= 95 ? "warntext" : ""}">${amount(r.free)} free</span><progress class="${pct >= 95 ? "crit" : pct >= 84 ? "warn" : ""}" value="${pct}" max="100" aria-label="${esc(label)} used">${pct}%</progress></div>`;
}
const sessions = (h) => h.processes.filter((p) => p.transport !== "client");
const clients = (h) => h.processes.filter((p) => p.transport === "client");
const loaded = (h) => sessions(h).flatMap((p) => p.threads || []);
const stat = (k, label, n, sub) =>
  `<div class="card stat"><div class="line">${label}${badge(k)}</div><strong>${n}</strong><small>${sub}</small></div>`;
const unknown =
  "A terminal process is visible, but it has no observable listening socket. Its activity is unknown.";
const loadedTip =
  "Only threads currently loaded by responding app servers are counted. Saved chats and private terminal sessions are excluded.";
function serverInfo(h, s) {
  return `<div class="server"><div class="line">${badge("term", s.kind === "Qcodex" ? "mint" : "blue")}<div class="grow"><strong>${esc(s.kind)}</strong> <span class="sub">· ${esc(h.host)}</span><small>PID ${s.pid} · ${s.managed ? "Desk managed" : s.transport === "unix" ? "Monitor only · Listening socket" : "Monitor only · Private process"}</small></div>${chip(s.state === "unobserved" ? "unknown" : s.state)}</div>
 ${s.threads?.length ? `<div class="threads">${s.threads.map((t) => `<div class="thread"><span class="mono">${esc(t.id)}</span>${chip(t.flags?.length ? t.flags.join(", ") : t.state)}</div>`).join("")}${s.more ? "Additional threads loaded" : ""}</div>` : `<p class="sub">${s.threads ? "No loaded sessions" : s.state === "unavailable" ? "The activity probe could not get a response." : unknown}</p>`}</div>`;
}
function renderFleet() {
  const online = hosts.filter((h) => h.online),
    processes = online.flatMap(sessions),
    threads = online.flatMap(loaded);
  const active = threads.filter((t) => t.state === "active").length;
  const totalClients = online.flatMap(clients).length;
  const inflight = online.flatMap((h) =>
    h.jobs.map((j) => ({ ...j, host: h.host })),
  );
  const gpu = workers.filter((x) => x.processor === "gpu").length;
  const summary =
    stat(
      "computer",
      "Hosts online",
      online.length + " <span>/ " + hosts.length + "</span>",
      "Enrolled app-server hosts",
    ) +
    stat(
      "term",
      "App servers",
      processes.filter((s) => s.state === "responding").length +
        " <span>/ " +
        processes.length +
        "</span>",
      "Responding to probes",
    ) +
    stat(
      "pulse",
      "Active sessions",
      active,
      threads.length + " loaded across the fleet",
    ) +
    stat(
      "cpu",
      "Inference workers",
      computeError ? "—" : workers.length,
      computeError
        ? "Discovery unavailable"
        : gpu + " GPU · " + (workers.length - gpu) + " CPU",
    );
  const rows = hosts
    .map(
      (
        h,
      ) => `<tr><td><div class="line">${badge("computer", "soft")}<div>${btn(esc(h.host), "host", h.host, "host", "Manage dedicated servers and see all disks")}<small>${h.host === state.host ? "This machine" : h.host === state.projects[project] ? "Project home" : Object.hasOwn(gauges, h.host) ? "App server + inference" : "Enrolled host"}</small></div></div></td>
 <td>${h.online ? chip("online") : chip("offline")}</td><td>${h.online ? sessions(h).length + (sessions(h).length === 1 ? " server" : " servers") + "<small>" + loaded(h).length + " loaded</small>" : "—"}</td>
 <td>${meter(h.resources)}</td><td>${meter(h.resources?.disks[0], "Home disk")}</td><td>${btn("Manage", "host", h.host, "", "Dedicated services, terminals and storage", !h.online)}</td></tr>`,
    )
    .join("");
  const machines = `<section class="card">${head("App-server hosts", "Select a machine for service controls and storage.", btn("Placement " + icon("arrow"), "nav", "move", "link"))}${table(["Machine", "Status", "Activity", "RAM", "Home disk", ""], rows)}</section>`;
  const activity = `<section class="card sidebar">${head("Live sessions " + hint(loadedTip), "Read-only activity · no chat text")}<div class="sessions">${
    online
      .map((h) =>
        sessions(h)
          .map((s) => serverInfo(h, s))
          .join(""),
      )
      .join("") ||
    empty("No listening servers", "Open a host to start one.", "term")
  }</div>
 <div class="padded rule sub">${totalClients} terminal processes with unknown activity ${hint(unknown)}</div></section>`;
  const work = inflight.length
    ? `<section class="card">${head("In progress", "Jobs reported by project homes")}${inflight.map((j) => `<div class="server">${btn(esc(j.project + " · " + j.rid), "openjob", j.rid, "jobtitle")}<div class="row">${chip(j.state)} ${esc(j.host)} · ${spend(j)}</div></div>`).join("")}</section>`
    : "";
  $("panel").innerHTML =
    `<div class="stats">${summary}</div><div class="split"><div class="stack">${machines}${work}<section class="card">${head("Inference pool " + hint("WebOS reports workers and prices. CPU groups are continuation readers. Worktree location is independent."), "Worker groups reported by WebOS", chip(computeError ? "unavailable" : workers.length + " available", computeError ? "bad" : "good"))}
 <div class="padded compute">${
   [...new Set([...Object.keys(gauges), ...workers.map((w) => w.host)])]
     .map((host) => {
       const w = workers.filter((r) => r.host === host),
         g = gauges[host];
       return `<div class="node"><div class="row"><h3 class="line">${icon("cpu")} ${esc(host)}</h3>${btn("Details", "compute", host, "link")}</div>
 <div class="wrap">${w.map((r) => `<span class="pill ${r.processor === "gpu" ? "active" : ""}">${esc(r.processor.toUpperCase())} · ${num(r.slots)} ${r.slots === 1 ? "slot" : "slots"}</span>`).join("") || "No workers reported"}</div>
 <div class="sub">${g ? amount(g.free) + " RAM free · " + amount(g.disks[0].free) + " disk free" : "Host metrics unavailable"}</div></div>`;
     })
     .join("") || "<p>No worker data yet</p>"
 }</div></section></div>${activity}</div>`;
}
function resources(g) {
  return g
    ? table(
        ["Resource", "Capacity", "Available"],
        [
          ["RAM", g],
          ...g.disks.map((d) => [
            d.mount === "Home" ? "Home disk" : d.mount,
            d,
          ]),
        ]
          .map(
            ([k, r]) =>
              `<tr><td>${esc(k)}</td><td>${amount(r.total)}</td><td>${meter(r, k)}</td></tr>`,
          )
          .join(""),
      )
    : empty("Resource data unavailable");
}
function inspectHost(id) {
  const h = hosts.find((h) => h.host === id);
  if (!h?.online)
    return dialog(
      id,
      empty("Host unavailable", "Its last activity cannot be confirmed."),
    );
  dialog(
    id,
    `<div class="wrap">${Object.entries(h.services)
      .map(([k, v]) => chip(k + " · " + v, v === "active" ? "good" : "pending"))
      .join("")}</div>
 <div><h3>Dedicated app servers ${hint("Only transient services owned by Desk can be controlled. Any active or unknown session blocks shutdown.")}</h3>
 <p class="sub">Desk controls only the servers it starts. Your own terminals and other servers are visible for monitoring only.</p>
 ${h.managed
   .map((m) => {
     const on = m.state === "active",
       name = m.kind === "codex" ? "Codex" : "Qcodex";
     return `<div class="rule controlrow"><div class="line">${badge("term", m.kind === "codex" ? "blue" : "mint")}<div><strong>${name}</strong> ${chip(m.state, on ? "good" : "")}${on ? ' <small class="mono">' + esc(m.socket) + "</small>" : ""}</div></div>${human() ? btn((on ? "Stop " : "Start ") + name, "service", id + "/" + m.kind, on ? "danger" : "", "Only this dedicated instance", !["off", "active"].includes(m.state)) : ""}</div>`;
   })
   .join(
     "",
   )}</div><div><h3>Listening servers and terminals</h3>${h.processes.map((s) => serverInfo(h, s)).join("") || "<p>No processes detected.</p>"}</div><div><h3>Memory and storage</h3>${resources(h.resources)}</div>`,
  );
}
function inspectCompute(host) {
  dialog(
    host,
    `<p>Prices in CC per 1,000 tokens. CPU workers accept continuations.</p>${workers
      .filter((w) => w.host === host)
      .map(
        (w) =>
          `<div><h3>${esc(w.id)}</h3>${dl({ Slots: w.slots, Context: num(w.context) + " tokens", "Input / output": num(w.price.input) + " / " + num(w.price.output), "RAM / disk restore": num(w.price.ram) + " / " + num(w.price.disk) })}</div>`,
      )
      .join("")}${resources(gauges[host])}`,
  );
}

const editKind = (k) => ["fix", "build"].includes(k);
const movable = (j) =>
  j.supervised &&
  editKind(j.kind) &&
  ["completed", "running", "queued", "preview", "paused", "settling"].includes(
    j.state,
  );
const active = (j) => ["queued", "running", "settling"].includes(j.state);
const fromBranch = (j) =>
  j.result?.branch &&
  j.result?.status === "verified" &&
  !j.result?.repositories;
function jobList() {
  const found = jobs.filter((j) =>
    [j.rid, j.brief, j.state, j.kind]
      .join(" ")
      .toLowerCase()
      .includes(filter.toLowerCase()),
  );
  return found.length
    ? table(
        ["Job and run ID", "Type", "Status", "Cost", "Updated", ""],
        found
          .map(
            (j) => `<tr>
 <td>${btn(esc(j.brief), "job", j.rid, "jobtitle")}<small class="mono">${esc(j.rid)}</small></td><td>${esc(j.kind)}<small>${j.supervised ? "Supervised" : "Lab / legacy"}</small></td><td>${chip(j.state)}<small>${esc(j.stage)}</small></td><td>${spend(j)}<small>${j.reserved ? num(j.reserved) + " reserved" : "Limit " + num(j.budget)}</small></td><td>${new Date(j.updated * 1000).toLocaleDateString()}<small>${clock(j.updated)}</small></td><td>${btn("Open", "job", j.rid)}</td></tr>`,
          )
          .join(""),
      )
    : empty(
        filter ? "No matching jobs" : "No jobs yet",
        filter
          ? "Try a different search."
          : guided()
            ? "Use the guided change above or choose New job."
            : "Choose New job or switch projects in the sidebar.",
      );
}
function renderJobs() {
  $("panel").innerHTML =
    `<section class="card">${head(esc(project), "Up to 100 recent jobs on " + esc(state.projects[project]), `<input class="search" type="search" id="filter" aria-label="Filter jobs" value="${esc(filter)}" placeholder="Search jobs or run IDs">`)}<div id="joblist">${jobList()}</div></section>`;
  $("filter").oninput = (e) => {
    filter = e.target.value;
    $("joblist").innerHTML = jobList();
  };
}
const labels = {
  research: "Research",
  review: "Review",
  fix: "Fix a bug",
  build: "Build a feature",
};
function citations(rows) {
  return rows
    .map(
      (r) =>
        `<div class="edits"><div class="line"><span class="pill">#${r.id}</span><strong class="mono">${esc(r.path)} · line ${r.line}</strong></div><pre>${esc(r.quote)}</pre></div>`,
    )
    .join("");
}
function reports(rows = []) {
  return rows
    .map(
      (r) =>
        `<div class="check">${chip(r.passed ? "passed" : "failed")}<div><code>${esc((r.command || []).join(" "))}</code>${r.tests != null ? '<p class="sub">' + num(r.tests) + (r.tests === 1 ? " test" : " tests") + " · exit " + r.exit + "</p>" : ""}</div></div>`,
    )
    .join("");
}
async function createJob(kind = "research", baseRun = null) {
  const p = project;
  info = await api("info");
  if (p !== project) return;
  let choices = Object.keys(labels).filter(
    (k) => !editKind(k) || (!baseRun && info.roles[k]),
  );
  if (!choices.includes(kind)) kind = choices[0];
  let workersHere = workers.filter(
    (w) =>
      w.processor === "gpu" &&
      (!info.workers.length || info.workers.includes(w.id)),
  );
  const select = `<label>Evidence reader<select id="reader">${opt("", "First approved GPU at the project home")}${workersHere.map((w) => opt(w.id)).join("")}</select><small>At most one request, capped at ${num(info.per_request)} CC. No matching lines costs 0 CC.</small></label>`;
  dialog(
    "New job · " + project,
    `<div class="row"><strong>${esc(project)}</strong>${chip("Supervised", "good")}</div>
 <div class="tabs" id="jobtabs">${choices.map((k) => btn(labels[k], "type", k)).join("")}</div>
 <label id="question">Question or purpose<textarea id="brief" required maxlength="1400" placeholder="Which lines show how duplicates are detected?"></textarea></label>
 <div id="spec" class="stack tight"></div>
 <details><summary>Registered safeguards</summary>${dl({ Home: state.projects[project], Base: baseRun || info.base, "Install target": info.install?.destination || "None" })}${raw("Test commands", info.checks, true)}</details>`,
    btn("Cancel", "close") +
      '<button class="primary" type="submit">Preview job</button>',
    async () => {
      const params = { kind, brief: $("brief").value.trim() };
      if (baseRun) params.base_run = baseRun;
      if (!editKind(kind)) {
        if ($("reader").value) params.workers = [$("reader").value];
      } else {
        params.base = info.base;
        if ($("part").value) params.part = $("part").value;
        params.edits = Array.from(
          $("patches").querySelectorAll("[data-path]"),
        ).map((el) => ({
          path: el.dataset.path,
          old: el.querySelector(".before").value,
          new: el.querySelector(".after").value,
        }));
      }
      const r = await api("preview", { params });
      showJob(r);
    },
  );
  function edits() {
    const selected = $("part").value;
    $("patches").innerHTML = info.roles[kind]
      .filter((x) => !selected || x.path === selected)
      .map(
        (
          x,
        ) => `<div class="stack tight rule patch" data-path="${esc(x.path)}"><strong class="mono">${esc(x.path)}</strong><p class="sub">${esc(x.goal)}</p>
 <div class="pair"><label>Exact original<textarea spellcheck="false" class="before mono" ${x.create ? "disabled" : "required"}></textarea></label><label>Replacement<textarea spellcheck="false" class="after mono"></textarea></label></div></div>`,
      )
      .join("");
  }
  function change(k) {
    kind = k;
    $("jobtabs")
      .querySelectorAll("button")
      .forEach((b) => {
        b.classList.toggle("chosen", b.dataset.id === k);
        b.setAttribute("aria-pressed", String(b.dataset.id === k));
      });
    $("brief").placeholder = editKind(k)
      ? "Describe the purpose of the supplied edits"
      : k === "research"
        ? "Which lines show how duplicates are detected?"
        : "Which changed lines affect the requested behavior?";
    if (!editKind(k)) {
      $("spec").innerHTML =
        `<div class="notice">${k === "research" ? "qtree finds matching lines. Qwen can only select existing line numbers." : "qtree selects changed files and their dependents, then runs registered tests. Qwen can only point at supplied lines."} ${baseRun ? "Using tested branch from " + esc(baseRun) + "." : ""}</div>${select}`;
    } else {
      $("spec").innerHTML =
        `<div class="notice">Supply one unique replacement per selected file. qtree applies your edits and runs the registered checks in isolation. No model writes code. Installation needs separate approval.</div><label>Registered targets<select id="part">${opt("", "All targets")}${info.roles[k].map((x) => opt(x.path)).join("")}</select></label><div id="patches" class="stack"></div>`;
      $("part").onchange = edits;
      edits();
    }
  }
  $("jobtabs").onclick = (e) => {
    const b = e.target.closest("button");
    if (b && b.dataset.id !== kind) change(b.dataset.id);
  };
  change(kind);
}
function showStarter(j, checks, details, tools) {
  const change = j.edits[0];
  const finished = j.result.status === "verified";
  const preview = j.state === "preview";
  let title = j.brief;
  let text;
  let actions = "";
  if (preview) {
    title = "Review change";
    text =
      "After approval, qtree runs the test, makes this change in a copy and checks the result. Your original file stays unchanged.";
    if (human() && j.proof) {
      actions =
        btn("Discard preview", "cancel", j.rid, "danger") +
        btn("Approve and run", "approve", j.rid, "primary");
    } else {
      text += " Only the operator can approve this job.";
    }
  } else if (finished) {
    title = "Change verified";
    text =
      "The test failed on the original and passed on the copy. The fix is saved on a separate branch. Your original file is unchanged.";
    actions = btn(
      "View source",
      "sourcejob",
      j.rid,
      "primary",
      "Read the tested copy",
    );
  } else if (j.state === "cancelled") {
    title = "Job cancelled";
    text =
      "Your original file is unchanged. Close this window to return to the project.";
  } else if (active(j)) {
    title = j.state === "queued" ? "Waiting to start" : "Checking your change";
    text = "You can close this window. Open Jobs to check progress.";
  } else {
    return false;
  }
  const note = finished
    ? `<h3>Checks · ${checks.filter((c) => c.passed).length} of ${checks.length} passed</h3>`
    : "";
  const instructions = preview
    ? `<p>${esc(j.requirements[0].goal)}</p><details><summary>Tests to run</summary>${dl({ "File check": j.requirements[0].checks?.map((c) => c.join(" ")).join(", "), "Project check": j.checks.map((c) => c.join(" ")).join(", ") })}</details>`
    : "";
  const more = `<details><summary>Job details and controls</summary><div class="stack">${details}<div class="wrap">${tools}</div></div></details>`;
  dialog(
    title,
    `<div class="wrap"><strong>${esc(j.project)} · ${esc(state.projects[j.project])}</strong>${chip(finished ? "verified" : j.state)}<span>0 CC · No AI</span></div>
    <div class="edits"><strong>${esc(change.path)}</strong><pre class="minus">− ${esc(change.old)}</pre><pre class="plus">+ ${esc(change.new)}</pre></div>
    ${note}<p>${esc(text)}</p>${instructions}${more}`,
    btn(preview ? "Keep for later" : "Done", "close") + actions,
  );
  return true;
}
function showJob(j) {
  current = j;
  const result = j.result || {},
    preview = j.state === "preview",
    terminal = ["completed", "failed", "cancelled"].includes(j.state);
  const install = j.kind === "install";
  const lines = result.citations || [],
    checks = [
      ...(result.suite || []),
      ...(result.requirements || []).flatMap((x) => x.reports || []),
      ...(result.checks || []),
      ...(result.artifact?.checks || []),
    ];
  let body = `<div class="stack tight"><div class="wrap">${chip(j.state)}${result.status ? chip(result.status) : ""}${chip(j.supervised ? "Supervised" : "Lab / legacy")}</div><h3>${esc(j.brief)}</h3><div class="mono sub">${esc(j.rid)}</div></div>`;
  body += dl({
    Project: j.project + " · " + state.projects[j.project],
    Stage: j.stage,
    Reason: j.reason || result.reason,
    Charges:
      spend(j) +
      " charged · " +
      num(j.reserved) +
      " reserved · " +
      num(j.budget) +
      " limit",
    Worker: j.workers?.join(", ") || (j.supervised ? "qtree only" : null),
    "Base revision": j.base,
    Branch: result.branch,
    "Tested commit": result.commit,
  });
  if (!j.supervised)
    body +=
      '<p class="notice">Inspect this earlier job here. Use Qcodex for its lab-specific controls.</p>';
  if (j.installation) {
    const i = j.installation;
    body += `<div class="notice warn"><strong>Separate install approval</strong><p>Switch the current version of this registered application on ${esc(i.host)}. The previous version stays on disk.</p>${dl({ Target: i.destination, "Tested commit": i.commit, "Bundle SHA-256": i.artifact.sha256, "Current version": i.previous || "First activation" })}</div>${reports(i.artifact.checks)}${raw("File hashes", i.artifact.files)}`;
  }
  if (j.edits) {
    body += `<div class="stack tight"><h3>${j.edits.length} exact edit${j.edits.length === 1 ? "" : "s"} · no model calls</h3>${j.edits.map((e) => `<div class="edits"><strong class="mono">${esc(e.path)}</strong><pre class="minus">− ${esc(e.old)}</pre><pre class="plus">+ ${esc(e.new)}</pre></div>`).join("")}</div>`;
    if (preview)
      body += raw(
        "Checks and required behavior",
        { suite: j.checks, targets: j.requirements, bundle: j.bundle },
        true,
      );
  }
  if (preview && j.catalog)
    body += j.catalog.length
      ? `<div class="notice">The reader receives this question and these source lines. Only existing line IDs are accepted.</div>${citations(j.catalog)}${raw("Approved CC rates", j.rates)}`
      : '<div class="notice">No matching source lines. No model will be called.</div>';
  if (lines.length) body += "<h3>Selected source lines</h3>" + citations(lines);
  if (result.unresolved?.length)
    body +=
      '<div class="notice warn">' +
      esc(result.unresolved.join(" · ")) +
      "</div>";
  if (checks.length)
    body += `<div><h3>Checks · ${checks.filter((c) => c.passed).length} of ${checks.length} passed</h3>${reports(checks)}</div>`;
  if (result.artifact)
    body += `<div class="notice">Tested application bundle${dl({ "SHA-256": result.artifact.sha256, Target: result.artifact.name })}${raw("File hashes", result.artifact.files)}</div>`;
  body += raw("Execution details", {
    tasks: j.tasks,
    attempts: j.attempts,
    result,
  });
  if (state.agent && preview)
    body +=
      '<p class="notice">This preview is ready for a human operator to inspect and approve.</p>';
  const simple = j.starter && j.edits?.length === 1;
  let actions = btn("Refresh", "job", j.rid);
  if (movable(j)) actions += btn("Placement", "place", j.rid);
  if (fromBranch(j))
    actions +=
      btn("Review branch", "review", j.rid) +
      (simple ? "" : btn("View source", "sourcejob", j.rid));
  if (terminal && j.supervised)
    actions += btn(
      "Verify replay",
      "replay",
      j.rid,
      "",
      "Check recorded decisions without repeating model requests",
    );
  if (human() && j.supervised) {
    if (!terminal && !(simple && preview))
      actions += btn(
        preview ? "Discard" : "Cancel job",
        "cancel",
        j.rid,
        "danger",
      );
    if (active(j)) actions += btn("Pause", "pause", j.rid);
    if (j.state === "paused" && j.reason === "pause")
      actions += btn("Resume", "resume", j.rid, "primary");
    if (preview && j.proof && !simple)
      actions += btn(
        install ? "Approve install" : "Approve and run",
        "approve",
        j.rid,
        "primary",
      );
    if (result.status === "verified" && result.artifact)
      actions += btn(
        "Review install",
        "install",
        j.rid,
        "primary",
        "Creates a separate preview. No files are installed yet.",
      );
  }
  if (simple && showStarter(j, checks, body, actions)) return;
  dialog(
    install ? "Installation" : preview ? "Review job" : "Job details",
    body,
    actions,
  );
}
async function jobAction(op, rid) {
  if (op === "replay") {
    const report = await api("replay", { rid });
    $("issue").textContent =
      "Replay verified · " + num(report.new_cc) + " additional CC";
    return;
  }
  if (
    op === "cancel" &&
    current.state !== "preview" &&
    !window.confirm("Cancel this job after its current step settles?")
  )
    return;
  const r = await api(op, {
    rid,
    ...(op === "approve" ? { proof: current.proof } : {}),
  });
  showJob(r);
  if (op === "approve") toast("Job approved");
}
function renderMoves() {
  const items = jobs.filter(movable);
  $("panel").innerHTML =
    `<div class="stack"><div class="notice">Only supervised edit jobs can move. A queued move waits for a verified commit. A move preserves the approved job, CC record and branch on ${esc(state.projects[project])}.</div><div class="split balanced">
 <section class="card">${head("Eligible jobs", human() ? "Drag a job onto a host or choose Placement." : "Inspect placement in this read-only session.")}<div class="stack padded tight">
 ${items.map((j) => `<div class="job" data-job="${esc(j.rid)}" draggable="${human()}"><div class="row"><strong>${esc(j.brief)}</strong>${chip(j.state)}</div><div class="mono sub">${esc(j.rid)}</div><div class="row">${btn("Job details", "job", j.rid, "link")}${btn("Placement", "place", j.rid)}</div></div>`).join("") || empty("No eligible jobs", "Start an exact edit job to use placement.", "move")}</div></section>
 <section class="card">${head("Destinations", "Enrollment and revision are checked for each job.")}<div class="stack tight padded">
 ${hosts.map((h) => `<div class="drop" data-drop="${esc(h.host)}"><div class="row"><h3 class="line">${icon("computer")} ${esc(h.host)}</h3>${chip(h.online ? "online" : "offline")}</div><small>${h.online ? amount(h.resources.disks[0].free) + " free · " + h.managed.filter((x) => x.state === "active").length + " dedicated servers running" : "Unavailable"}</small>${btn("Manage servers", "host", h.host, "link", "Start a dedicated app server before moving a session", !h.online)}</div>`).join("")}</div></section>
 </div></div>`;
}
const accessNames = {
  yolo: "YOLO · full access, no prompts",
  "workspace-write": "Workspace write · ask when needed",
  "read-only": "Read-only · no prompts",
};
async function placeDialog(rid, target) {
  current = null;
  const data = await api("places", { rid }),
    r = data.route,
    queued = data.pending;
  const targets = data.targets.filter((x) => x.ready);
  const actions = human()
    ? queued?.state === "waiting"
      ? btn("Cancel placement", "cancelmove", rid, "danger")
      : btn("Close", "close") +
        '<button class="primary" id="applymove" type="submit">Apply placement</button>'
    : btn("Done", "close");
  const previous = r.files?.host || data.home;
  const first =
    targets.find((t) => t.host === target) ||
    targets.find((t) => t.host !== previous) ||
    targets[0];
  const select = `<label>Destination<select id="destination" required>${targets.map((h) => opt(h.host, h.host, h === first)).join("")}</select></label><label>What should change?<select id="scope">${opt("files", "Working directory only")}${opt("server", "App server only")}${opt("both", "Working directory and app server")}${r.server ? opt("detach", "Release the app-server session") : ""}</select></label><div id="methods" class="stack tight"></div>`;
  dialog(
    "Job placement",
    `<div class="mono sub">${esc(rid)}</div>${dl({ "Project home": data.home, "Active files": r.files ? r.files.host + " · " + r.files.path : "Tested branch on " + data.home, "App server": r.server ? r.server.host + " · " + r.server.kind + " · " + r.server.thread.slice(0, 8) : "Unassigned", "Saved permissions": accessNames[data.access], "Session folder": r.server?.cwd, "Extra cost": "0 CC" })}
 ${queued ? `<div class="notice warn">${esc(queued.state + " · " + queued.change.host + " · " + (queued.reason || "Waiting for a tested result"))}</div>` : ""}
 <div><h3>Copies and compatibility</h3>${data.targets.map((t) => `<div class="controlrow"><strong>${esc(t.host)}</strong>${t.ready ? chip(t.copy ? (t.copy.state === "active" ? "in use" : "LRU eligible") : "compatible", t.copy?.state === "active" ? "good" : "") : `<span class="sub">${esc(t.error)}</span>`}</div>`).join("")}</div>
 ${human() && queued?.state !== "waiting" && first ? select : ""}`,
    actions,
    async () => {
      const t = targets.find((h) => h.host === $("destination").value);
      const scope = $("scope").value;
      const params = {
        scope: scope === "detach" ? "server" : scope,
        mode: scope === "detach" ? "detach" : $("method")?.value || "keep",
        host: t.host,
        revision: r.revision,
      };
      if (["both", "server"].includes(scope)) {
        const s = t.managed.find((x) => x.kind === $("seat").value);
        params.kind = s.kind;
        params.instance = s.instance;
        params.access = data.access || $("jobaccess").value;
      }
      const result = await api("place", { rid, params });
      closeModal();
      toast([result.message, ...(result.warnings || [])].join(". "));
      await refresh();
    },
  );
  $("form").dataset.revision = r.revision;
  if (!$("scope")) {
    if ($("applymove")) $("applymove").disabled = true;
    return;
  }
  function methods() {
    const scope = $("scope").value,
      t = targets.find((h) => h.host === $("destination").value);
    const files = ["files", "both"].includes(scope),
      server = ["server", "both"].includes(scope);
    const seats = t.managed.filter((m) => m.state === "active");
    const allowed = (data.access_choices || []).filter((x) =>
      t.access_choices?.includes(x),
    );
    const mismatch =
      server && !(data.access ? allowed.includes(data.access) : allowed.length);
    const permissions = !server
      ? ""
      : mismatch
        ? '<div class="notice warn">This host cannot preserve the requested permissions. Choose a compatible host.</div>'
        : data.access
          ? `<p class="notice">Keep original permissions · ${esc(accessNames[data.access])}</p>`
          : `<label>Session permissions<select id="jobaccess">${allowed.map((a) => opt(a, accessNames[a], a === allowed.at(-1))).join("")}</select><small>Desk keeps this choice for future moves of this job.</small></label>`;

    $("methods").innerHTML =
      `${files ? `<label>File handling<select id="method">${opt("keep", "Move and keep a copy")}${opt("clean", "Move and clean up")}${scope === "files" ? opt("copy", "Copy only") : ""}</select></label><p class="sub mono">${esc(t.root)}</p>` : ""}
 ${server ? (seats.length ? `<label>Dedicated server<select id="seat" required>${seats.map((s) => opt(s.kind, s.kind === "codex" ? "Codex" : "Qcodex")).join("")}</select></label>` : '<div class="notice warn">Start a dedicated server on this host from Fleet first.</div>') : ""}${permissions}<div class="notice" id="explain"></div>`;
    function advice() {
      const mode = $("method")?.value;
      const text = [
        mode === "clean"
          ? "After the new files verify, remove only the previous inactive Desk copy. Preserve original repositories and tested branches."
          : mode === "copy"
            ? "Leave the active directory in place. The new copy is eligible for low-space cleanup."
            : files
              ? "Keep a return copy until disk space runs low."
              : "The working directory stays where it is.",
      ];
      const fileHost = files ? t.host : r.files?.host;
      const sessionHost = server ? t.host : r.server?.host;
      const movingSession =
        server || (scope === "files" && mode !== "copy" && sessionHost);
      const access = data.access || $("jobaccess")?.value;
      const full = movingSession && access === "yolo";
      if (movingSession && !mismatch) {
        if (full)
          text.push(
            "YOLO allows commands and file changes anywhere the host account has access, without Codex prompts.",
          );
        text.push(
          fileHost === sessionHost
            ? "The session opens in the verified worktree."
            : "The session opens with a job reference. Remote files are not mounted. Choose both to open the worktree locally.",
        );
        text.push("No live chat or model request is transferred.");
      }
      $("explain").classList.toggle("warn", !!full);
      if (scope === "detach")
        text.push(
          "Release the assigned idle session. The managed server stays running.",
        );
      if (data.state !== "completed")
        text.push("Placement waits for normal job approval and passing tests.");
      $("explain").textContent = text.join(" ");
      $("applymove").disabled =
        mismatch ||
        (server && !seats.length) ||
        (scope === "files" && t.host === r.files?.host);
      $("applymove").textContent =
        data.state === "completed"
          ? mode === "clean"
            ? "Move and clean up"
            : mode === "copy"
              ? "Copy files"
              : "Apply placement"
          : "Queue placement";
    }
    if ($("method")) $("method").onchange = advice;
    if ($("jobaccess")) $("jobaccess").onchange = advice;
    advice();
  }
  $("scope").onchange = methods;
  $("destination").onchange = methods;
  methods();
}

async function source(kind = "files", path = "", term = "", line = 1) {
  const id = generation;
  const params = {
    kind,
    limit: 80,
    ...(path ? { path } : {}),
    ...(term ? { term } : {}),
    ...(kind === "source" ? { line } : {}),
  };
  const m = await api("map", {
    params,
    ...(sourceRid ? { rid: sourceRid } : {}),
  });
  if (id !== generation) return;
  const actions = sourceRid ? btn("Back to job", "job", sourceRid) : "";
  const location = m.checkout
    ? `<div>On this computer · <code class="mono">${esc(m.checkout + (kind === "source" ? "/" + path : ""))}</code></div>`
    : "";
  const rows = m.items;
  const body = !rows.length
    ? empty("No results", "Try a different search or view.", "code")
    : ["source", "search"].includes(kind)
      ? `<pre class="dark">${rows.map((x) => (kind === "search" ? btn(esc(x.path), "file", x.path, "filelink") + " " : "") + '<span class="ln">' + num(x.line).padStart(4, " ") + "</span>  " + esc(x.text)).join("\n")}</pre>`
      : rows
          .map(
            (r) =>
              `<div class="sourcerow">${r.path ? btn(esc(r.path), "file", r.path, "link") : ""} <span class="mono">${esc(r.name || r.symbol || r.target || r.status || "")}</span>${raw("Details", r)}</div>`,
          )
          .join("");
  $("panel").innerHTML =
    `<section class="card">${head(esc(path || (guided() ? (sourceRid ? "Tested files" : "Original files") : "Registered sources")), (guided() ? (sourceRid ? "Job copy · " : "Original · ") : "Revision ") + esc(m.revision.slice(0, 12)), actions)}
 <div class="padded stack">${location}<form id="query" class="line"><input aria-label="Search approved files" id="term" required placeholder="Find text in approved files" value="${esc(term)}"><button type="submit">Search</button></form>
 <div class="wrap">${["files", "symbols", "changes", "tests", "coverage"].map((k) => btn(k[0].toUpperCase() + k.slice(1), "query", k, k === kind ? "selected" : "")).join("")}</div>
 ${body}${kind === "source" ? `<div class="row">${btn("Previous", "lines", Math.max(line - 80, 1) + "/" + path, "", "", line === 1)}${btn("Next", "lines", line + 80 + "/" + path, "", "", rows.length < 80)}</div>` : ""}</div></section>`;
  $("query").onsubmit = (e) => {
    e.preventDefault();
    operate(() => source("search", "", $("term").value));
  };
}
function guide() {
  const notes = [
    ...(human()
      ? [
          [
            "projects",
            "Basic projects",
            "New project creates an empty Git folder under ~/Projects. Open existing project returns to one of those folders. A new chat starts in that folder. Files and test history stay with the project.",
            "qtree init weather-app",
          ],
          [
            "play",
            "Run tests",
            "Save a Python unittest in test_*.py or check_*.py. Qtree checks a temporary copy of saved files, even before your first commit. Your chat can edit the originals.",
            "qtree check weather-app",
          ],
        ]
      : []),
    [
      "jobs",
      "Qtree · controller",
      "For team projects, the project home keeps your approval, budget, tests and branch. It runs each step, including retries. New team jobs use supervised mode.",
      "qtree code --project NAME list",
    ],
    [
      "term",
      "Qcodex · local assistant",
      "Use /project to start or open a project. Use /team for files and tests in a Basic project or jobs in a team project.",
      "/fanout --research Which lines check duplicates?",
    ],
    [
      "code",
      "Lead · exact edits",
      "You or a trusted lead supplies the base commit and exact replacements. qtree runs checks in isolation. A verified bundle can be installed separately.",
      "qtree code --project NAME submit edits.json",
    ],
    [
      "move",
      "App servers · sessions",
      "Manage dedicated Codex and Qcodex instances here. Desk carries the confirmed permissions to the next session. YOLO means full access as the host account with no Codex prompts. Existing terminals stay connected to their original servers.",
      "Fleet → Manage",
    ],
    [
      "branch",
      "Git · worktrees",
      "A move reconstructs the tested commit on a compatible clone and rechecks it there. Cleanup protects active copies and keeps all tested branches at home.",
      "Jobs → Placement",
    ],
    [
      "cpu",
      "WebOS and PCC · inference",
      "WebOS reports available CPU and GPU groups, rates and slots. PCC caches model state. Moving a worktree leaves those caches alone.",
      "qtree cache",
    ],
    [
      "computer",
      "Agent access · preview only",
      "Open a separate agent session to inspect hosts, query sources and prepare jobs. Keep the operator URL private. An agent controlling an operator window has operator access.",
      "qtree desk --agent --no-open",
    ],
    [
      "server",
      "Install · separate approval",
      "Review the tested files, bundle hash and registered local destination. A second approval switches the active release on the project home.",
      "Jobs → Review install",
    ],
  ];
  $("panel").innerHTML =
    '<div class="projectlist">' +
    notes
      .map(
        ([k, t, d, c]) =>
          `<article class="card padded"><h2 class="line">${badge(k)}${esc(t)}</h2><p>${esc(d)}</p><pre>${esc(c)}</pre></article>`,
      )
      .join("") +
    "</div>";
}
const guided = () => state.guided?.includes(project);
function renderStarter(item) {
  const panel = $("starter");
  let body = "";
  panel.classList.toggle("switcher", !item);
  if (item) {
    const ready = item.state === "ready";
    const done = item.state === "completed";
    const action = ready
      ? item.title
      : done
        ? "View result"
        : item.state === "preview"
          ? "Review preview"
          : "Check progress";
    const note = ready
      ? "Preview first. You decide when to run the test."
      : done
        ? "The tested change is on a separate branch. Your original file is unchanged."
        : item.state === "preview"
          ? "Your preview is saved. Nothing has run yet."
          : "Your job is " + item.state + ". Open it to see the latest checks.";
    body = `<div class="grow"><strong>${esc(project)} · ${esc(item.path)}</strong>
      <p><code>${esc(item.old)}</code> → <code>${esc(item.new)}</code> · 0 CC · No AI</p>
      <p>${esc(note)}</p></div>${btn(esc(action), "starter", item.key, "primary")}`;
  } else if (
    ["fleet", "code", "jobs"].includes(page) &&
    !isBasic() &&
    !sourceRid &&
    state.guided?.length === 1 &&
    (!guided() || page === "fleet")
  ) {
    const name = state.guided[0];
    body = `<span class="sub">Guided project on ${esc(state.projects[name])}</span>${btn("Open " + esc(name), "open-project", name)}`;
  }
  panel.hidden = !body;
  if (panel.dataset.rendered !== body) {
    panel.innerHTML = body;
    panel.dataset.rendered = body;
  }
}
async function updateStarter() {
  const here = generation;
  const item =
    guided() && !sourceRid && ["code", "jobs"].includes(page)
      ? await api("starter")
      : null;
  if (generation === here) renderStarter(item);
}
async function refresh(manual = true) {
  const here = ++generation;
  const name = page;
  if (manual) $("stamp").textContent = "Updating…";
  try {
    if (name === "projects") renderProjects();
    else if (name === "basic") {
      const row = await api("basic-status");
      if (here !== generation) return;
      renderBasic(row);
    } else if (name === "fleet") {
      const [f, c, g] = await Promise.allSettled([
        api("fleet"),
        api("compute"),
        api("gauges", { params: { separate: true } }),
      ]);
      if (here !== generation) return;
      if (f.status === "rejected") throw f.reason;
      hosts = f.value.hosts;
      workers = c.value || [];
      computeError = c.status === "rejected";
      gauges = g.value || {};
      for (const host of hosts) {
        if (f.value.inference_hosts.includes(host.host))
          gauges[host.host] = host.resources || null;
      }
      renderFleet();
    } else if (name === "jobs" || name === "move") {
      const [j, f] = await Promise.all([
        api("jobs"),
        name === "move" ? api("fleet") : null,
      ]);
      if (here !== generation) return;
      jobs = j;
      if (f) hosts = f.hosts;
      name === "jobs" ? renderJobs() : renderMoves();
    } else if (name === "code") await source();
    else guide();
    if (here === generation) await updateStarter();
    if (here === generation) stamp();
  } catch (e) {
    if (here !== generation) return;
    $("panel").innerHTML =
      '<div class="card">' +
      empty("View unavailable", e === disconnected ? "" : e.message, "info") +
      "</div>";
    if ($("connection").hidden) $("stamp").textContent = "Refresh failed";
  }
}
function projectChange(p) {
  if (!Object.hasOwn(state.projects, p))
    throw new Error("Link that project on this machine first");
  project = p;
  $("new").disabled = false;
  $("project").value = p;
  $("home").textContent = "Home · " + state.projects[p];
  document.title = "qtree · " + p;
  sessionStorage.setItem("project", p);
  filter = "";
  sourceRid = "";
}
async function navigate(target, rid = "") {
  closeModal();
  if (target === "basic" && !isBasic()) target = "projects";
  page = target;
  sourceRid = rid;
  const links = human() ? ["projects"] : [];
  if (isBasic()) links.push("basic");
  links.push("fleet");
  if (!isBasic() && (project || !human())) links.push("jobs", "move", "code");
  $("nav").innerHTML = links
    .map((k) => btn(icon(k) + tabs[k][0], "nav", k))
    .join("");
  for (const el of document.querySelectorAll("#nav button,#help")) {
    if (el.dataset.id === page) el.setAttribute("aria-current", "page");
    else el.removeAttribute("aria-current");
  }
  const [crumb, title, desc] = tabs[page];
  const lesson = guided() && ["code", "jobs"].includes(page) && !rid;
  const basic = page === "basic";
  $("new").hidden = !basic && (!project || isBasic() || page === "projects");
  $("new").innerHTML = basic
    ? icon("play") + "Run tests"
    : icon("plus") + "New job";
  $("new").dataset.act = basic ? "basic-check" : "new";
  $("selection").textContent = project ? "Selected project" : "Switch project";
  $("project").parentElement.hidden = $("selection").hidden = !Object.keys(
    state.projects,
  ).length;
  $("new").classList.toggle("primary", !lesson);
  renderStarter(null);
  document.title =
    page === "fleet"
      ? "qtree · Fleet desk"
      : "qtree · " + (page === "projects" ? crumb : project || crumb);
  $("crumb").textContent = crumb;
  $("eyebrow").textContent =
    page === "projects" || basic
      ? (basic ? "Basic project" : "This computer") + " · " + state.host
      : page === "fleet"
        ? "Internal network"
        : page === "guide"
          ? "Getting started"
          : project
            ? project + " · " + state.projects[project]
            : "Select a project";
  $("title").textContent = basic
    ? project
    : lesson
      ? project + (page === "code" ? " · Files" : " · Jobs")
      : title;
  $("intro").textContent = lesson
    ? page === "code"
      ? "Read the original files or preview your first change."
      : "Open a saved job to see what ran and what passed."
    : desc;
  $("panel").innerHTML =
    '<div class="card skeleton">Loading ' +
    esc(crumb.toLowerCase()) +
    "…</div>";
  window.scrollTo(0, 0);
  await refresh();
}
async function operate(fn) {
  if (pending) return;
  pending = true;
  $("project").disabled = true;
  document.body.setAttribute("aria-busy", "true");
  $("issue").textContent = "";
  const m = $("modal");
  m.inert = true;
  try {
    await fn();
  } catch (e) {
    error(e);
  } finally {
    pending = false;
    $("project").disabled = !Object.keys(state.projects).length;
    m.inert = false;
    document.body.removeAttribute("aria-busy");
  }
}
async function act(action, id) {
  if (action.startsWith("basic-")) return basicAction(action, id);
  switch (action) {
    case "nav":
      return navigate(id);
    case "open-project":
      projectChange(id);
      return navigate(isBasic() ? "basic" : "code");
    case "starter":
      return showJob(await api("starter-preview", { params: { key: id } }));
    case "new":
      return createJob(guided() ? "fix" : "research");
    case "review":
      return createJob("review", id);
    case "host":
      return inspectHost(id);
    case "compute":
      return inspectCompute(id);
    case "job":
      return showJob(await api("status", { rid: id }));
    case "openjob": {
      const j = hosts.flatMap((h) => h.jobs).find((j) => j.rid === id);
      projectChange(j.project);
      await navigate("jobs");
      return showJob(await api("status", { rid: id }));
    }
    case "place":
      return placeDialog(id);
    case "cancelmove":
      await api("place", {
        rid: id,
        params: {
          mode: "cancel",
          scope: "files",
          host: state.projects[project],
          revision: Number($("form").dataset.revision),
        },
      });
      closeModal();
      return toast("Pending placement cancelled");
    case "sourcejob":
      return navigate("code", id);
    case "file":
      return source("source", id);
    case "query":
      return source(id);
    case "lines":
      return source(
        "source",
        id.slice(id.indexOf("/") + 1),
        "",
        Number(id.split("/")[0]),
      );
    case "approve":
    case "replay":
    case "pause":
    case "resume":
    case "cancel":
    case "install":
      return jobAction(action, id);
    case "service": {
      const [host, kind] = id.split("/");
      const old = hosts
        .find((h) => h.host === host)
        .managed.find((m) => m.kind === kind);
      const operation = old.state === "off" ? "start" : "stop";
      await api("server", {
        params: { host, kind, action: operation, instance: old.instance },
      });
      await refresh();
      inspectHost(host);
      return;
    }
    case "close":
      closeModal();
      if (page === "jobs" || page === "move") return refresh(false);
      if (guided()) await updateStarter();
      break;
    default:
      break;
  }
}
function wire() {
  $("refresh").innerHTML = icon("refresh");
  $("refresh").onclick = () =>
    operate(async () => {
      await syncProjects();
      await navigate(page, sourceRid);
    });
  $("new").innerHTML = icon("plus") + "New job";
  $("new").dataset.act = "new";
  $("help").innerHTML = icon("guide") + "Interface guide";
  $("help").dataset.act = "nav";
  $("help").dataset.id = "guide";
  $("help").setAttribute("aria-label", "Interface guide");
  $("branchicon").innerHTML = icon("branch");
  $("close").innerHTML = icon("x");
  $("close").dataset.act = "close";
  $("poll").innerHTML = icon("pause");
  $("poll").onclick = () => {
    live = !live;
    $("poll").innerHTML = icon(live ? "pause" : "play");
    $("poll").dataset.tip = live
      ? "Pause automatic refresh"
      : "Resume automatic refresh";
    $("poll").setAttribute("aria-label", $("poll").dataset.tip);
    stamp();
    if (live && ["fleet", "jobs", "move", "basic"].includes(page))
      operate(() => refresh());
  };
  $("project").onchange = () =>
    operate(async () => {
      projectChange($("project").value);
      await navigate(
        isBasic()
          ? "basic"
          : ["projects", "basic", "fleet"].includes(page)
            ? "code"
            : page,
      );
    });
  $("form").onsubmit = (e) => {
    e.preventDefault();
    if (formHandler) operate(formHandler);
  };
  $("modal").oncancel = (e) => {
    if (pending) e.preventDefault();
    else current = null;
  };
  $("modal").onclose = () => {
    $("tip").hidden = true;
    document.body.append($("tip"));
    if (!pending && guided()) updateStarter().catch(error);
  };
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-act]");
    $("tip").hidden = true;
    if (b && b.dataset.act !== "type")
      operate(() => act(b.dataset.act, b.dataset.id));
  });
  const show = (e) => {
    const b = e.target.closest("[data-tip]");
    if (!b || pending) return;
    const t = $("tip");
    ($("modal").open ? $("modal") : document.body).append(t);
    t.textContent = b.dataset.tip;
    t.hidden = false;
    const rect = b.getBoundingClientRect();
    t.style.left =
      Math.max(6, Math.min(innerWidth - t.offsetWidth - 8, rect.left)) + "px";
    t.style.top =
      (rect.bottom + t.offsetHeight + 12 < innerHeight
        ? rect.bottom + 7
        : Math.max(5, rect.top - t.offsetHeight - 6)) + "px";
  };
  for (const ev of ["pointerover", "focusin"])
    document.addEventListener(ev, show);
  for (const ev of ["pointerout", "focusout", "scroll"])
    document.addEventListener(
      ev,
      () => {
        $("tip").hidden = true;
      },
      true,
    );
  document.addEventListener("dragstart", (e) => {
    const j = e.target.closest("[data-job]");
    if (!j || !human()) return;
    dragging = true;
    e.dataTransfer.setData("application/x-qtree", j.dataset.job);
    e.dataTransfer.effectAllowed = "copyMove";
  });
  document.addEventListener("dragover", (e) => {
    const host = e.target.closest("[data-drop]");
    if (host && dragging) {
      e.preventDefault();
      host.classList.add("over");
    }
  });
  document.addEventListener("dragleave", (e) =>
    e.target.closest("[data-drop]")?.classList.remove("over"),
  );
  document.addEventListener("dragend", () => {
    dragging = false;
    document
      .querySelectorAll(".over")
      .forEach((n) => n.classList.remove("over"));
  });
  document.addEventListener("drop", (e) => {
    const host = e.target.closest("[data-drop]");
    if (!host || !dragging) return;
    e.preventDefault();
    const rid = e.dataTransfer.getData("application/x-qtree");
    if (jobs.some((j) => j.rid === rid && movable(j)))
      operate(() => placeDialog(rid, host.dataset.drop));
  });
}
async function syncProjects() {
  const latest = await api("init");
  const previous = project;
  const choicesChanged =
    JSON.stringify([state.projects, state.guided, state.basic]) !==
    JSON.stringify([latest.projects, latest.guided, latest.basic]);
  state = latest;
  if (!choicesChanged) return false;
  const projects = Object.keys(state.projects);
  const choices = state.guided || [];
  const regular = state.basic.map((p) => p.name);
  const others = projects.filter(
    (p) => !choices.includes(p) && !regular.includes(p),
  );
  const opts = (rows) => rows.map((p) => opt(p)).join("");
  const group = (label, rows) =>
    rows.length ? `<optgroup label="${label}">${opts(rows)}</optgroup>` : "";
  $("project").innerHTML =
    '<option value="" disabled>Choose a project</option>' +
    group("Basic projects", regular) +
    group("Guided projects", choices) +
    group("Team projects", others);
  $("new").disabled = !projects.length;
  $("project").disabled = pending || !projects.length;
  if (projects.length) {
    const saved =
      previous || state.initialProject || sessionStorage.getItem("project");
    if (previous && !projects.includes(previous)) {
      project = "";
      $("project").selectedIndex = -1;
      $("home").textContent = "Choose a project";
      $("new").disabled = true;
      return true;
    }
    if (previous) {
      $("project").value = previous;
      $("home").textContent = "Home · " + state.projects[previous];
      return true;
    }
    if (
      human() &&
      !state.initialProject &&
      !previous &&
      !projects.includes(saved)
    ) {
      $("project").value = "";
      $("home").textContent = "Choose a registered project";
    } else
      projectChange(
        projects.includes(saved) ? saved : choices[0] || projects[0],
      );
  } else {
    project = "";
    $("home").textContent = "No projects yet";
  }
  return true;
}
async function init() {
  wire();
  await syncProjects();
  $("role").textContent = human() ? "Operator" : "Agent · preview only";
  $("avatar").textContent = human() ? "O" : "A";
  $("thisHost").textContent = state.host;
  await navigate(
    state.initialProject
      ? isBasic()
        ? "basic"
        : "code"
      : human()
        ? "projects"
        : "fleet",
  );
  setInterval(async () => {
    if (
      !live ||
      pending ||
      dragging ||
      document.hidden ||
      document.activeElement === $("filter")
    )
      return;
    if ($("modal").open) {
      if (
        current &&
        (active(current) || (current.starter && current.state === "preview"))
      ) {
        const before = current;
        try {
          const r = await api("status", { rid: before.rid });
          if (
            !pending &&
            current === before &&
            $("modal").open &&
            r.state !== before.state
          )
            showJob(r);
        } catch (e) {
          error(e);
        }
      }
      return;
    }
    if (!latest && document.activeElement !== $("project")) {
      latest = Date.now();
      try {
        const here = generation;
        const changed = await syncProjects();
        if (pending || here !== generation || $("modal").open) return;
        if (changed) await navigate(page, sourceRid);
        else if (["jobs", "move", "fleet", "basic"].includes(page))
          await refresh(false);
        else await updateStarter();
      } catch (e) {
        error(e);
      } finally {
        latest = 0;
      }
    }
  }, 9000);
}
init().catch((e) => {
  $("stamp").textContent = "Disconnected";
  $("panel").innerHTML =
    '<div class="card">' +
    empty("Could not open Desk", e === disconnected ? "" : e.message, "info") +
    "</div>";
});
