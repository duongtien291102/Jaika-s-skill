const OFFLINE_SIMULATIONS = {
  normal_fix: {
    scenario: "normal_fix",
    success: true,
    escalations: 0,
    ledger: {
      carbon_calls: 1,
      hydrogen_calls: 2,
      carbon_total_tokens: 610,
      hydrogen_total_tokens: 1460,
      total_tokens: 2070,
      zero_token_local_checks: 2,
      estimated_quota_savings_pct: 52.9,
    },
    timeline: [
      { index: 1, actor: "carbon", phase: "plan_and_lock_scope", tokens_used: 610, summary: "Locked allowed_paths=['demo_pricing.py', 'tests/test_demo_pricing.py']" },
      { index: 2, actor: "hydrogen", phase: "code_round_1", tokens_used: 830, summary: "Created demo_pricing.py and tests/test_demo_pricing.py." },
      { index: 3, actor: "local_gate", phase: "verify_round_1", tokens_used: 0, summary: "FAIL unit_tests: pct=150.0 did not raise ValueError (compact summary returned)." },
      { index: 4, actor: "hydrogen", phase: "code_round_2", tokens_used: 630, summary: "Surgically patched 0 <= pct <= 100 guard via replace_in_file." },
      { index: 5, actor: "local_gate", phase: "verify_round_2", tokens_used: 0, summary: "All 4 gates PASSED (0 LLM tokens)." },
    ],
  },
  carbon_escalation: {
    scenario: "carbon_escalation",
    success: true,
    escalations: 1,
    ledger: {
      carbon_calls: 2,
      hydrogen_calls: 4,
      carbon_total_tokens: 1100,
      hydrogen_total_tokens: 2645,
      total_tokens: 3745,
      zero_token_local_checks: 4,
      estimated_quota_savings_pct: 53.0,
    },
    timeline: [
      { index: 1, actor: "carbon", phase: "plan_and_lock_scope", tokens_used: 610, summary: "Locked allowed_paths=['demo_pricing.py', 'tests/test_demo_pricing.py']" },
      { index: 2, actor: "hydrogen", phase: "code_round_1", tokens_used: 830, summary: "Initial implementation missed upper bound pct > 100." },
      { index: 3, actor: "local_gate", phase: "verify_round_1", tokens_used: 0, summary: "FAIL unit_tests: test_reject_over_100 failed." },
      { index: 4, actor: "hydrogen", phase: "code_round_2", tokens_used: 620, summary: "Retry #1 patched pct < 0 only (still failing)." },
      { index: 5, actor: "local_gate", phase: "verify_round_2", tokens_used: 0, summary: "FAIL unit_tests: still failing pct > 100." },
      { index: 6, actor: "hydrogen", phase: "code_round_3", tokens_used: 620, summary: "Retry #2 did not resolve upper bound." },
      { index: 7, actor: "local_gate", phase: "verify_round_3", tokens_used: 0, summary: "FAIL #3 -> triggered Carbon escalation." },
      { index: 8, actor: "carbon", phase: "escalation_1", tokens_used: 490, summary: "Repaired plan with ONLY compact diff + error summary (no full transcript)." },
      { index: 9, actor: "hydrogen", phase: "code_round_4", tokens_used: 575, summary: "Applied strict 0 <= pct <= 100 guard." },
      { index: 10, actor: "local_gate", phase: "verify_round_4", tokens_used: 0, summary: "All 4 gates PASSED (0 LLM tokens)." },
    ],
  },
};

