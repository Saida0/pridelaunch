// PrideLaunch frontend. Talks to the FastAPI backend under /api.
// (The offline demo page sets window.PrideLaunchAPI to an in-browser copy of the same API.)
"use strict";

const $ = (sel) => document.querySelector(sel);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtTime = (t) => (t ? new Date(t).toLocaleString() : "");
let projectId = null;
const userName = () => $("#userName").value.trim() || "Consultant";
try { $("#userName").value = localStorage.getItem("pl_user") || "Consultant"; } catch (e) { /* storage blocked */ }
$("#userName").addEventListener("change", () => { try { localStorage.setItem("pl_user", userName()); } catch (e) { /* ignore */ } });

async function api(method, path, body) {
  if (window.PrideLaunchAPI) return window.PrideLaunchAPI(method, path, body);
  const opts = { method, headers: { "X-User": encodeURIComponent(userName()) } };
  if (body instanceof FormData) opts.body = body;
  else if (body !== undefined) { opts.body = JSON.stringify(body); opts.headers["Content-Type"] = "application/json"; }
  const res = await fetch("/api" + path, opts);
  if (res.status === 204) return null;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = Array.isArray(data.detail) ? data.detail.map((d) => d.msg).join("; ") : data.detail;
    throw new Error(detail || `Request failed (${res.status})`);
  }
  return data;
}

function toast(text) {
  const t = $("#toast");
  t.textContent = text; t.classList.add("show");
  clearTimeout(toast.timer); toast.timer = setTimeout(() => t.classList.remove("show"), 3500);
}

async function run(fn) {
  try { await fn(); } catch (e) { toast(e.message); }
}

// ---------- projects & readiness ----------
async function loadProjects(selectId) {
  const projects = await api("GET", "/projects");
  const sel = $("#projectSelect");
  sel.innerHTML = projects.map((p) => `<option value="${p.id}">${esc(p.client_name)} · ${esc(p.erp_module)}</option>`).join("");
  if (!projects.length) { projectId = null; return; }
  projectId = selectId ?? (projects.some((p) => p.id === projectId) ? projectId : projects[0].id);
  sel.value = projectId;
  await refreshAll();
}

async function refreshAll() {
  if (!projectId) return;
  await Promise.all([loadReadiness(), loadDatasets(), loadUat(), loadMilestones(), loadDefects(), loadAudit()]);
}

async function loadReadiness() {
  const p = await api("GET", `/projects/${projectId}`);
  const r = p.readiness;
  $("#requiredInput").value = p.required_datasets;
  $("#scoreText").textContent = r.score;
  const bar = $("#gaugeBar");
  bar.style.strokeDashoffset = 326.7 * (1 - r.score / 100);
  bar.style.stroke = r.can_go_live ? "var(--ok)" : r.score >= 60 ? "var(--warn)" : "var(--bad)";
  const gate = $("#gateText");
  gate.className = "gate " + (r.can_go_live ? "ok" : "bad");
  gate.textContent = r.can_go_live
    ? `Ready for go-live (gate is ${r.gate})`
    : `Not ready: needs ${r.gate}, short by ${(r.gate - r.score).toFixed(1)} points`;
  const pt = r.parts;
  const pct = (d, t) => (t === 0 ? 100 : (100 * d) / t);
  const defectPct = 100 * (1 - Math.min(1, pt.critical_defects.open / pt.critical_defects.cap));
  const rows = [
    ["Data migration (40%)", `${pt.migration.done} / ${pt.migration.total} datasets approved`, pct(pt.migration.done, pt.migration.total)],
    ["UAT (30%)", `${pt.uat.done} / ${pt.uat.total} cases passed`, pct(pt.uat.done, pt.uat.total)],
    ["Milestones (20%)", `${pt.milestones.done} / ${pt.milestones.total} signed off`, pct(pt.milestones.done, pt.milestones.total)],
    ["Critical defects (10%)", `${pt.critical_defects.open} open`, defectPct],
  ];
  $("#parts").innerHTML = rows.map(([name, detail, v]) =>
    `<div class="part"><label><span>${name}</span><span>${detail}</span></label>
     <div class="meter"><div style="width:${v}%"></div></div></div>`).join("");
  $("#goLiveMsg").textContent = "";
}

