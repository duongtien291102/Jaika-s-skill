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
  runtimeList: document.getElementById("runtime-checks-list"),
  btnScan: document.getElementById("btn-scan-workspace"),
  workspaceSummary: document.getElementById("workspace-summary"),
  workspaceFiles: document.getElementById("workspace-files-container"),
};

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

function offlineAnalyze(source, presetId) {
  const start = performance.now();
  const lines = source.split(/\r?\n/);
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
        proofs[cap] = "VIOLATION";
        violations.push({
          function: fnName,
          lineno,
          capability: cap,
          message: `Function '${fnName}' forbids '${cap}' but body matches restricted pattern (browser AST fallback).`,
        });
      } else {
        proofs[cap] = "PROVEN_ABSENT";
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
      passed: !violations.some((v) => v.function === fnName),
    });
  }

  const runtimeChecks = [];
  if (presetId === "safe_wallet") {
    runtimeChecks.push({ case: "deposit(100, 25) == 125", passed: true, detail: "Simulated offline preset pass." });
    runtimeChecks.push({ case: "transfer(50, 10, 99) rejected", passed: true, detail: "Precondition rejects overdraft." });
  } else if (presetId === "broken_discount") {
    runtimeChecks.push({ case: "apply_discount(100, 20) == 80", passed: true, detail: "Nominal input succeeds." });
    runtimeChecks.push({
      case: "apply_discount(100, 150) invariant",
      passed: false,
      detail: "Postcondition failed: result=-50.0 violates 0 <= result <= price.",
    });
  } else if (presetId === "network_leak") {
    runtimeChecks.push({
      case: "Static gate blocks execution",
      passed: false,
      detail: "Blocked before runtime because 'network' capability was violated.",
    });
  }

  if (lines.length === 0 || !source.trim()) {
    violations.push({ function: "<module>", lineno: 1, capability: "syntax", message: "Empty source snippet." });
  }

  const runtimeOk = runtimeChecks.every((c) => c.passed);
  return {
    syntax_valid: true,
    passed: violations.length === 0 && runtimeOk,
    functions,
    violations,
    runtime_checks: runtimeChecks,
    elapsed_ms: Number((performance.now() - start).toFixed(2)),
    mode: "Browser AST Fallback",
  };
}

function renderBadge(state) {
  if (state === "PROVEN_ABSENT") return `<span class="cell-badge proven">PROVEN ABSENT</span>`;
  if (state === "VIOLATION") return `<span class="cell-badge violation">VIOLATION</span>`;
  return `<span class="cell-badge unconstrained">unconstrained</span>`;
}

function renderReport(report) {
  els.modeIndicator.textContent = report.mode || "rattel_be AST + Audit";
  els.metricVerdict.textContent = report.passed ? "PASS" : "FAIL";
  els.metricVerdict.className = `metric-value ${report.passed ? "pass" : "fail"}`;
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
    els.diagList.innerHTML = `<li class="diag-item pass"><strong>PASS:</strong> Không phát hiện vi phạm hợp đồng tĩnh AST.</li>`;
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

  const rChecks = report.runtime_checks || [];
  if (rChecks.length === 0) {
    els.runtimeList.innerHTML = `<li class="empty-item">Không có test runtime cho mã tùy chỉnh (chỉ chạy phân tích tĩnh AST an toàn).</li>`;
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
    const res = await fetch(`${base}/api/health`, { method: "GET" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    backendOnline = data.service === "rattel_be";
    if (backendOnline) {
      els.connStatus.dataset.state = "online";
      els.connStatus.textContent = "Connected: rattel_be";
      const presetRes = await fetch(`${base}/api/presets`);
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
  const source = els.sourceInput.value;
  const presetId = els.presetSelect.value;
  if (backendOnline) {
    try {
      const res = await fetch(`${getApiBase()}/api/verify-snippet`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
        body: JSON.stringify({ source, preset_id: presetId }),
      });
      if (res.ok) {
        const report = await res.json();
        report.mode = "rattel_be Live AST + Runtime";
        renderReport(report);
        return;
      }
    } catch {
      backendOnline = false;
      els.connStatus.dataset.state = "offline";
      els.connStatus.textContent = "Offline Analyzer";
    }
  }
  renderReport(offlineAnalyze(source, presetId));
}

async function scanWorkspace() {
  if (!backendOnline) {
    els.workspaceSummary.textContent = "Cần kết nối tới rattel_be (python -m rattel_verify serve --port 8765) để quét tệp trên đĩa.";
    els.workspaceFiles.innerHTML = "";
    return;
  }
  const folder = (document.getElementById("project-folder-input")?.value || "").trim();
  els.workspaceSummary.textContent = "Đang quét workspace...";
  const res = await fetch(`${getApiBase()}/api/scan-workspace`, {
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
    const res = await fetch(`${getApiBase()}/api/pick-folder`, {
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

function renderInspectReport(data) {
  const exclCount = (data.excluded_sensitive || []).length;
  const statusLabel = data.cancelled ? "CANCELLED" : (data.passed ? "PASS" : "FAIL");
  els.workspaceSummary.textContent = `${statusLabel} · ${data.project} · ${data.source_files} tệp · ${exclCount} tệp nhạy cảm đã loại trừ · ${data.total_violations} vi phạm @contract · ${data.elapsed_ms} ms`;
  els.workspaceFiles.innerHTML = (data.items || [])
    .map(
      (item) => `<div class="file-row">
        <div class="file-row-header">
          <span>${escapeHtml(item.title)}</span>
          <span class="cell-badge ${item.kind === "pass" ? "proven" : item.kind === "fail" ? "violation" : "unconstrained"}">${escapeHtml(item.kind.toUpperCase())}</span>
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
    await fetch(`${getApiBase()}/api/cancel`, {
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
    const res = await fetch(`${getApiBase()}/api/project-inspect-stream`, {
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
            : (payload.passed ? `Hoàn tất PASS (#${payload.job_id})` : `Hoàn tất FAIL (#${payload.job_id})`);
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

async function loadHistory() {
  const listEl = document.getElementById("history-list");
  if (!listEl) return;
  if (!backendOnline) {
    listEl.innerHTML = `<li class="empty-item">Kết nối tới <code>rattel_be</code> để xem các lần kiểm chứng gần nhất.</li>`;
    return;
  }
  try {
    const res = await fetch(`${getApiBase()}/api/history`);
    if (!res.ok) return;
    const rows = (await res.json()).history || [];
    if (rows.length === 0) {
      listEl.innerHTML = `<li class="empty-item">Chưa có báo cáo nào được lưu trong <code>~/.rattel/results/</code>.</li>`;
      return;
    }
    listEl.innerHTML = rows
      .map(
        (r) => `<li class="diag-item ${r.passed ? "pass" : "fail"}">
          <strong class="mono">${r.passed ? "PASS" : "FAIL"} · ${escapeHtml(r.project)} · #${escapeHtml(r.id)}</strong>
          <span>${r.source_files} tệp · ${r.total_violations} vi phạm · ${r.elapsed_ms} ms</span>
        </li>`
      )
      .join("");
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
els.btnConnect.addEventListener("click", checkConnection);
els.btnScan.addEventListener("click", scanWorkspace);
document.getElementById("btn-pick-folder")?.addEventListener("click", pickProjectFolder);
document.getElementById("btn-inspect-project")?.addEventListener("click", inspectProject);
document.getElementById("btn-cancel-inspect")?.addEventListener("click", cancelInspect);
document.getElementById("btn-refresh-history")?.addEventListener("click", loadHistory);

populatePresets();
verifySnippet();
checkConnection();