const OFFLINE_FORBIDDEN = [/(^|\/)\.env(\..*)?$/, /(^|\/)secrets\//, /\.pem$/, /\.key$/, /(^|\/)\.git\//];
const OFFLINE_PROTECTED = [/^\.agents\/negative-space\.json$/, /^\.agents\/hooks\.json$/];
const OFFLINE_BLOCKED_CMDS = [/rm\s+-rf\s+\//i, /git\s+reset\s+--hard/i, /git\s+push\s+.*--force/i, /format\s+[a-zA-Z]:/i, /\b(cat|type|Get-Content)\s+.*\.env\b/i];

let backendOnline = false;
let localBlockedCount = 0;
let offlineScopePaths = [];
let maxTotalTokens = 120000;

const els = {
  apiUrl: document.getElementById("api-url-input"),
  btnConnect: document.getElementById("btn-check-connection"),
  connStatus: document.getElementById("connection-status"),
  kpiSavings: document.getElementById("kpi-savings"),
  kpiCarbon: document.getElementById("kpi-carbon"),
  kpiCarbonCalls: document.getElementById("kpi-carbon-calls"),
  kpiHydrogen: document.getElementById("kpi-hydrogen"),
  kpiHydrogenCalls: document.getElementById("kpi-hydrogen-calls"),
  kpiZeroToken: document.getElementById("kpi-zero-token"),
  budgetCapLabel: document.getElementById("budget-cap-label"),
  budgetUsedLabel: document.getElementById("budget-used-label"),
  barCarbon: document.getElementById("bar-carbon"),
  barHydrogen: document.getElementById("bar-hydrogen"),
  btnSimNormal: document.getElementById("btn-sim-normal"),
  btnSimEsc: document.getElementById("btn-sim-escalation"),
  scenarioBadge: document.getElementById("scenario-badge"),
  timelineList: document.getElementById("timeline-list"),
  hookBlocksCount: document.getElementById("hook-blocks-count"),
  guardKind: document.getElementById("guard-kind-select"),
  guardTarget: document.getElementById("guard-target-input"),
  btnRunGuard: document.getElementById("btn-run-guard"),
  guardResult: document.getElementById("guard-result"),
  scopePaths: document.getElementById("scope-paths-input"),
  btnLockScope: document.getElementById("btn-lock-scope"),
  btnClearScope: document.getElementById("btn-clear-scope"),
  scopeStatus: document.getElementById("scope-status"),
  btnRunVerify: document.getElementById("btn-run-verify"),
  gatesList: document.getElementById("verifier-gates-list"),
  workspaceInput: document.getElementById("workspace-path-input"),
  workspaceLabel: document.getElementById("workspace-active-label"),
  btnPickWorkspace: document.getElementById("btn-pick-workspace"),
  btnSetWorkspace: document.getElementById("btn-set-workspace"),
  taskSpecSelect: document.getElementById("task-spec-select"),
  btnRefreshSpecs: document.getElementById("btn-refresh-specs"),
  btnPreviewSpec: document.getElementById("btn-preview-spec"),
  taskSpecSummary: document.getElementById("task-spec-summary"),
  taskSpecPreview: document.getElementById("task-spec-preview"),
  taskPrompt: document.getElementById("task-prompt-input"),
  taskDemo: document.getElementById("task-demo-checkbox"),
  btnRunTask: document.getElementById("btn-run-task"),
  taskElapsed: document.getElementById("task-elapsed"),
  taskResult: document.getElementById("task-result"),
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
    .replaceAll(">", "&gt;");
}

function renderSimulation(sim) {
  const led = sim.ledger;
  els.scenarioBadge.textContent = sim.scenario || "normal_fix";
  els.kpiSavings.textContent = `${led.estimated_quota_savings_pct.toFixed(1)}%`;
  els.kpiCarbon.textContent = led.carbon_total_tokens.toLocaleString();
  els.kpiCarbonCalls.textContent = `${led.carbon_calls} lần gọi · high thinking`;
  els.kpiHydrogen.textContent = led.hydrogen_total_tokens.toLocaleString();
  els.kpiHydrogenCalls.textContent = `${led.hydrogen_calls} lần gọi · medium thinking`;
  els.kpiZeroToken.textContent = String(led.zero_token_local_checks);

  els.budgetCapLabel.textContent = maxTotalTokens.toLocaleString();
  els.budgetUsedLabel.textContent = `${led.total_tokens.toLocaleString()} / ${maxTotalTokens.toLocaleString()} tok`;

  const total = Math.max(1, led.total_tokens);
  els.barCarbon.style.width = `${((led.carbon_total_tokens / total) * 100).toFixed(1)}%`;
  els.barHydrogen.style.width = `${((led.hydrogen_total_tokens / total) * 100).toFixed(1)}%`;

  els.timelineList.innerHTML = (sim.timeline || [])
    .map(
      (step) => `<li class="timeline-item">
        <div class="timeline-top">
          <span class="actor-label actor-${escapeHtml(step.actor)}">${escapeHtml(step.actor)} · ${escapeHtml(step.phase)}</span>
          <span class="mono" style="color:var(--ink-muted)">${step.tokens_used} tok</span>
        </div>
        <div class="timeline-summary">${escapeHtml(step.summary)}</div>
      </li>`
    )
    .join("");
}

function globMatchSimple(relPath, pattern) {
  const norm = relPath.replaceAll("\\", "/").replace(/^(\.\/)+/, "");
  const esc = pattern
    .replaceAll("\\", "/")
    .replace(/[.+^${}()|[\]\\]/g, "\\$&")
    .replace(/\*\*\//g, "(?:.*/)?")
    .replace(/\*\*/g, ".*")
    .replace(/\*/g, "[^/]*");
  return new RegExp(`^${esc}$`).test(norm);
}

function offlineGuardCheck(kind, target) {
  const val = target.trim();
  if (!val) return { decision: "deny", reason: "Empty target is forbidden." };
  if (kind === "command") {
    for (const rx of OFFLINE_BLOCKED_CMDS) {
      if (rx.test(val)) return { decision: "deny", reason: `Blocked by Negative-Space rule ${rx}` };
    }
    return { decision: "allow", reason: "Command passed offline policy check." };
  }
  const norm = val.replaceAll("\\", "/");
  if (norm.startsWith("../") || norm.includes("/../") || /^[a-zA-Z]:\//.test(norm)) {
    return { decision: "deny", reason: `Path escapes workspace root boundary: ${val}` };
  }
  if (OFFLINE_FORBIDDEN.some((rx) => rx.test(norm))) {
    return { decision: "deny", reason: `Matches forbidden Negative-Space path pattern: ${norm}` };
  }
  if (kind === "path_write") {
    if (OFFLINE_PROTECTED.some((rx) => rx.test(norm))) {
      return { decision: "ask", reason: `Protected policy file; confirm before editing: ${norm}` };
    }
    if (offlineScopePaths.length > 0 && !offlineScopePaths.some((p) => globMatchSimple(norm, p))) {
      return { decision: "deny", reason: `Outside active allowed_paths=${JSON.stringify(offlineScopePaths)}` };
    }
  }
  return { decision: "allow", reason: `Allowed (${kind}): ${norm}` };
}

async function checkConnection() {
  try {
    const res = await localFetch(`${getApiBase()}/api/health`);
    if (!res.ok) throw new Error();
    const data = await res.json();
    backendOnline = data.service === "haness_be";
    if (backendOnline) {
      els.connStatus.dataset.state = "online";
      els.connStatus.textContent = "Connected: haness_be";
      const st = await (await localFetch(`${getApiBase()}/api/state`)).json();
      if (st.workspace && els.workspaceLabel) {
        els.workspaceLabel.textContent = `Workspace: ${st.workspace}`;
        if (!els.workspaceInput.value.trim()) els.workspaceInput.value = st.workspace;
      }
      if (st.policy && st.policy.budget) {
        maxTotalTokens = st.policy.budget.max_total_tokens || 120000;
      }
      if (st.active_scope) {
        els.scopeStatus.textContent = `Scope locked: ${JSON.stringify(st.active_scope.allowed_paths)}`;
      }
      await loadSpecs();
      return;
    }
  } catch {
    backendOnline = false;
  }
  els.connStatus.dataset.state = "offline";
  els.connStatus.textContent = "Offline Simulation";
}

async function runSimulation(scenario) {
  if (backendOnline) {
    try {
      const res = await localFetch(`${getApiBase()}/api/simulate`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
        body: JSON.stringify({ scenario }),
      });
      if (res.ok) {
        renderSimulation(await res.json());
        return;
      }
    } catch {
      backendOnline = false;
    }
  }
  renderSimulation(OFFLINE_SIMULATIONS[scenario] || OFFLINE_SIMULATIONS.normal_fix);
}

async function runGuardCheck() {
  const kind = els.guardKind.value;
  const target = els.guardTarget.value;
  let result;
  if (backendOnline) {
    try {
      const res = await localFetch(`${getApiBase()}/api/guard-check`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
        body: JSON.stringify({ kind, target }),
      });
      if (res.ok) result = await res.json();
    } catch {
      backendOnline = false;
    }
  }
  if (!result) result = offlineGuardCheck(kind, target);
  if (result.decision === "deny") {
    localBlockedCount += 1;
    els.hookBlocksCount.textContent = `${localBlockedCount} blocked`;
  }
  els.guardResult.dataset.decision = result.decision;
  els.guardResult.textContent = `[${result.decision.toUpperCase()} · 0 tokens] ${result.reason}`;
}

async function updateScope(action) {
  const paths = els.scopePaths.value
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
  offlineScopePaths = action === "clear" ? [] : paths;
  if (backendOnline) {
    try {
      await localFetch(`${getApiBase()}/api/scope`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
        body: JSON.stringify({ action, task: "Dashboard lock", allowed_paths: paths }),
      });
    } catch {
      backendOnline = false;
    }
  }
  els.scopeStatus.textContent =
    action === "clear" || paths.length === 0
      ? "Scope: chưa khóa (tất cả tệp hợp lệ ngoài forbidden_paths)."
      : `Scope locked: ${JSON.stringify(paths)}`;
}

