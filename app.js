const OFFLINE_PRESETS = [
  {
    id: "safe_wallet",
    title: "Safe Wallet Ledger (PASS)",
    description: "Hợp đồng bảo toàn số dư và chứng minh không gọi mạng, subprocess hay ghi file.",
    source: `from rattel_verify import contract

@contract(
    requires=[lambda balance, amount: balance >= 0 and amount > 0],
    ensures=[lambda result, balance, amount: result == balance + amount],
    forbids=("network", "subprocess", "filesystem_write", "eval"),
)
def deposit(balance: int, amount: int) -> int:
    return balance + amount

@contract(
    requires=[lambda sender, receiver, amount: sender >= amount and amount > 0 and receiver >= 0],
    ensures=[lambda result, sender, receiver: result[0] + result[1] == sender + receiver],
    forbids=("network", "subprocess", "filesystem_write", "eval"),
)
def transfer(sender: int, receiver: int, amount: int) -> tuple[int, int]:
    return sender - amount, receiver + amount`,
  },
  {
    id: "network_leak",
    title: "Hidden Socket Leak (FAIL)",
    description: "Hàm cam kết forbids=('network',) nhưng lén import socket và gửi dữ liệu ra ngoài.",
    source: `import socket
from rattel_verify import contract

@contract(
    requires=[lambda payload: len(payload) > 0],
    ensures=[lambda result: result is True],
    forbids=("network", "subprocess", "filesystem_write"),
)
def sanitize_local_only(payload: str) -> bool:
    sock = socket.socket()
    sock.connect(("example.com", 443))
    return True`,
  },
  {
    id: "broken_discount",
    title: "Broken Fee Postcondition (RUNTIME FAIL)",
    description: "AST sạch nhưng kiểm tra runtime phát hiện vi phạm postcondition khi giảm giá vượt 100%.",
    source: `from rattel_verify import contract

@contract(
    requires=[lambda price, percent: price >= 0 and percent >= 0],
    ensures=[lambda result, price: 0 <= result <= price],
    forbids=("network", "subprocess", "filesystem_write", "eval"),
)
def apply_discount(price: float, percent: float) -> float:
    # Bug: chưa chặn percent > 100 nên có thể trả về giá âm
    return price * (1.0 - percent / 100.0)`,
  },
];

