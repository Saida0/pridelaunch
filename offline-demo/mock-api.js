// In-browser copy of the PrideLaunch API, used only by the offline demo page.
// It mirrors app/main.py, app/rules/master_data_rules.py, app/services/readiness_service.py
// and app/services/validation_service.py so the page works with no server. Data lives in memory.
"use strict";
(() => {
  const BIN_LENGTH = 13, MAX_UPLOAD_BYTES = 10 * 1024 * 1024, MAX_UPLOAD_ROWS = 50000;
  const GO_LIVE_MIN_SCORE = 85, CRITICAL_DEFECT_CAP = 5;

  class HttpError extends Error {}
  const fail = (msg) => { throw new HttpError(msg); };
  const now = () => new Date().toISOString();

  // ----- rules (BR-04, BR-05, BR-06, FR-08) -----
  const isValidBin = (v) => {
    if (v == null || String(v).trim() === "") return true;
    const c = String(v).trim().replace(/-/g, "");
    return c.length === BIN_LENGTH && /^\d+$/.test(c);
  };
  const findDuplicateCodes = (codes) => {
    const seen = new Set(), dups = [];
    for (const code of codes) {
      const k = String(code).trim().toUpperCase();
      if (seen.has(k) && !dups.includes(k)) dups.push(k);
      seen.add(k);
    }
    return dups;
  };
  const findOrphanAccounts = (rows) => {
    const codes = new Set(rows.map((r) => String(r.code).trim().toUpperCase()));
    return rows.filter((r) => r.parent_code && !codes.has(String(r.parent_code).trim().toUpperCase())).map((r) => r.code);
  };
  const SCALE = 8;
  const toScaled = (v) => {
    const s = String(v).replace(/,/g, "").trim();
    const m = /^([+-]?)(\d*)(?:\.(\d*))?$/.exec(s);
    if (!m || (m[2] === "" && !m[3])) throw new Error(`not a number: '${v}'`);
    const n = BigInt((m[2] || "0") + (m[3] || "").padEnd(SCALE, "0").slice(0, SCALE));
    if (m[1] === "-" && n > 0n) throw new Error(`negative amount: '${v}'`);
    return n;
  };
  const isBalanced = (debits, credits) => {
    const total = (vs) => vs.reduce((a, v) => a + toScaled(v), 0n);
    return total(debits) === total(credits);
  };
  const checkUpload = (filename, size, rowCount) => {
    const ext = filename.includes(".") ? filename.slice(filename.lastIndexOf(".")).toLowerCase() : "";
    if (![".xlsx", ".csv"].includes(ext)) fail(`Upload rejected: file type ${ext || "(none)"} is not allowed`);
    if (size <= 0) fail("Upload rejected: file is empty");
    if (size > MAX_UPLOAD_BYTES) fail("Upload rejected: file is larger than 10 MB");
    if (rowCount > MAX_UPLOAD_ROWS) fail("Upload rejected: file has more than 50,000 rows");
  };

  // ----- readiness (FR-16, BR-03) -----
  const ratio = (d, t) => (t === 0 ? 1 : d / t);
  const calculateReadiness = (x) => {
    const m = ratio(x.approved_datasets, x.required_datasets), u = ratio(x.uat_passed, x.uat_total);
    const s = ratio(x.milestones_signed, x.milestones_due);
    const d = 1 - Math.min(1, x.open_critical_defects / CRITICAL_DEFECT_CAP);
    return Math.round((40 * m + 30 * u + 20 * s + 10 * d) * 10) / 10;
  };

  // ----- file parsing -----
  function parseCsv(text) {
    const out = []; let row = [], field = "", q = false;
    for (let i = 0; i < text.length; i++) {
      const c = text[i];
      if (q) {
        if (c === '"' && text[i + 1] === '"') { field += '"'; i++; }
        else if (c === '"') q = false;
        else field += c;
      } else if (c === '"') q = true;
      else if (c === ",") { row.push(field); field = ""; }
      else if (c === "\n" || c === "\r") {
        if (c === "\r" && text[i + 1] === "\n") i++;
        row.push(field); out.push(row); row = []; field = "";
      } else field += c;
    }
    if (field !== "" || row.length) { row.push(field); out.push(row); }
    return out.filter((r) => r.some((v) => v.trim() !== ""));
  }
  async function readRows(file) {
    let table;
    if (file.name.toLowerCase().endsWith(".csv")) {
      table = parseCsv((await file.text()).replace(/^﻿/, ""));
    } else {
      if (!window.XLSX) fail("Excel reading needs an internet connection in this demo; use a CSV file");
      const wb = window.XLSX.read(await file.arrayBuffer(), { type: "array" });
      table = window.XLSX.utils.sheet_to_json(wb.Sheets[wb.SheetNames[0]], { header: 1, raw: false, defval: "" })
        .map((r) => r.map((v) => String(v))).filter((r) => r.some((v) => v.trim() !== ""));
    }
    if (!table.length) return [];
    const head = table[0].map((h) => h.trim().toLowerCase());
    return table.slice(1).map((r) => Object.fromEntries(head.map((h, i) => [h, (r[i] ?? "").trim()])));
  }
  function validateRows(rows) {
    const errors = [];
    const add = (rule, message, row = null, field = null) => errors.push({ rule, row, field, message });
    if (!rows.length) { add("FR-08", "File has no data rows"); return errors; }
    const cols = new Set(Object.keys(rows[0]));
    const missing = ["code", "name"].filter((c) => !cols.has(c));
    if (missing.length) { add("FR-08", `Missing required column(s): ${missing.join(", ")}`); return errors; }
    rows.forEach((r, i) => { if (!String(r.code || "").trim()) add("BR-04", "Account code is empty", i + 2, "code"); });
    const coded = rows.filter((r) => String(r.code || "").trim());
    for (const dup of findDuplicateCodes(coded.map((r) => r.code))) {
      const lines = rows.map((r, i) => (String(r.code || "").trim().toUpperCase() === dup ? i + 2 : 0)).filter(Boolean);
      add("BR-04", `Duplicate account code ${dup} (rows ${lines.join(", ")})`, lines[lines.length - 1], "code");
    }
    if (cols.has("parent_code")) {
      for (const code of findOrphanAccounts(coded)) {
        const line = rows.findIndex((r) => r.code === code) + 2;
        add("BR-04", `Parent account ${rows[line - 2].parent_code} not found for ${code}`, line, "parent_code");
      }
    }
    if (cols.has("bin")) {
      rows.forEach((r, i) => { if (!isValidBin(r.bin)) add("BR-05", `BIN must be 13 digits: ${r.code} has '${r.bin}'`, i + 2, "bin"); });
    }
    if (cols.has("debit") && cols.has("credit")) {
      try {
        if (!isBalanced(rows.map((r) => r.debit || "0"), rows.map((r) => r.credit || "0")))
          add("BR-06", "Opening balance not balanced: total debit is not equal to total credit");
      } catch (e) { add("BR-06", `Bad amount: ${e.message}`); }
    }
    return errors;
  }

  // ----- in-memory database -----
  const db = { projects: [], datasets: [], uat: [], milestones: [], defects: [], audit: [] };
  let nextId = 1;
  const id = () => nextId++;
  const user = () => document.querySelector("#userName")?.value.trim() || "consultant";
  const audit = (pid, action, detail = "", actor) =>
    db.audit.push({ id: id(), project_id: pid, actor: actor || user(), action, detail, at: now() });
  const getP = (pid) => db.projects.find((p) => p.id === pid) || fail(`Project ${pid} not found`);
  const find = (list, oid, what) => db[list].find((x) => x.id === oid) || fail(`${what} ${oid} not found`);

  function readiness(p) {
    const approved = new Set(db.datasets.filter((d) => d.project_id === p.id && d.status === "Approved").map((d) => d.name.trim().toLowerCase()));
    const a = Math.min(approved.size, p.required_datasets);
    const uat = db.uat.filter((u) => u.project_id === p.id), due = db.milestones.filter((m) => m.project_id === p.id && m.due);
    const passed = uat.filter((u) => u.status === "Passed").length, signed = due.filter((m) => m.signed_at).length;
    const critical = db.defects.filter((d) => d.project_id === p.id && d.is_open && d.severity === "Critical").length;
    const inputs = { approved_datasets: a, required_datasets: p.required_datasets, uat_passed: passed, uat_total: uat.length,
      milestones_signed: signed, milestones_due: due.length, open_critical_defects: critical };
    const score = calculateReadiness(inputs);
    return { score, can_go_live: score >= GO_LIVE_MIN_SCORE, gate: GO_LIVE_MIN_SCORE, inputs,
      parts: { migration: { weight: 40, done: a, total: p.required_datasets }, uat: { weight: 30, done: passed, total: uat.length },
        milestones: { weight: 20, done: signed, total: due.length }, critical_defects: { weight: 10, open: critical, cap: 5 } } };
  }
  const projectDict = (p) => ({ ...p, readiness: readiness(p) });
  const summary = (d) => ({ id: d.id, project_id: d.project_id, name: d.name, filename: d.filename, status: d.status,
    row_count: d.row_count, error_count: d.errors.length, uploaded_at: d.uploaded_at, approved_by: d.approved_by, approved_at: d.approved_at });
  const toCsv = (cols, rows) => [cols, ...rows.map((r) => cols.map((c) => r[c] ?? ""))]
    .map((r) => r.map((v) => (/[",\n]/.test(v) ? `"${String(v).replace(/"/g, '""')}"` : v)).join(",")).join("\r\n") + "\r\n";

  // seed: same sample project as the real app
  (() => {
    const p = { id: id(), client_name: "Demo Client Ltd", erp_module: "Accounts", required_datasets: 6, created_at: now() };
    db.projects.push(p);
    for (const n of ["Customers", "Suppliers", "Items", "Warehouses", "Employees"])
      db.datasets.push({ id: id(), project_id: p.id, name: n, filename: `${n.toLowerCase()}.xlsx`, status: "Approved", row_count: 0,
        columns: ["code", "name"], rows: [], errors: [], uploaded_at: now(), approved_by: "Consultant", approved_at: now() });
    for (let i = 0; i < 50; i++) db.uat.push({ id: id(), project_id: p.id, title: `UAT-${String(i + 1).padStart(2, "0")}`, status: i < 40 ? "Passed" : "Pending" });
    ["Kick-off", "Data templates agreed", "Data migration complete", "UAT sign-off"].forEach((n, i) =>
      db.milestones.push({ id: id(), project_id: p.id, name: n, due: true, signed_by: i < 3 ? "Client PM" : null, signed_at: i < 3 ? now() : null }));
    audit(p.id, "project.created", "Demo Client Ltd (sample data)", "system");
  })();

  const routes = [
    ["GET", /^\/projects$/, () => db.projects.map(projectDict)],
    ["POST", /^\/projects$/, (_, b) => {
      if (!b.client_name?.trim()) fail("Client name is required");
      const p = { id: id(), client_name: b.client_name.trim(), erp_module: b.erp_module || "Accounts", required_datasets: b.required_datasets ?? 6, created_at: now() };
      db.projects.push(p); audit(p.id, "project.created", p.client_name); return projectDict(p);
    }],
    ["GET", /^\/projects\/(\d+)$/, ([pid]) => projectDict(getP(pid))],
    ["PATCH", /^\/projects\/(\d+)$/, ([pid], b) => {
      const p = getP(pid);
      if (!(b.required_datasets >= 0 && b.required_datasets <= 100)) fail("Required datasets must be 0 to 100");
      p.required_datasets = b.required_datasets; audit(p.id, "project.updated", `required datasets = ${b.required_datasets}`); return projectDict(p);
    }],
    ["POST", /^\/projects\/(\d+)\/go-live$/, ([pid]) => {
      const r = readiness(getP(pid));
      if (!r.can_go_live) { audit(pid, "golive.refused", `score ${r.score.toFixed(1)} < ${GO_LIVE_MIN_SCORE}`); fail(`Go-live blocked: score ${r.score.toFixed(1)} is below ${GO_LIVE_MIN_SCORE}`); }
      audit(pid, "golive.approved", `score ${r.score.toFixed(1)}`); return { message: `Go-live approved with score ${r.score.toFixed(1)}`, readiness: r };
    }],
    ["GET", /^\/projects\/(\d+)\/audit$/, ([pid]) => db.audit.filter((a) => a.project_id === pid).slice(-200).reverse()],
    ["GET", /^\/projects\/(\d+)\/datasets$/, ([pid]) => db.datasets.filter((d) => d.project_id === pid).sort((a, b) => b.id - a.id).map(summary)],
    ["POST", /^\/projects\/(\d+)\/datasets$/, async ([pid], fd) => {
      getP(pid);
      const file = fd.get("file"), name = String(fd.get("name") || "").trim() || "Dataset";
      let rows = [];
      try {
        const ext = file.name.toLowerCase();
        if ((ext.endsWith(".csv") || ext.endsWith(".xlsx")) && file.size > 0 && file.size <= MAX_UPLOAD_BYTES) rows = await readRows(file);
        checkUpload(file.name, file.size, rows.length);
      } catch (e) { audit(pid, "dataset.rejected_upload", `${file.name}: ${e.message}`); throw e; }
      const errors = validateRows(rows);
      const d = { id: id(), project_id: pid, name, filename: file.name, status: errors.length ? "Rejected" : "Validated", row_count: rows.length,
        columns: rows.length ? Object.keys(rows[0]) : [], rows, errors, uploaded_at: now(), approved_by: null, approved_at: null };
      db.datasets.push(d); audit(pid, "dataset.uploaded", `${name} (${file.name}): ${rows.length} rows, ${errors.length} errors`);
      return { ...summary(d), errors };
    }],
    ["GET", /^\/datasets\/(\d+)$/, ([did]) => { const d = find("datasets", did, "Dataset"); return { ...summary(d), columns: d.columns, errors: d.errors, preview: d.rows.slice(0, 50) }; }],
    ["POST", /^\/datasets\/(\d+)\/approve$/, ([did], b) => {
      const d = find("datasets", did, "Dataset");
      if (d.status === "Approved") fail("Dataset is already approved");
      if (d.errors.length) fail(`Dataset has ${d.errors.length} validation error(s); fix the file and upload again`);
      Object.assign(d, { status: "Approved", approved_by: b.approved_by || "Consultant", approved_at: now() });
      audit(d.project_id, "dataset.approved", d.name, d.approved_by); return summary(d);
    }],
    ["EXPORT", /^\/datasets\/(\d+)\/export$/, ([did]) => {
      const d = find("datasets", did, "Dataset");
      if (d.status !== "Approved") fail("Only approved datasets can be exported");
      audit(d.project_id, "dataset.exported", d.name);
      const slug = d.name.toLowerCase().replace(/[^a-z0-9]/g, "_").replace(/^_+|_+$/g, "") || "dataset";
      return { filename: `prideerp_import_${slug}.csv`, text: toCsv(d.columns, d.rows) };
    }],
    ["DELETE", /^\/datasets\/(\d+)$/, ([did]) => {
      const d = find("datasets", did, "Dataset");
      if (d.status === "Approved") fail("Approved datasets cannot be deleted");
      audit(d.project_id, "dataset.deleted", d.name); db.datasets = db.datasets.filter((x) => x !== d); return null;
    }],
    ["GET", /^\/projects\/(\d+)\/uat$/, ([pid]) => db.uat.filter((u) => u.project_id === pid)],
    ["POST", /^\/projects\/(\d+)\/uat$/, ([pid], b) => { getP(pid); const u = { id: id(), project_id: pid, title: b.title, status: "Pending" }; db.uat.push(u); audit(pid, "uat.added", b.title); return u; }],
    ["PATCH", /^\/uat\/(\d+)$/, ([uid], b) => { const u = find("uat", uid, "UatCase"); u.status = b.status; audit(u.project_id, "uat.updated", `${u.title}: ${b.status}`); return u; }],
    ["GET", /^\/projects\/(\d+)\/milestones$/, ([pid]) => db.milestones.filter((m) => m.project_id === pid)],
    ["POST", /^\/projects\/(\d+)\/milestones$/, ([pid], b) => { getP(pid); const m = { id: id(), project_id: pid, name: b.name, due: true, signed_by: null, signed_at: null }; db.milestones.push(m); audit(pid, "milestone.added", b.name); return m; }],
    ["POST", /^\/milestones\/(\d+)\/sign$/, ([mid], b) => {
      const m = find("milestones", mid, "Milestone");
      if (m.signed_at) fail("Milestone is already signed off");
      Object.assign(m, { signed_by: b.signed_by, signed_at: now() }); audit(m.project_id, "milestone.signed", m.name, b.signed_by); return m;
    }],
    ["GET", /^\/projects\/(\d+)\/defects$/, ([pid]) => db.defects.filter((d) => d.project_id === pid)],
    ["POST", /^\/projects\/(\d+)\/defects$/, ([pid], b) => { getP(pid); const d = { id: id(), project_id: pid, title: b.title, severity: b.severity, is_open: true }; db.defects.push(d); audit(pid, "defect.opened", `[${b.severity}] ${b.title}`); return d; }],
    ["POST", /^\/defects\/(\d+)\/close$/, ([did]) => { const d = find("defects", did, "Defect"); d.is_open = false; audit(d.project_id, "defect.closed", d.title); return d; }],
  ];

  window.PrideLaunchAPI = async (method, path, body) => {
    for (const [m, re, fn] of routes) {
      const match = m === method && re.exec(path);
      if (match) return JSON.parse(JSON.stringify(await fn(match.slice(1).map(Number), body ?? {}) ?? null));
    }
    throw new Error(`No route for ${method} ${path}`);
  };
  window.PrideLaunchSamples = {
    "coa_with_errors.csv": "__COA_WITH_ERRORS__",
    "coa_clean.csv": "__COA_CLEAN__",
  };
})();
