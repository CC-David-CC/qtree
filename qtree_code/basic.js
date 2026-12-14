"use strict";
// Local project screens share Desk's authenticated transport, navigation and dialogs.
const isBasic = () => state.basic?.some((row) => row.name === project);
const basicDate = (t) =>
  new Date(t * 1000).toLocaleString(undefined, {
    dateStyle: "medium",
    timeStyle: "medium",
  });
const plural = (n, label) => n + " " + label + (n === 1 ? "" : "s");
function basicRows(rows) {
  return rows
    .map(
      (p) => `<div class="basic-item rule">
    ${badge("projects", "blue")}<div><strong>${esc(p.name)}</strong><p class="sub">${esc(p.folder)}</p></div>
    ${btn("Open", "open-project", p.name, "", "Open " + p.name + " on " + state.host)}</div>`,
    )
    .join("");
}

function renderProjects() {
  const rows = state.basic;
  const start = (
    glyph,
    title,
    action,
    info,
  ) => `<button class="card project-action" data-act="${action}">
    ${badge(glyph)}<span><strong>${title}</strong><small>${info}</small></span>${icon("arrow")}</button>`;
  $("panel").innerHTML = `<div class="stack">
    <div class="project-options">
    ${start("plus", "New project", "basic-new", "Start with an empty folder and Git.")}
    ${start("projects", "Open existing project", "basic-pick", "Return to a Basic project on this computer.")}
    </div>
    <section class="card">${head("Basic projects", "On " + esc(state.host), rows.length > 6 ? btn("View all", "basic-pick") : "")}
      ${rows.length ? basicRows(rows.slice(0, 6)) : `<div class="padded rule basic-empty"><strong>No Basic projects yet</strong><p>Choose New project and give it a name. Your files will live in <code>${esc(state.projectRoot)}</code>.</p></div>`}
    </section>
    ${Object.keys(state.projects).length > rows.length ? '<p class="sub">For team projects and guided lessons, use the project selector in the sidebar.</p>' : ""}
    </div>`;
}
function newBasic() {
  dialog(
    "New project",
    `<label>Project name<input id="basic-name" maxlength="64" placeholder="weather-app" autocomplete="off" required>
    <small>Use letters, numbers, dashes or underscores. Start with a letter or number.</small></label>
    <details><summary>Optional subfolder</summary>
    <label>Under ${esc(state.projectRoot)}<input id="basic-parent" maxlength="256" placeholder="lessons" autocomplete="off"></label></details>
    <div class="basic-preview"><strong>New folder on ${esc(state.host)}</strong><code id="basic-target"></code></div>
    <p>Qtree creates an empty Git repository on branch <b>main</b>. Existing folders stay untouched. You can add files by hand or start a chat.</p>`,
    btn("Cancel", "close") +
      '<button class="primary" type="submit">Create project</button>',
    async () => {
      const params = {
        name: $("basic-name").value.trim(),
        parent: $("basic-parent").value.trim(),
      };
      const row = await api("basic-create", { params });
      closeModal();
      await syncProjects();
      projectChange(row.name);
      await navigate("basic");
      toast("Created " + row.folder);
    },
  );
  function updatePath() {
    $("basic-target").textContent = [
      state.projectRoot,
      $("basic-parent").value.trim(),
      $("basic-name").value.trim() || "project-name",
    ]
      .filter(Boolean)
      .join("/");
  }
  $("basic-name").oninput = $("basic-parent").oninput = updatePath;
  updatePath();
  requestAnimationFrame(() => $("basic-name")?.focus());
}
function chooseBasic() {
  dialog(
    "Open existing project",
    state.basic.length
      ? `<label>Find a project on ${esc(state.host)}<input type="search" id="basic-find" placeholder="Search by name or folder"></label><div id="basic-choices"></div>`
      : "<p>No Basic projects on this computer yet. Create one first. Existing folders won’t be imported.</p>",
    btn("Cancel", "close") + btn("New project", "basic-new"),
  );
  if (!state.basic.length) return;
  const search = $("basic-find");
  search.oninput = () => {
    const q = search.value.trim().toLowerCase();
    const hits = state.basic.filter((p) => p.folder.toLowerCase().includes(q));
    $("basic-choices").innerHTML =
      basicRows(hits) || "<p>No matching projects.</p>";
  };
  search.oninput();
  requestAnimationFrame(() => search.focus());
}