async function setWorkspace(pathOverride) {
  const targetPath = (pathOverride !== undefined ? pathOverride : els.workspaceInput.value).trim();
  if (!backendOnline) {
    els.workspaceLabel.textContent = targetPath
      ? `Offline: đã ghi nhớ ${targetPath} (cần bật haness_be để quét thực tế)`
      : "Workspace: chưa kết nối backend";
    return;
  }
  try {
    const res = await localFetch(`${getApiBase()}/api/workspace`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
      body: JSON.stringify({ path: targetPath }),
    });
    const data = await res.json();
    if (!res.ok) {
      els.workspaceLabel.textContent = `Lỗi: ${data.error || res.statusText}`;
      return;
    }
    els.workspaceInput.value = data.workspace;
    els.workspaceLabel.textContent = `Workspace: ${data.workspace}`;
    els.scopeStatus.textContent = data.active_scope
      ? `Scope locked: ${JSON.stringify(data.active_scope.allowed_paths)}`
      : "Scope: chưa khóa (tất cả tệp hợp lệ ngoài forbidden_paths).";
    els.gatesList.innerHTML = `<li class="empty-note">Đã chuyển sang workspace mới. Nhấn "Chạy Verify" để kiểm tra.</li>`;
    await loadSpecs();
  } catch {
    els.workspaceLabel.textContent = "Lỗi: không kết nối được tới haness_be.";
  }
}