// ---------- datasets ----------
async function loadDatasets() {
  const list = await api("GET", `/projects/${projectId}/datasets`);
  $("#datasetTable tbody").innerHTML = list.map((d) => `
    <tr>
      <td>${d.id}</td><td>${esc(d.name)}</td><td>${esc(d.filename)}</td><td>${d.row_count}</td>
      <td>${d.error_count}</td><td><span class="pill ${d.status}">${d.status}</span></td>
      <td class="actions-cell">
        <button class="btn sm" data-view="${d.id}">View</button>
        <button class="btn sm primary" data-approve="${d.id}" ${d.status === "Validated" ? "" : "disabled"}>Approve</button>
        <button class="btn sm" data-export="${d.id}" ${d.status === "Approved" ? "" : "disabled"}>Export</button>
        ${d.status !== "Approved" ? `<button class="btn sm ghost" data-delete="${d.id}">Delete</button>` : ""}
      </td>
    </tr>`).join("") || `<tr><td colspan="7" class="hint">No datasets yet. Upload a file above.</td></tr>`;
}

function renderErrors(errors) {
  return `<ul>${errors.map((e) =>
    `<li><b>${esc(e.rule)}</b>${e.row ? ` · row ${e.row}` : ""}: ${esc(e.message)}</li>`).join("")}</ul>`;
}

async function viewDataset(id) {
  const d = await api("GET", `/datasets/${id}`);
  $("#detailTitle").textContent = `${d.name} · ${d.filename}`;
  const errorRows = new Set(d.errors.filter((e) => e.row).map((e) => e.row));
  const table = d.preview.length ? `
    <div class="scroll"><table class="grid"><thead><tr><th>Row</th>${d.columns.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead>
    <tbody>${d.preview.map((r, i) => `<tr class="${errorRows.has(i + 2) ? "has-error" : ""}"><td>${i + 2}</td>${
      d.columns.map((c) => `<td>${esc(r[c])}</td>`).join("")}</tr>`).join("")}</tbody></table></div>
    ${d.row_count > d.preview.length ? `<p class="hint">Showing first ${d.preview.length} of ${d.row_count} rows.</p>` : ""}` : "";
  $("#detailBody").innerHTML = `
    <p><span class="pill ${d.status}">${d.status}</span> ${d.row_count} rows
      ${d.approved_by ? ` · approved by ${esc(d.approved_by)} on ${fmtTime(d.approved_at)}` : ""}</p>
    ${d.errors.length ? `<div class="result bad"><b>${d.errors.length} validation error(s)</b>${renderErrors(d.errors)}</div>`
                      : `<div class="result ok"><b>All rules passed.</b></div>`}
    ${table}`;
  $("#detailDialog").showModal();
}

async function exportDataset(id) {
  if (window.PrideLaunchAPI) {
    const { filename, text } = await window.PrideLaunchAPI("EXPORT", `/datasets/${id}/export`);
    saveBlob(new Blob([text], { type: "text/csv" }), filename);
    $("#detailTitle").textContent = filename;
    $("#detailBody").innerHTML = `<p class="hint">PrideERP import file. If your browser blocked the download, copy it from here.</p>
      <div class="row"><button class="btn primary" id="copyCsv">Copy CSV</button></div><pre class="csv">${esc(text)}</pre>`;
    $("#copyCsv").onclick = () => navigator.clipboard.writeText(text).then(() => toast("Copied"), () => toast("Copy blocked: select the text instead"));
    $("#detailDialog").showModal();
    return loadAudit();
  }
  const res = await fetch(`/api/datasets/${id}/export`);
  if (!res.ok) throw new Error((await res.json()).detail);
  const name = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") || "")?.[1] || "prideerp_import.csv";
  saveBlob(await res.blob(), name);
  await loadAudit();
}

function saveBlob(blob, name) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob); a.download = name;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  toast(`Exported ${name}`);
}