function basicReport(item, stale = false) {
  const counts = "ran" in item ? `${item.passed} of ${item.ran} passed` : "";
  return `<div class="stack">
    <div class="wrap">${chip(item.state, stale ? "pending" : "")}<strong>${counts}</strong><span class="sub">${basicDate(item.when)} · ${item.seconds} s</span></div>
    <pre class="dark">${esc(item.detail.trim())}</pre></div>`;
}
function renderBasic(row) {
  const panel = $("panel");
  const [last, ...earlier] = row.history;
  const testLabel = row.stale
    ? "Files changed since the last run"
    : last
      ? "Latest test run"
      : "Run your first test";
  const summary = row.stale
    ? "Run tests again to check the current files."
    : row.tests.length
      ? plural(row.tests.length, "Python test file") +
        " detected. Checks run on an isolated copy of your saved files."
      : "Save a Python unittest in test_*.py, check_*.py or *_test.py.";
  const fileRows = row.files
    .map(
      (
        f,
      ) => `<div class="basic-item rule">${icon(f.test ? "jobs" : "code")}<div>
    ${f.change === "deleted" ? esc(f.path) : btn(esc(f.path), "basic-source", f.path, "link", "Read this saved file")}
    ${f.test ? '<small class="sub">Test</small>' : ""}</div>${f.change ? chip(f.change) : ""}</div>`,
    )
    .join("");
  const app = (tool, name, tip, k = "term") =>
    btn(icon(k) + name, "basic-launch", tool, "", tip);
  const branch =
    esc(row.branch) +
    " · " +
    (row.commit ? "Commit " + esc(row.commit.slice(0, 9)) : "No commits yet");
  const html = `<div class="stack">
    <section class="card padded stack">
      <div class="row wrap"><div class="basic-location"><h2>Working folder</h2><code>${esc(row.folder)}</code></div>
        <div class="line sub">${icon("branch")}${branch}</div></div>
      <div class="wrap">
        ${app("qcodex", "Open Qcodex", "Start a new chat with your configured local model in this folder. Model requests can cost CC.")}
        ${app("codex", "Open Codex", "Start a new OpenAI Codex chat here. Requests can send project content to OpenAI.")}
        ${app("terminal", "Terminal", "Open a shell in this folder")}
        ${app("folder", "Open folder", "Browse in your file manager", "projects")}
        ${btn("Copy path", "basic-copy", row.folder, "link")}</div>
      <p class="sub">Both chats work directly in this folder. Opening one starts a fresh conversation. You control when to save a Git commit.</p>
    </section>
    <div class="basic-columns">
      <section class="card">
       ${head("Files", [plural(row.files.length, "file"), ...row.languages.map(esc)].join(" · "), hint("Saved text files, including uncommitted changes. Hidden, ignored and build files are excluded."))}
       ${fileRows || '<div class="padded rule basic-empty"><strong>No files yet</strong><p>Open a chat to create a file, or choose Terminal and use your editor. Save it here to see it in this list.</p></div>'}
       ${row.omitted.length ? `<details class="padded rule"><summary>${row.omitted.length} excluded</summary><pre>${esc(row.omitted.join("\n"))}</pre></details>` : ""}
      </section>
      <section class="card" id="basic-results" tabindex="-1" aria-label="Test results" aria-live="polite">
        ${head(testLabel, esc(summary), row.stale ? chip("out of date", "pending") : "")}
        ${last ? `<div class="padded rule">${row.stale ? `<details><summary>Previous result</summary>${basicReport(last, true)}</details>` : basicReport(last)}</div>` : ""}
        ${earlier.length ? `<details class="padded rule"><summary>Earlier runs (${earlier.length})</summary>${earlier.map((i) => `<details><summary>${basicDate(i.when)} · ${esc(i.state)}</summary>${basicReport(i)}</details>`).join("")}</details>` : ""}
      </section>
    </div>
  </div>`;
  if (panel.firstElementChild?._basicHTML !== html) {
    panel.innerHTML = html;
    panel.firstElementChild._basicHTML = html;
  }
}
async function basicAction(action, id) {
  switch (action) {
    case "basic-new":
      return newBasic();
    case "basic-pick":
      await syncProjects();
      return chooseBasic();
    case "basic-launch": {
      const { folder } = await api(action, { params: { tool: id } });
      return toast("Opening " + id + " in " + folder);
    }
    case "basic-copy":
      await navigator.clipboard.writeText(id);
      return toast("Folder path copied");
    case "basic-source": {
      const file = await api(action, { params: { path: id } });
      return dialog(
        file.path,
        "<p>Saved file on " +
          esc(state.host) +
          '</p><pre class="dark">' +
          esc(file.text) +
          "</pre>",
      );
    }
    case "basic-check": {
      ++generation;
      const b = $("new");
      b.disabled = true;
      b.textContent = "Running tests…";
      $("stamp").textContent = "Checking saved files…";
      try {
        const row = await api(action);
        renderBasic(row);
        stamp();
        $("toast").hidden = true;
        const results = $("basic-results");
        results.focus({ preventScroll: true });
        if (results.getBoundingClientRect().top > innerHeight - 210)
          results.scrollIntoView({ block: "start" });
      } catch (e) {
        $("stamp").textContent = "Could not run tests";
        throw e;
      } finally {
        b.disabled = false;
        b.innerHTML = icon("play") + "Run tests";
      }
      break;
    }
  }
}