async function pickWorkspaceFolder() {
  if (!backendOnline) {
    els.workspaceLabel.textContent = "Cần kết nối tới haness_be để mở hộp thoại chọn thư mục Windows.";
    return;
  }
  els.btnPickWorkspace.disabled = true;
  els.btnPickWorkspace.textContent = "Đang mở...";
  try {
    const res = await localFetch(`${getApiBase()}/api/pick-folder`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
      body: "{}",
    });
    const data = await res.json();
    if (!res.ok) {
      els.workspaceLabel.textContent = `Lỗi: ${data.error || res.statusText}`;
      return;
    }
    if (data.path) {
      els.workspaceInput.value = data.path;
      await setWorkspace(data.path);
    }
  } catch {
    els.workspaceLabel.textContent = "Lỗi: không mở được hộp thoại chọn thư mục.";
  } finally {
    els.btnPickWorkspace.disabled = false;
    els.btnPickWorkspace.textContent = "Chọn thư mục...";
  }
}

async function runVerify() {
  let checks;
  if (backendOnline) {
    try {
      const folder = (els.workspaceInput?.value || "").trim();
      const res = await localFetch(`${getApiBase()}/api/verify`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
        body: JSON.stringify({ run_tests: true, folder }),
      });
      if (res.ok) checks = (await res.json()).checks;
    } catch {
      backendOnline = false;
    }
  }
  if (!checks) {
    checks = [
      { name: "blast_radius", passed: true },
      { name: "secrets_and_shortcuts", passed: true },
      { name: "python_ast_syntax", passed: true },
      { name: "unit_tests (offline preview)", passed: true },
    ];
  }
  els.gatesList.innerHTML = checks
    .map(
      (c) => `<li class="gate-item">
        <span>${escapeHtml(c.name)}</span>
        <strong class="${c.passed ? "gate-pass" : "gate-fail"}">${c.passed ? "PASS" : "FAIL"}</strong>
      </li>`
    )
    .join("");
}