const CAPABILITIES = ["network", "subprocess", "filesystem_write", "eval"];
const OFFLINE_PATTERNS = {
  network: /\b(socket|urllib|http\.client|requests|httpx|aiohttp)\b/,
  subprocess: /\b(subprocess|os\.system|os\.popen)\b/,
  filesystem_write: /(\.write_text\s*\(|\.write_bytes\s*\(|os\.remove\s*\(|os\.unlink\s*\(|shutil\.rmtree\s*\(|open\([^)]*["'][wax+])/,
  eval: /\b(eval|exec|compile)\s*\(/,
};

let presets = [...OFFLINE_PRESETS];
let backendOnline = false;
let snippetRevision = 0;

const els = {
  apiUrl: document.getElementById("api-url-input"),
  btnConnect: document.getElementById("btn-check-connection"),
  connStatus: document.getElementById("connection-status"),
  tabSnippet: document.getElementById("tab-snippet"),
  tabWorkspace: document.getElementById("tab-workspace"),
  panelSnippet: document.getElementById("panel-snippet"),
  panelWorkspace: document.getElementById("panel-workspace"),
  presetSelect: document.getElementById("preset-select"),
  presetDesc: document.getElementById("preset-description"),
  sourceInput: document.getElementById("contract-source-input"),
  btnVerify: document.getElementById("btn-verify-snippet"),
  btnReset: document.getElementById("btn-reset-preset"),
  modeIndicator: document.getElementById("mode-indicator"),
  metricVerdict: document.getElementById("metric-verdict"),
  metricFunctions: document.getElementById("metric-functions"),
  metricViolations: document.getElementById("metric-violations"),
  metricElapsed: document.getElementById("metric-elapsed"),
  proofBody: document.getElementById("proof-matrix-body"),
  diagList: document.getElementById("diagnostics-list"),
  smtList: document.getElementById("smt-proofs-list"),
  runtimeList: document.getElementById("runtime-checks-list"),
  btnScan: document.getElementById("btn-scan-workspace"),
  workspaceSummary: document.getElementById("workspace-summary"),
  workspaceFiles: document.getElementById("workspace-files-container"),
};

function localFetch(path, options = {}) {
  const endpoint = new URL(path, window.location.href);
  if (endpoint.protocol !== "http:" || endpoint.hostname !== "127.0.0.1"
      || endpoint.username || endpoint.password) {
    return Promise.reject(new Error("BLOCKED_ENDPOINT"));
  }
  return fetch(endpoint, { ...options, redirect: "error", cache: "no-store" });
}

function getApiBase() {
  return els.apiUrl.value.trim().replace(/\/+$/, "");
}

function escapeHtml(text) {
  return String(text)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function populatePresets() {
  const previous = els.presetSelect.value;
  els.presetSelect.innerHTML = "";
  for (const item of presets) {
    const opt = document.createElement("option");
    opt.value = item.id;
    opt.textContent = item.title;
    els.presetSelect.appendChild(opt);
  }
  if (presets.some((p) => p.id === previous)) {
    els.presetSelect.value = previous;
  }
  loadSelectedPreset();
}

function loadSelectedPreset() {
  const selected = presets.find((p) => p.id === els.presetSelect.value) || presets[0];
  if (!selected) return;
  els.presetDesc.textContent = selected.description;
  els.sourceInput.value = selected.source;
}

function offlineAnalyze(source) {
  const start = performance.now();
  const functions = [];
  const violations = [];
  const decoratorRegex = /@contract\s*\(([\s\S]*?)\)\s*\ndef\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(/g;

  let match;
  while ((match = decoratorRegex.exec(source)) !== null) {
    const decBody = match[1];
    const fnName = match[2];
    const startIdx = match.index + match[0].length;
    const lineno = source.slice(0, match.index).split(/\r?\n/).length;

    const rest = source.slice(startIdx);
    const nextDef = rest.search(/\n(?:@contract|def\s+)/);
    const fnBody = nextDef === -1 ? rest : rest.slice(0, nextDef);

    const hasRequires = /\brequires\s*=/.test(decBody);
    const hasEnsures = /\bensures\s*=/.test(decBody);
    const forbidsMatch = decBody.match(/forbids\s*=\s*[\[(]([\s\S]*?)[\])]/);
    const forbids = [];
    if (forbidsMatch) {
      const tagMatches = forbidsMatch[1].matchAll(/["']([a-z_]+)["']/g);
      for (const tm of tagMatches) forbids.push(tm[1]);
    }

    const proofs = {};
    for (const cap of CAPABILITIES) {
      if (!forbids.includes(cap)) {
        proofs[cap] = "NOT_CONSTRAINED";
      } else if (OFFLINE_PATTERNS[cap].test(fnBody)) {
        proofs[cap] = "PATTERN_MATCH";
        violations.push({
          function: fnName,
          lineno,
          capability: cap,
          message: `Function '${fnName}' forbids '${cap}' but body matches restricted pattern (offline pattern match).`,
        });
      } else {
        proofs[cap] = "NO_PATTERN";
      }
    }

    if (!hasRequires && !hasEnsures && forbids.length === 0) {
      violations.push({
        function: fnName,
        lineno,
        capability: "contract",
        message: `Function '${fnName}' has an empty @contract().`,
      });
    }

    functions.push({
      name: fnName,
      lineno,
      has_requires: hasRequires,
      has_ensures: hasEnsures,
      forbids,
      capability_proofs: proofs,
    });
  }

  if (!source.trim()) {
    violations.push({ function: "<module>", lineno: 1, capability: "source", message: "Chưa có mã để dò mẫu." });
  }

  return {
    offline: true,
    functions,
    violations,
    runtime_checks: [],
    elapsed_ms: Number((performance.now() - start).toFixed(2)),
    mode: "Offline · Dò mẫu văn bản",
  };
}

function renderBadge(state) {
  if (state === "NO_PATTERN") return `<span class="cell-badge unconstrained">Chưa phát hiện qua dò mẫu</span>`;
  if (state === "PATTERN_MATCH") return `<span class="cell-badge violation">Khớp mẫu</span>`;
  if (["NO_PATTERN_DETECTED", "PROVEN_ABSENT"].includes(state)) return `<span class="cell-badge unconstrained">Không thấy mẫu AST</span>`;
  if (state === "VIOLATION") return `<span class="cell-badge violation">VIOLATION</span>`;
  return `<span class="cell-badge unconstrained">unconstrained</span>`;
}

function renderSmtBadge(status) {
  if (status === "PROVEN_ALL_X") return `<span class="cell-badge strong">PROVEN_ALL_X</span>`;
  if (status === "COUNTEREXAMPLE") return `<span class="cell-badge violation">COUNTEREXAMPLE</span>`;
  if (status === "UNVERIFIED") return `<span class="cell-badge warn">UNVERIFIED</span>`;
  return `<span class="cell-badge unconstrained">${escapeHtml(status || "UNSUPPORTED")}</span>`;
}

function renderReport(report) {
  els.modeIndicator.textContent = report.mode || "rattel_be AST + Audit";
  if (report.offline) {
    els.metricVerdict.textContent = "Chưa xác minh";
    els.metricVerdict.className = "metric-value neutral";
  } else if (report.smt && report.checks_passed && !report.passed && report.smt.status !== "COUNTEREXAMPLE") {
    els.metricVerdict.textContent = "Chưa chứng minh";
    els.metricVerdict.className = "metric-value neutral";
  } else {
    els.metricVerdict.textContent = report.passed ? "PASS" : "FAIL";
    els.metricVerdict.className = `metric-value ${report.passed ? "pass" : "fail"}`;
  }
  els.metricFunctions.textContent = String((report.functions || []).length);
  els.metricViolations.textContent = String((report.violations || []).length);
  els.metricElapsed.textContent = `${report.elapsed_ms ?? 0} ms`;

  if (!report.functions || report.functions.length === 0) {
    els.proofBody.innerHTML = `<tr><td colspan="6" class="empty-row">Không tìm thấy hàm có decorator @contract.</td></tr>`;
  } else {
    els.proofBody.innerHTML = report.functions
      .map((fn) => {
        const reqEns = `${fn.has_requires ? "req" : "—"} / ${fn.has_ensures ? "ens" : "—"}`;
        const p = fn.capability_proofs || {};
        return `<tr>
          <td class="mono"><strong>${escapeHtml(fn.name)}</strong> <span style="color:var(--ink-muted)">L${fn.lineno}</span></td>
          <td class="mono">${reqEns}</td>
          <td>${renderBadge(p.network)}</td>
          <td>${renderBadge(p.subprocess)}</td>
          <td>${renderBadge(p.filesystem_write)}</td>
          <td>${renderBadge(p.eval)}</td>
        </tr>`;
      })
      .join("");
  }

  if (!report.violations || report.violations.length === 0) {
    els.diagList.innerHTML = report.offline
      ? `<li class="empty-item">Chưa phát hiện qua dò mẫu.</li>`
      : `<li class="diag-item pass"><strong>PASS:</strong> Không phát hiện vi phạm hợp đồng tĩnh AST.</li>`;
  } else {
    els.diagList.innerHTML = report.violations
      .map(
        (v) => `<li class="diag-item fail">
          <strong class="mono">L${v.lineno} [${escapeHtml(v.capability)}] ${escapeHtml(v.function || "")}</strong>
          <span>${escapeHtml(v.message)}</span>
        </li>`
      )
      .join("");
  }

  if (els.smtList) {
    const smt = report.smt;
    if (!smt || !smt.available) {
      els.smtList.innerHTML = `<li class="empty-item">Chưa khả dụng (cần backend rattel_be có cài <code>z3-solver</code>).</li>`;
    } else if (!smt.functions || smt.functions.length === 0) {
      els.smtList.innerHTML = `<li class="empty-item">Không có hàm <code>@contract</code> nào để chứng minh Z3.</li>`;
    } else {
      els.smtList.innerHTML = smt.functions
        .map((fn) => {
          const tone = fn.status === "PROVEN_ALL_X" ? "pass" : fn.status === "COUNTEREXAMPLE" ? "fail" : fn.status === "UNVERIFIED" ? "warn" : "";
          const ce = fn.counterexample
            ? `<div class="mono" style="margin-top:4px;font-size:11.5px;">Phản ví dụ: ${escapeHtml(JSON.stringify(fn.counterexample))}</div>`
            : "";
          return `<li class="runtime-item ${tone}">
            <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;">
              <strong class="mono">${escapeHtml(fn.function)} <span style="color:var(--ink-muted)">L${fn.lineno}</span></strong>
              <span style="display:inline-flex;align-items:center;gap:6px;">${renderSmtBadge(fn.status)}<span class="mono" style="font-size:11px;color:var(--ink-muted);">${escapeHtml(fn.elapsed_ms)} ms</span></span>
            </div>
            <span>${escapeHtml(fn.detail || "")}</span>${ce}
            <dl>${[["verified_properties","Thuộc tính đã chứng minh"],["preconditions","Điều kiện trước"],
              ["postconditions","Điều kiện sau"],["input_domain","Miền đầu vào"],["assumptions","Giả định"],
              ["solver_result","Solver"],["unsupported_behaviors","Chưa hỗ trợ"],["limitations","Giới hạn"]]
              .filter(([key]) => fn[key] != null && Object.keys(Object(fn[key])).length)
              .map(([key,label]) => `<dt>${label}</dt><dd>${escapeHtml(JSON.stringify(fn[key]))}</dd>`).join("")}</dl>
          </li>`;
        })
        .join("");
    }
  }

  const rChecks = report.runtime_checks || [];
  if (rChecks.length === 0) {
    els.runtimeList.innerHTML = report.offline
      ? `<li class="empty-item">Test chưa chạy. Trình duyệt chỉ dò mẫu văn bản.</li>`
      : `<li class="empty-item">Không có test runtime cho mã tùy chỉnh (chỉ chạy phân tích tĩnh AST an toàn).</li>`;
  } else {
    els.runtimeList.innerHTML = rChecks
      .map(
        (c) => `<li class="runtime-item ${c.passed ? "pass" : "fail"}">
          <strong class="mono">${c.passed ? "PASS" : "FAIL"} · ${escapeHtml(c.case)}</strong>
          <span>${escapeHtml(c.detail)}</span>
        </li>`
      )
      .join("");
  }
}

async function checkConnection() {
  const base = getApiBase();
  try {
    const res = await localFetch(`${base}/api/health`, { method: "GET" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    backendOnline = data.service === "rattel_be";
    if (backendOnline) {
      els.connStatus.dataset.state = "online";
      els.connStatus.textContent = "Connected: rattel_be";
      const presetRes = await localFetch(`${base}/api/presets`);
      if (presetRes.ok) {
        const presetData = await presetRes.json();
        if (Array.isArray(presetData.presets) && presetData.presets.length > 0) {
          presets = presetData.presets;
          populatePresets();
        }
      }
      return;
    }
  } catch {
    backendOnline = false;
  }
  els.connStatus.dataset.state = "offline";
  els.connStatus.textContent = "Offline Analyzer";
}

async function verifySnippet() {
  const revision = ++snippetRevision;
  const source = els.sourceInput.value;
  const presetId = els.presetSelect.value;
  if (backendOnline) {
    try {
      const res = await localFetch(`${getApiBase()}/api/verify-snippet`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
        body: JSON.stringify({ source, preset_id: presets.some((p) => p.id === presetId && p.source === source) ? presetId : "" }),
      });
      if (res.ok) {
        const report = await res.json();
        if (revision !== snippetRevision) return;
        const smtTag = report.smt ? ` · Test: ${report.test_status} · Z3: ${report.smt.status} · ${Object.entries(report.smt.counts || {}).map(([k, v]) => k + " " + v).join(" / ")}` : "";
        report.mode = report.runtime_checks?.length ? `rattel_be · AST${smtTag} + test preset` : `rattel_be · AST${smtTag}`;
        renderReport(report);
        return;
      }
    } catch {
      backendOnline = false;
      els.connStatus.dataset.state = "offline";
      els.connStatus.textContent = "Offline Analyzer";
    }
  }
  if (revision === snippetRevision) renderReport(offlineAnalyze(source));
}

async function scanWorkspace() {
  if (!backendOnline) {
    els.workspaceSummary.textContent = "Cần kết nối tới rattel_be (python -m rattel_verify serve --port 8765) để quét tệp trên đĩa.";
    els.workspaceFiles.innerHTML = "";
    return;
  }
  const folder = (document.getElementById("project-folder-input")?.value || "").trim();
  els.workspaceSummary.textContent = "Đang quét workspace...";
  const res = await localFetch(`${getApiBase()}/api/scan-workspace`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
    body: JSON.stringify({ folder }),
  });
  const data = await res.json();
  if (!res.ok) {
    els.workspaceSummary.textContent = `ERROR: ${data.error || res.statusText}`;
    return;
  }
  els.workspaceSummary.textContent = `${data.passed ? "PASS" : "FAIL"} · ${data.workspace} · ${data.scanned_contract_files} tệp · ${data.total_contracted_functions} hàm @contract · ${data.total_violations} vi phạm · ${data.elapsed_ms} ms`;
  els.workspaceFiles.innerHTML = (data.files || [])
    .map(
      (f) => `<div class="file-row">
        <div class="file-row-header">
          <span>${escapeHtml(f.file)}</span>
          <span class="cell-badge ${f.passed ? "proven" : "violation"}">${f.passed ? "PASS" : `${f.violations.length} FAIL`}</span>
        </div>
        <div class="panel-note" style="margin:6px 0 0 0;">${f.functions.length} hàm có hợp đồng: ${f.functions.map((fn) => `<code>${escapeHtml(fn.name)}</code>`).join(", ")}</div>
      </div>`
    )
    .join("");
}

async function pickProjectFolder() {
  if (!backendOnline) {
    els.workspaceSummary.textContent = "Cần kết nối tới rattel_be để mở hộp thoại chọn thư mục Windows.";
    return;
  }
  const btn = document.getElementById("btn-pick-folder");
  const input = document.getElementById("project-folder-input");
  if (btn) {
    btn.disabled = true;
    btn.textContent = "Đang mở...";
  }
  try {
    const res = await localFetch(`${getApiBase()}/api/pick-folder`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
      body: JSON.stringify({ initial_dir: (input?.value || "").trim() }),
    });
    const data = await res.json();
    if (!res.ok) {
      els.workspaceSummary.textContent = `ERROR: ${data.error || res.statusText}`;
      return;
    }
    if (data.path && input) {
      input.value = data.path;
      els.workspaceSummary.textContent = `Đã chọn: ${data.path}. Nhấn "Chạy Inspect + Test" hoặc "Chỉ quét AST".`;
    }
  } catch {
    els.workspaceSummary.textContent = "ERROR: Không mở được hộp thoại chọn thư mục.";
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = "Chọn thư mục...";
    }
  }
}

let currentJobId = null;

function renderVerificationBadge(level, passed, cancelled = false) {
  if (cancelled) return `<span class="cell-badge unconstrained">CANCELLED</span>`;
  if (["LEGACY_UNVERIFIED", "INCOMPLETE"].includes(level)) return `<span class="cell-badge unconstrained">${level}</span>`;
  if (level === "PASS_STRONG") return `<span class="cell-badge strong">PASS_STRONG</span>`;
  if (level === "PASS_PARTIAL") return `<span class="cell-badge partial">PASS_PARTIAL</span>`;
  if (level === "PASS_TRIVIAL") return `<span class="cell-badge trivial">PASS_TRIVIAL</span>`;
  if (level === "FAIL" || !passed) return `<span class="cell-badge violation">FAIL</span>`;
  return `<span class="cell-badge proven">PASS</span>`;
}

function renderInspectReport(data) {
  const exclCount = (data.excluded_sensitive || []).length;
  const badgeHtml = renderVerificationBadge(data.quality_gate || "LEGACY_UNVERIFIED", data.passed, data.cancelled);
  const warnings = Array.isArray(data.coverage_warnings) ? data.coverage_warnings : [];
  const warnHtml = warnings.length
    ? `<ul class="coverage-warnings">${warnings.map((w) => `<li>${escapeHtml(w)}</li>`).join("")}</ul>`
    : "";
  const stats = `Gate: ${escapeHtml(data.quality_gate || "—")} · ${escapeHtml(data.project)} · Contract: ${escapeHtml(data.contract_status || "—")} · Fuzz: ${escapeHtml(data.fuzz_status || "—")} · PBT: ${escapeHtml(data.pbt_status || "—")} · Test: ${escapeHtml(data.test_status || "—")} · Z3: ${escapeHtml(data.smt?.status || "—")} · ${escapeHtml(data.source_files)} tệp · ${exclCount} tệp nhạy cảm đã loại trừ · ${escapeHtml(data.total_violations)} vi phạm @contract · ${escapeHtml(data.elapsed_ms)} ms`;
  els.workspaceSummary.innerHTML = `<div class="workspace-summary-head">${badgeHtml}<span>${stats}</span></div>${warnHtml}`;
  els.workspaceFiles.innerHTML = (data.items || [])
    .map(
      (item) => `<div class="file-row">
        <div class="file-row-header">
          <span>${escapeHtml(item.title)}</span>
          <span class="cell-badge ${item.kind === "pass" ? "proven" : item.kind === "fail" ? "violation" : item.kind === "warn" ? "warn" : "unconstrained"}">${escapeHtml(item.kind.toUpperCase())}</span>
        </div>
        <div class="panel-note" style="margin:6px 0 0 0;white-space:pre-wrap;font-family:var(--font-mono);font-size:11.5px;">${escapeHtml((item.detail || "").slice(0, 600))}</div>
      </div>`
    )
    .join("");
}

async function cancelInspect() {
  if (!currentJobId || !backendOnline) return;
  const cancelBtn = document.getElementById("btn-cancel-inspect");
  const statusEl = document.getElementById("inspect-stream-status");
  if (cancelBtn) cancelBtn.disabled = true;
  if (statusEl) statusEl.textContent = "Đang hủy...";
  try {
    await localFetch(`${getApiBase()}/api/cancel`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
      body: JSON.stringify({ job_id: currentJobId }),
    });
  } catch {
    if (statusEl) statusEl.textContent = "Lỗi gửi yêu cầu hủy.";
  }
}

async function inspectProject() {
  if (!backendOnline) {
    els.workspaceSummary.textContent = "Cần kết nối tới rattel_be (python -m rattel_verify serve --port 8765) để quét dự án và chạy test.";
    els.workspaceFiles.innerHTML = "";
    return;
  }
  const folder = (document.getElementById("project-folder-input")?.value || "").trim();
  const inspectBtn = document.getElementById("btn-inspect-project");
  const cancelBtn = document.getElementById("btn-cancel-inspect");
  const streamPanel = document.getElementById("inspect-stream-panel");
  const streamStatus = document.getElementById("inspect-stream-status");
  const elapsedEl = document.getElementById("inspect-elapsed");
  const logEl = document.getElementById("inspect-stream-log");

  els.workspaceSummary.textContent = "Đang khởi động SSE stream (0 LLM tokens)...";
  els.workspaceFiles.innerHTML = "";
  if (streamPanel) streamPanel.style.display = "block";
  if (streamStatus) streamStatus.textContent = "Đang kết nối stream...";
  if (elapsedEl) elapsedEl.textContent = "0.0s";
  if (logEl) logEl.textContent = "";
  if (inspectBtn) inspectBtn.disabled = true;
  if (cancelBtn) cancelBtn.disabled = true;
  currentJobId = null;

  const appendLog = (line) => {
    if (!logEl) return;
    logEl.textContent += (logEl.textContent ? "\n" : "") + line;
    logEl.scrollTop = logEl.scrollHeight;
  };

  try {
    const runFuzz = Boolean(document.getElementById("chk-run-fuzz")?.checked);
    const res = await localFetch(`${getApiBase()}/api/project-inspect-stream`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
      body: JSON.stringify({ folder, run_tests: true, run_fuzz: runFuzz, persist_history: true }),
    });
    if (!res.ok || !res.body) {
      let msg = res.statusText;
      try {
        const errData = await res.json();
        msg = errData.error || msg;
      } catch {
        // ignore JSON parse errors
      }
      els.workspaceSummary.textContent = `ERROR: ${msg}`;
      if (streamStatus) streamStatus.textContent = `HTTP ${res.status}`;
      return;
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    const handleFrame = (frame) => {
      let event = "message";
      let dataStr = "";
      for (const rawLine of frame.split("\n")) {
        const line = rawLine.replace(/\r$/, "");
        if (line.startsWith("event:")) event = line.slice(6).trim();
        else if (line.startsWith("data:")) dataStr += line.slice(5).trim();
      }
      if (!dataStr) return;
      let payload;
      try {
        payload = JSON.parse(dataStr);
      } catch {
        return;
      }
      if (event === "started") {
        currentJobId = payload.job_id;
        if (cancelBtn) cancelBtn.disabled = false;
        if (streamStatus) streamStatus.textContent = `Job #${currentJobId} · đang chạy (${payload.source_files} tệp)`;
        els.workspaceSummary.textContent = `Đang kiểm tra ${payload.folder} (Job #${currentJobId})...`;
      } else if (event === "log") {
        appendLog(payload.line || "");
      } else if (event === "heartbeat") {
        if (elapsedEl) elapsedEl.textContent = `${Number(payload.elapsed_s || 0).toFixed(1)}s`;
      } else if (event === "done") {
        if (elapsedEl) elapsedEl.textContent = `${Number(payload.duration_s || 0).toFixed(1)}s`;
        if (streamStatus) {
          streamStatus.textContent = payload.cancelled
            ? `Đã hủy (#${payload.job_id})`
            : `Hoàn tất ${payload.report?.quality_gate || "LEGACY_UNVERIFIED"} (#${payload.job_id})`;
        }
        if (payload.report) renderInspectReport(payload.report);
        loadHistory();
      }
    };

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let idx;
      while ((idx = buffer.indexOf("\n\n")) !== -1) {
        const frame = buffer.slice(0, idx);
        buffer = buffer.slice(idx + 2);
        handleFrame(frame);
      }
    }
  } catch (err) {
    els.workspaceSummary.textContent = `ERROR: Stream bị gián đoạn (${err?.message || err})`;
    if (streamStatus) streamStatus.textContent = "Mất kết nối stream";
  } finally {
    currentJobId = null;
    if (inspectBtn) inspectBtn.disabled = false;
    if (cancelBtn) cancelBtn.disabled = true;
  }
}

async function fetchHistoryItems(base, id) {
  const res = await localFetch(`${base}/api/history/${encodeURIComponent(id)}`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return (await res.json()).items;
}

function unittestResults(items) {
  const results = new Map();
  for (const item of items) {
    if (item.scope !== "command" || item.title !== "python unittest discover") continue;
    for (const line of item.detail.split(/\r?\n/)) {
      const match = /^(\S+ \([^)]+\))\s+\.\.\.\s+(ok|FAIL|ERROR|unexpected success|expected failure|skipped\b.*)$/.exec(line.trim());
      if (match) results.set(match[1], match[2]);
    }
  }
  return results;
}

async function showCodeDiff(panel, base, before, after) {
  const section = document.createElement("section");
  section.className = "code-diff";
  panel.append(section);
  try {
    const res = await localFetch(`${base}/api/history/${encodeURIComponent(before)}/diff/${encodeURIComponent(after)}`);
    if (!res.ok) throw new Error();
    const { diff } = await res.json();
    if (!diff) {
      section.textContent = "Cặp báo cáo này chưa lưu thay đổi mã.";
      return;
    }
    const title = document.createElement("strong");
    title.textContent = "Thay đổi mã · " + diff.file;
    const note = document.createElement("p");
    note.textContent = diff.source;
    section.append(title, note);
    const code = document.createElement("pre");
    section.append(code);
    let oldLine, newLine;
    for (const line of diff.lines) {
      const hunk = /^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/.exec(line);
      if (hunk) {
        oldLine = Number(hunk[1]);
        newLine = Number(hunk[2]);
        continue;
      }
      const row = document.createElement("span");
      const marker = line[0];
      const left = marker === "+" ? "" : String(oldLine++);
      const right = marker === "-" ? "" : String(newLine++);
      row.className = marker === "+" ? "added" : marker === "-" ? "removed" : "";
      row.textContent = `${left.padStart(3)} ${right.padStart(3)}  ${line}\n`;
      code.append(row);
    }
    if (!diff.lines.length) code.textContent = "Hai phiên bản giống nhau.";
  } catch {
    section.textContent = "Không tải được phần thay đổi mã. Bấm So sánh để thử lại.";
  }
}

async function compareHistory(button, panel, base, before, after) {
  button.disabled = true;
  panel.textContent = "Đang đối chiếu hai log…";
  try {
    const [oldTests, newTests] = await Promise.all([before, after].map(async id =>
      unittestResults(await fetchHistoryItems(base, id))));
    const failures = [...oldTests].filter(([, status]) => ["FAIL", "ERROR", "unexpected success"].includes(status));
    const heading = document.createElement("strong");
    heading.textContent = `FAIL #${before} → PASS #${after}`;
    panel.replaceChildren(heading);
    if (!failures.length) {
      panel.append(document.createElement("br"), "Log trước chưa có dòng unittest ghi rõ tên test lỗi. Mở chi tiết lượt chạy để xem log.");
    }
    for (const [name, status] of failures) {
      const result = newTests.get(name);
      const line = document.createElement("div");
      line.textContent = `${name} · ${status} → ${result === "ok" ? "PASS" : result || "Chưa có kết quả trong log sau"}`;
      panel.append(line);
    }
    await showCodeDiff(panel, base, before, after);
  } catch {
    panel.textContent = "Không tải được hai log. Bấm So sánh để thử lại.";
  } finally {
    button.disabled = false;
  }
}

async function showHistoryDetails(row, base) {
  if (!row.open || row.dataset.loaded) return;
  const panel = row.querySelector(".history-log");
  row.dataset.loaded = "loading";
  panel.textContent = "Đang tải log…";
  try {
    const items = await fetchHistoryItems(base, row.dataset.id);
    panel.replaceChildren();
    if (!items.length) panel.textContent = "Lượt này chưa lưu log chi tiết.";
    for (const item of items) {
      const title = document.createElement("strong");
      title.textContent = [item.kind.toUpperCase(), item.title].filter(Boolean).join(" · ");
      const log = document.createElement("pre");
      log.textContent = item.detail || "Chưa lưu nội dung log.";
      panel.append(title, log);
    }
    row.dataset.loaded = "done";
  } catch {
    delete row.dataset.loaded;
    panel.textContent = "Không tải được log. Đóng và mở lại lượt này để thử lại.";
  }
}

async function loadHistory() {
  const listEl = document.getElementById("history-list");
  if (!listEl) return;
  if (!backendOnline) {
    listEl.innerHTML = `<li class="empty-item">Kết nối tới <code>rattel_be</code> để xem các lần kiểm chứng gần nhất.</li>`;
    return;
  }
  try {
    const base = getApiBase();
    const res = await localFetch(`${base}/api/history`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const rows = (await res.json()).history || [];
    if (rows.length === 0) {
      listEl.innerHTML = `<li class="empty-item">Chưa có báo cáo nào được lưu trong <code>~/.rattel/results/</code>.</li>`;
      return;
    }
    listEl.innerHTML = rows
      .map(
        (r) => {
          const itemTone = !r.passed ? "fail" : (r.verification_level === "PASS_TRIVIAL" || r.verification_level === "PASS_PARTIAL" ? "warn" : "pass");
          const levelBadge = r.verification_level ? ` ${renderVerificationBadge(r.quality_gate || "LEGACY_UNVERIFIED", r.passed)}` : "";
          return `<li class="diag-item ${itemTone}">
          <details data-id="${escapeHtml(r.id)}">
            <summary><strong class="mono">${escapeHtml(r.quality_gate || "LEGACY_UNVERIFIED")} · ${escapeHtml(r.evidence_state || "—")} · ${escapeHtml(r.project)} · Contract: ${escapeHtml(r.contract_status || "—")} · Fuzz: ${escapeHtml(r.fuzz_status || "—")} · PBT: ${escapeHtml(r.pbt_status || "—")} · Test: ${escapeHtml(r.test_status || "—")} · Z3: ${escapeHtml(r.proof_status || "—")} · #${escapeHtml(r.id)}</strong>${levelBadge}
              <span>${escapeHtml(r.source_files)} tệp · ${escapeHtml(r.total_violations)} vi phạm tĩnh · ${escapeHtml(r.elapsed_ms)} ms</span>
            </summary>
            <div class="history-log"></div>
          </details>
        </li>`;
        }
      )
      .join("");
    for (const [index, row] of Array.from(listEl.querySelectorAll("details")).entries()) {
      row.addEventListener("toggle", () => showHistoryDetails(row, base));
      const run = rows[index];
      if (run.quality_gate !== "PASS" || !run.root) continue;
      const previous = rows.slice(index + 1).find(r => r.quality_gate === "FAIL" && r.root === run.root);
      if (!previous) continue;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "btn btn-ghost history-compare";
      button.textContent = `So sánh với FAIL #${previous.id}`;
      const panel = document.createElement("div");
      panel.className = "history-comparison";
      panel.setAttribute("aria-live", "polite");
      button.addEventListener("click", () => compareHistory(button, panel, base, previous.id, run.id));
      row.after(button, panel);
    }
  } catch {
    listEl.innerHTML = `<li class="empty-item">Không thể tải lịch sử từ backend.</li>`;
  }
}

function switchTab(active) {
  const isSnippet = active === "snippet";
  els.tabSnippet.classList.toggle("active", isSnippet);
  els.tabSnippet.setAttribute("aria-selected", String(isSnippet));
  els.panelSnippet.hidden = !isSnippet;
  els.tabWorkspace.classList.toggle("active", !isSnippet);
  els.tabWorkspace.setAttribute("aria-selected", String(!isSnippet));
  els.panelWorkspace.hidden = isSnippet;
  if (!isSnippet) loadHistory();
}

els.tabSnippet.addEventListener("click", () => switchTab("snippet"));
els.tabWorkspace.addEventListener("click", () => switchTab("workspace"));
els.presetSelect.addEventListener("change", () => {
  loadSelectedPreset();
  verifySnippet();
});
els.btnReset.addEventListener("click", () => {
  loadSelectedPreset();
  verifySnippet();
});
els.btnVerify.addEventListener("click", verifySnippet);
els.sourceInput.addEventListener("input", () => {
  ++snippetRevision;
  if (!backendOnline) {
    renderReport(offlineAnalyze(els.sourceInput.value));
    return;
  }
  els.metricVerdict.className = "metric-value neutral";
  els.metricVerdict.textContent = "Mã đã thay đổi";
  els.modeIndicator.textContent = "Chưa kiểm tra";
  for (const metric of [els.metricFunctions, els.metricViolations, els.metricElapsed]) {
    metric.textContent = "—";
  }
  els.proofBody.innerHTML = '<tr><td colspan="6" class="empty-row">Nhấn Verify Contracts để kiểm tra mã mới.</td></tr>';
  els.diagList.textContent = "";
  if (els.smtList) els.smtList.textContent = "Chưa chạy Z3.";
  els.runtimeList.textContent = "Test chưa chạy.";
});
els.btnConnect.addEventListener("click", checkConnection);
els.btnScan.addEventListener("click", scanWorkspace);
document.getElementById("btn-pick-folder")?.addEventListener("click", pickProjectFolder);
document.getElementById("btn-inspect-project")?.addEventListener("click", inspectProject);
document.getElementById("btn-cancel-inspect")?.addEventListener("click", cancelInspect);
document.getElementById("btn-refresh-history")?.addEventListener("click", loadHistory);

populatePresets();
checkConnection().then(verifySnippet);