async function uploadFile(file, name) {
  const fd = new FormData();
  fd.append("file", file); fd.append("name", name);
  let out;
  try {
    out = await api("POST", `/projects/${projectId}/datasets`, fd);
  } catch (e) {
    $("#uploadResult").innerHTML = `<div class="result bad"><b>${esc(e.message)}</b></div>`;
    return;
  }
  $("#uploadResult").innerHTML = out.errors.length
    ? `<div class="result bad"><b>${esc(file.name)}: ${out.errors.length} error(s), dataset stays Rejected.</b> Fix the file and upload it again.${renderErrors(out.errors)}</div>`
    : `<div class="result ok"><b>${esc(file.name)}: ${out.row_count} rows, 0 errors.</b> Dataset is Validated: click Approve below.</div>`;
  await refreshAll();
}

$("#uploadForm").addEventListener("submit", (ev) => {
  ev.preventDefault();
  run(async () => {
    const file = $("#fileInput").files[0];
    if (!file) return;
    await uploadFile(file, $("#datasetName").value);
    $("#fileInput").value = "";
  });
});

document.querySelectorAll("[data-sample]").forEach((b) => b.addEventListener("click", () => run(async () => {
  const name = b.dataset.sample;
  const text = window.PrideLaunchSamples ? window.PrideLaunchSamples[name]
    : await (await fetch(`/static/samples/${name}`)).text();
  await uploadFile(new File([text], name, { type: "text/csv" }), $("#datasetName").value || "Chart of Accounts");
})));

$("#datasetTable").addEventListener("click", (ev) => {
  const b = ev.target.closest("button");
  if (!b) return;
  run(async () => {
    if (b.dataset.view) return viewDataset(b.dataset.view);
    if (b.dataset.export) return exportDataset(b.dataset.export);
    if (b.dataset.approve) {
      await api("POST", `/datasets/${b.dataset.approve}/approve`, { approved_by: userName() });
      toast(`Dataset approved by ${userName()}`);
      $("#uploadResult").innerHTML = "";
    }
    if (b.dataset.delete) {
      await api("DELETE", `/datasets/${b.dataset.delete}`);
      toast("Dataset deleted");
    }
    await refreshAll();
  });
});

$("#requiredInput").addEventListener("change", (ev) => run(async () => {
  await api("PATCH", `/projects/${projectId}`, { required_datasets: Number(ev.target.value) });
  await refreshAll();
}));

// ---------- UAT ----------
async function loadUat() {
  const list = await api("GET", `/projects/${projectId}/uat`);
  const passed = list.filter((u) => u.status === "Passed").length;
  const failed = list.filter((u) => u.status === "Failed").length;
  $("#uatSummary").textContent = `${list.length} cases: ${passed} passed, ${failed} failed, ${list.length - passed - failed} pending.`;
  $("#uatTable tbody").innerHTML = list.map((u, i) => `
    <tr><td>${i + 1}</td><td>${esc(u.title)}</td><td><span class="pill ${u.status}">${u.status}</span></td>
      <td class="actions-cell">${["Passed", "Failed", "Pending"].filter((s) => s !== u.status)
        .map((s) => `<button class="btn sm" data-uat="${u.id}" data-status="${s}">${s}</button>`).join("")}</td></tr>`).join("")
    || `<tr><td colspan="4" class="hint">No UAT cases yet.</td></tr>`;
}

$("#uatForm").addEventListener("submit", (ev) => {
  ev.preventDefault();
  run(async () => {
    await api("POST", `/projects/${projectId}/uat`, { title: $("#uatTitle").value });
    $("#uatTitle").value = "";
    await refreshAll();
  });
});

$("#uatTable").addEventListener("click", (ev) => {
  const b = ev.target.closest("button[data-uat]");
  if (b) run(async () => { await api("PATCH", `/uat/${b.dataset.uat}`, { status: b.dataset.status }); await refreshAll(); });
});