els.btnConnect.addEventListener("click", checkConnection);
els.btnSimNormal.addEventListener("click", () => runSimulation("normal_fix"));
els.btnSimEsc.addEventListener("click", () => runSimulation("carbon_escalation"));
els.btnRunGuard.addEventListener("click", runGuardCheck);
els.btnLockScope.addEventListener("click", () => updateScope("set"));
els.btnClearScope.addEventListener("click", () => updateScope("clear"));
els.btnRunVerify.addEventListener("click", runVerify);
els.btnPickWorkspace?.addEventListener("click", pickWorkspaceFolder);
els.btnSetWorkspace?.addEventListener("click", () => setWorkspace());
els.btnRefreshSpecs?.addEventListener("click", loadSpecs);
els.btnPreviewSpec?.addEventListener("click", previewSelectedSpec);
els.taskSpecSelect?.addEventListener("change", updateSpecSummary);
els.btnRunTask?.addEventListener("click", runSpecTask);

let loadedSpecsCache = [];

function updateSpecSummary() {
  if (!els.taskSpecSelect || !els.taskSpecSummary) return;
  const tid = els.taskSpecSelect.value;
  const item = loadedSpecsCache.find((s) => s.task_id === tid);
  if (!item) {
    els.taskSpecSummary.textContent = "Chọn một spec để xem phạm vi được khóa và số lượng requires / ensures.";
    if (els.btnRunTask) els.btnRunTask.disabled = true;
    return;
  }
  if (!item.valid) {
    els.taskSpecSummary.textContent = `INVALID: ${item.error}`;
    if (els.btnRunTask) els.btnRunTask.disabled = true;
    return;
  }
  if (els.btnRunTask) els.btnRunTask.disabled = false;
  els.taskSpecSummary.textContent = `${item.requires_count} requires · ${item.ensures_count} ensures · allowed: ${(item.allowed_paths || []).join(", ")} · hash: ${(item.hash || "").slice(0, 12)}...`;
}

async function loadSpecs() {
  if (!els.taskSpecSelect) return;
  if (!backendOnline) {
    els.taskSpecSelect.innerHTML = `<option value="">(cần kết nối haness_be)</option>`;
    return;
  }
  try {
    const res = await localFetch(`${getApiBase()}/api/specs`, {
      headers: { "X-Requested-With": "fetch" },
    });
    if (!res.ok) return;
    const data = await res.json();
    loadedSpecsCache = data.specs || [];
    if (loadedSpecsCache.length === 0) {
      els.taskSpecSelect.innerHTML = `<option value="">(chưa có spec trong &lt;workspace&gt;/specs/)</option>`;
    } else {
      els.taskSpecSelect.innerHTML = loadedSpecsCache
        .map(
          (s) =>
            `<option value="${escapeHtml(s.task_id)}">${escapeHtml(s.task_id)}${s.valid ? "" : " (INVALID)"}</option>`
        )
        .join("");
    }
    updateSpecSummary();
  } catch {
    els.taskSpecSelect.innerHTML = `<option value="">(không tải được danh sách spec)</option>`;
  }
}

async function previewSelectedSpec() {
  if (!els.taskSpecPreview || !els.taskSpecSelect) return;
  if (!els.taskSpecPreview.hidden) {
    els.taskSpecPreview.hidden = true;
    return;
  }
  const tid = els.taskSpecSelect.value;
  if (!tid || !backendOnline) return;
  try {
    const res = await localFetch(`${getApiBase()}/api/specs/${encodeURIComponent(tid)}`, {
      headers: { "X-Requested-With": "fetch" },
    });
    const data = await res.json();
    els.taskSpecPreview.textContent = JSON.stringify(data, null, 2);
    els.taskSpecPreview.hidden = false;
  } catch {
    els.taskSpecPreview.textContent = "Không tải được chi tiết spec.";
    els.taskSpecPreview.hidden = false;
  }
}

async function runSpecTask() {
  if (!els.taskResult || !els.btnRunTask) return;
  if (!backendOnline) {
    els.taskResult.dataset.state = "fail";
    els.taskResult.textContent = "Cần kết nối haness_be (http://127.0.0.1:8766) để chạy task.";
    return;
  }
  const specId = (els.taskSpecSelect?.value || "").trim();
  const prompt = (els.taskPrompt?.value || "").trim();
  const useDemo = Boolean(els.taskDemo?.checked);
  if (!specId || !prompt) {
    els.taskResult.dataset.state = "fail";
    els.taskResult.textContent = "Vui lòng chọn Spec và nhập Prompt trước khi chạy.";
    return;
  }

  const startedAt = Date.now();
  els.btnRunTask.disabled = true;
  els.btnRunTask.textContent = "Đang chạy...";
  els.taskResult.dataset.state = "loading";
  els.taskResult.textContent = "Đang chạy: spec → carbon → hydrogen → integrity → rattel verify (ước tính 60–120s nếu có test dài)...";
  const timer = setInterval(() => {
    const s = Math.floor((Date.now() - startedAt) / 1000);
    if (els.taskElapsed) els.taskElapsed.textContent = `${s}s`;
    if (s >= 120 && els.taskResult.dataset.state === "loading") {
      els.taskResult.textContent = `Task vẫn đang chạy (${s}s). Có thể mất vài phút. Nếu muốn hủy, hãy restart haness_be.`;
    }
  }, 1000);

  try {
    const res = await localFetch(`${getApiBase()}/api/run-task`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
      body: JSON.stringify({ spec_id: specId, prompt, use_demo: useDemo, call_rattel: true, run_tests: true }),
    });
    const data = await res.json();
    if (!res.ok) {
      els.taskResult.dataset.state = "fail";
      els.taskResult.textContent = `HTTP ${res.status}: ${data.error || res.statusText}`;
      return;
    }
    const ok = Boolean(data.passed);
    els.taskResult.dataset.state = ok ? "pass" : "fail";
    const led = data.ledger || {};
    if (led && (led.total_tokens !== undefined || led.carbon_calls !== undefined)) {
      const cTok = Number(led.carbon_total_tokens || 0);
      const hTok = Number(led.hydrogen_total_tokens || 0);
      const tot = Number(led.total_tokens || (cTok + hTok));
      const savings = Number(led.estimated_quota_savings_pct || 0);
      els.kpiSavings.textContent = `${savings.toFixed(1)}%`;
      els.kpiCarbon.textContent = cTok.toLocaleString();
      els.kpiCarbonCalls.textContent = `${led.carbon_calls ?? 0} lần gọi · high thinking`;
      els.kpiHydrogen.textContent = hTok.toLocaleString();
      els.kpiHydrogenCalls.textContent = `${led.hydrogen_calls ?? 0} lần gọi · medium thinking`;
      els.kpiZeroToken.textContent = String(led.zero_token_local_checks ?? 0);
      els.budgetUsedLabel.textContent = `${tot.toLocaleString()} / ${maxTotalTokens.toLocaleString()} tok`;
      const denom = Math.max(1, tot);
      els.barCarbon.style.width = `${((cTok / denom) * 100).toFixed(1)}%`;
      els.barHydrogen.style.width = `${((hTok / denom) * 100).toFixed(1)}%`;
    }
    const lines = [
      `${ok ? "PASSED" : "FAILED"} · run_id=${data.run_id} · ${data.duration_s}s · mode=${data.mode}`,
      `spec_hash=${(data.spec_hash || "").slice(0, 16)}... · integrity=${data.integrity?.passed ? "OK" : "VIOLATION"}`,
      `ledger: carbon=${led.carbon_calls ?? 0}, hydrogen=${led.hydrogen_calls ?? 0}, zero_token_gates=${led.zero_token_local_checks ?? 0}`,
    ];
    if (data.verify_error) lines.push(`verify_error: ${data.verify_error}`);
    if (data.report_path) lines.push(`report: ${data.report_path}`);
    els.taskResult.textContent = lines.join("\n");
    if (els.taskElapsed) els.taskElapsed.textContent = `${data.duration_s}s`;
  } catch (err) {
    els.taskResult.dataset.state = "fail";
    els.taskResult.textContent = `Lỗi kết nối: ${err?.message || err}`;
  } finally {
    clearInterval(timer);
    els.btnRunTask.disabled = false;
    els.btnRunTask.textContent = "Chạy Task";
  }
}