// ---------- milestones ----------
async function loadMilestones() {
  const list = await api("GET", `/projects/${projectId}/milestones`);
  $("#msTable tbody").innerHTML = list.map((m, i) => `
    <tr><td>${i + 1}</td><td>${esc(m.name)}</td><td>${esc(m.signed_by || "")}</td><td>${fmtTime(m.signed_at)}</td>
      <td class="actions-cell">${m.signed_at ? `<span class="pill Signed">Signed</span>`
        : `<button class="btn sm primary" data-sign="${m.id}">Sign off</button>`}</td></tr>`).join("")
    || `<tr><td colspan="5" class="hint">No milestones yet.</td></tr>`;
}

$("#msForm").addEventListener("submit", (ev) => {
  ev.preventDefault();
  run(async () => {
    await api("POST", `/projects/${projectId}/milestones`, { name: $("#msName").value });
    $("#msName").value = "";
    await refreshAll();
  });
});

$("#msTable").addEventListener("click", (ev) => {
  const b = ev.target.closest("button[data-sign]");
  if (!b) return;
  run(async () => { await api("POST", `/milestones/${b.dataset.sign}/sign`, { signed_by: userName() }); await refreshAll(); });
});

// ---------- defects ----------
async function loadDefects() {
  const list = await api("GET", `/projects/${projectId}/defects`);
  $("#defectTable tbody").innerHTML = list.map((d, i) => `
    <tr><td>${i + 1}</td><td>${esc(d.title)}</td><td><span class="pill ${d.severity}">${d.severity}</span></td>
      <td><span class="pill ${d.is_open ? "Open" : "Closed"}">${d.is_open ? "Open" : "Closed"}</span></td>
      <td class="actions-cell">${d.is_open ? `<button class="btn sm" data-close="${d.id}">Close</button>` : ""}</td></tr>`).join("")
    || `<tr><td colspan="5" class="hint">No defects logged.</td></tr>`;
}

$("#defectForm").addEventListener("submit", (ev) => {
  ev.preventDefault();
  run(async () => {
    await api("POST", `/projects/${projectId}/defects`, { title: $("#defectTitle").value, severity: $("#defectSeverity").value });
    $("#defectTitle").value = "";
    await refreshAll();
  });
});

$("#defectTable").addEventListener("click", (ev) => {
  const b = ev.target.closest("button[data-close]");
  if (b) run(async () => { await api("POST", `/defects/${b.dataset.close}/close`); await refreshAll(); });
});

// ---------- audit ----------
async function loadAudit() {
  const list = await api("GET", `/projects/${projectId}/audit`);
  $("#auditTable tbody").innerHTML = list.map((a) => `
    <tr><td>${fmtTime(a.at)}</td><td>${esc(a.actor)}</td><td><code>${esc(a.action)}</code></td><td>${esc(a.detail)}</td></tr>`).join("");
}

// ---------- go-live, tabs, dialogs ----------
$("#goLiveBtn").addEventListener("click", async () => {
  const msg = $("#goLiveMsg");
  try {
    const out = await api("POST", `/projects/${projectId}/go-live`);
    msg.className = "msg ok"; msg.textContent = out.message;
  } catch (e) {
    msg.className = "msg bad"; msg.textContent = e.message;
  }
  await loadAudit();
});

document.querySelectorAll(".tab").forEach((t) => t.addEventListener("click", () => {
  document.querySelectorAll(".tab").forEach((x) => x.classList.toggle("active", x === t));
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("hidden", p.id !== `tab-${t.dataset.tab}`));
}));

$("#projectSelect").addEventListener("change", (ev) => { projectId = Number(ev.target.value); run(refreshAll); });
$("#closeDetail").addEventListener("click", () => $("#detailDialog").close());
$("#newProjectBtn").addEventListener("click", () => $("#projectDialog").showModal());
$("#projectDialog").addEventListener("close", () => {
  if ($("#projectDialog").returnValue !== "ok") return;
  run(async () => {
    const p = await api("POST", "/projects", {
      client_name: $("#pClient").value, erp_module: $("#pModule").value || "Accounts",
      required_datasets: Number($("#pRequired").value || 0),
    });
    $("#pClient").value = "";
    await loadProjects(p.id);
    toast(`Project "${p.client_name}" created`);
  });
});

run(() => loadProjects());