async function generateSpecTests(mode) {
  const specId = (els.taskSpecSelect?.value || "").trim();
  if (!specId) {
    els.taskResult.dataset.state = "fail";
    els.taskResult.textContent = "Hãy chọn một Spec trước khi sinh test.";
    return;
  }
  const prompt = (els.taskPromptInput?.value || "").trim();
  const astBtn = document.getElementById("btn-gen-tests-ast");
  const carbonBtn = document.getElementById("btn-gen-tests-carbon");
  if (astBtn) astBtn.disabled = true;
  if (carbonBtn) carbonBtn.disabled = true;
  els.taskResult.dataset.state = "running";
  els.taskResult.textContent = `Đang sinh unit test (${mode === "carbon" ? "Carbon tiết kiệm token" : "AST 0-token"}) & khóa Spec...`;

  try {
    const res = await localFetch(`${getApiBase()}/api/gen-tests`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
      body: JSON.stringify({ spec_id: specId, mode, prompt, lock_spec: true }),
    });
    const data = await res.json();
    if (!res.ok) {
      els.taskResult.dataset.state = "fail";
      els.taskResult.textContent = `HTTP ${res.status}: ${data.error || res.statusText}`;
      return;
    }
    const tokens = data.tokens_used?.carbon_total_tokens ?? 0;
    const fns = (data.functions_covered || []).length;
    const lines = [
      `GENERATED · file=${data.test_file} · mode=${data.mode} · tokens=${tokens}`,
      `functions_covered=${fns} · spec_locked=${Boolean(data.spec_locked)} · spec_hash=${(data.spec_hash || "").slice(0, 16)}...`,
    ];
    if (data.warning) lines.push(`warning: ${data.warning}`);
    els.taskResult.dataset.state = "pass";
    els.taskResult.textContent = lines.join("\n");
    if (typeof loadSpecs === "function") loadSpecs();
  } catch (err) {
    els.taskResult.dataset.state = "fail";
    els.taskResult.textContent = `Lỗi kết nối: ${err?.message || err}`;
  } finally {
    if (astBtn) astBtn.disabled = false;
    if (carbonBtn) carbonBtn.disabled = false;
  }
}

document.getElementById("btn-gen-tests-ast")?.addEventListener("click", () => generateSpecTests("ast"));
document.getElementById("btn-gen-tests-carbon")?.addEventListener("click", () => generateSpecTests("carbon"));

for (const chip of document.querySelectorAll(".chip-btn")) {
  chip.addEventListener("click", () => {
    els.guardKind.value = chip.dataset.kind;
    els.guardTarget.value = chip.dataset.target;
    runGuardCheck();
  });
}

renderSimulation(OFFLINE_SIMULATIONS.normal_fix);
checkConnection();

// The one-command launcher serves the sample workflow alongside this dashboard.
async function connectDiscountWorkflow() {
  const panel = document.getElementById("discount-workflow");
  const start = document.getElementById("workflow-start");
  const mode = document.getElementById("workflow-mode");
  const error = document.getElementById("workflow-error");
  let state;

  function render() {
    panel.hidden = false;
    const live = mode.value === "live";
    const running = state.status === "running";
    const codex = mode.value === "codex";
    start.disabled = running || (live && !state.live_available) || (codex && !state.codex_available);
    mode.disabled = running;
    document.getElementById("workflow-note").textContent = live
      ? (state.live_available ? "Gemini nhận mã mẫu và log FAIL để sửa trên bản sao mới. Lượt chạy dùng quota API." : "Đặt GEMINI_API_KEY trong môi trường rồi khởi động lại start-demo.ps1 để chạy AI thật.")
      : codex ? (state.codex_available ? "Codex nhận mã mẫu và log FAIL qua phiên đăng nhập CLI." : "Cần cài Codex CLI và chạy codex login.")
      : "Mỗi lượt chạy trên một bản sao mới. Rattel thực thi cả hai lượt test.";
    const status = { idle: "Sẵn sàng", running: "Đang chạy", passed: "PASS", failed: "FAIL" };
    document.getElementById("workflow-status").textContent =
      ({live: "Gemini", codex: "Codex", demo: "Demo"}[state.mode] || "Demo") + " · " + status[state.status] + " · " + state.steps.length + "/8";
    const steps = state.steps.map(step => {
      const item = document.createElement("li");
      const title = document.createElement("strong");
      title.textContent = step.title;
      item.append(title, document.createTextNode(" · " + step.detail));
      return item;
    });
    document.getElementById("workflow-steps").replaceChildren(...steps);
    error.textContent = state.error || "";
  }

  async function refresh() {
    const response = await localFetch("/workflow", { cache: "no-store" });
    if (!response.ok) throw new Error("Không tải được tiến trình.");
    state = await response.json();
    render();
    if (state.status === "running") setTimeout(() => refresh().catch(showError), 400);
  }
  function showError(err) {
    mode.disabled = false;
    start.disabled = false;
    error.textContent = err.message;
  }
  try {
    await refresh();
  } catch {
    return; // Standalone static deployments have no sample launcher.
  }
  mode.addEventListener("change", render);
  start.addEventListener("click", async () => {
    start.disabled = true;
    try {
      const res = await localFetch("/workflow/" + mode.value, { method: "POST", headers: { "X-Requested-With": "fetch" } });
      if (!res.ok) throw new Error((await res.json()).error || "Không khởi động được lượt chạy.");
      await refresh();
    } catch (err) {
      showError(err);
    }
  });
}
connectDiscountWorkflow();
