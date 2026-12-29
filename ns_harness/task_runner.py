"""Reusable end-to-end Spec -> AI -> Integrity -> Rattle Verify runner.

Shared by both HTTP server (`POST /api/run-task`) and CLI (`run-task`, `verify-spec`).
Emits optional lifecycle events via `on_event(event_name, payload)` for CLI verbose
progress, JSONL output, and future SSE streaming (Phase 3.5).
"""

from __future__ import annotations

import json
import os
import secrets
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .backends import DemoSimulationBackend, GeminiRESTBackend
from .business_verification import business_passed, call_business_verify, load_manifest, validate_manifest
from .integrity import compare_snapshots, take_snapshot
from .policy import ActiveScope, clear_active_scope, load_policy, save_active_scope
from .router import BudgetExceededError, DualModelHarness, LLMBackend
from .spec import SpecValidationError, load_spec

EventCallback = Callable[[str, dict[str, Any]], None]

EXIT_PASSED = 0
EXIT_VERIFY_FAILED = 1
EXIT_INTEGRITY_VIOLATION = 2
EXIT_ERROR = 3


def ensure_session_token(token_path: Path | None = None) -> str:
    """Create or reuse the inter-process bearer token atomically at ~/.rattel/session.token."""
    path = token_path or (Path.home() / ".rattel" / "session.token")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        existing = path.read_text(encoding="utf-8").strip()
        if len(existing) >= 32:
            return existing
    token = secrets.token_urlsafe(32)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(token, encoding="utf-8")
    # Note: POSIX chmod 0o600; on Windows user home ACL protects the file.
    if os.name != "nt":
        os.chmod(tmp, 0o600)
    tmp.replace(path)
    return token


def run_isolated_simulation(scenario: str = "normal_fix") -> dict[str, Any]:
    """Run an offline Carbon+Hydrogen simulation in a temporary directory."""
    mode = "carbon_escalation" if scenario == "carbon_escalation" else "normal_fix"
    with tempfile.TemporaryDirectory() as tmp:
        tmp_root = Path(tmp)
        (tmp_root / "tests").mkdir(parents=True, exist_ok=True)
        harness = DualModelHarness(tmp_root, DemoSimulationBackend(mode=mode))
        result = harness.run_task("Implement safe_discount with strict [0, 100] bounds.", run_tests=True, max_rounds=6)
        payload = result.to_dict()
        payload["scenario"] = mode
        return payload


def _emit(cb: EventCallback | None, event: str, payload: dict[str, Any]) -> None:
    if cb is not None:
        cb(event, payload)


def call_rattel_contract_verify(
    *,
    task_id: str,
    spec_hash: str,
    workspace_root: Path,
    rattel_url: str = "http://127.0.0.1:8765",
    run_tests: bool = True,
    persist_history: bool = True,
    timeout_s: int = 600,
) -> tuple[dict[str, Any] | None, str | None]:
    """Call rattel_be POST /api/contract-verify with Bearer session token."""
    token = ensure_session_token()
    req = urllib.request.Request(
        f"{rattel_url.rstrip('/')}/api/contract-verify",
        data=json.dumps(
            {
                "task_id": task_id,
                "spec_hash": spec_hash,
                "workspace_root": str(workspace_root),
                "run_tests": run_tests,
                "persist_history": persist_history,
            }
        ).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=min(timeout_s, 600)) as resp:
            report = json.loads(resp.read().decode("utf-8"))
            report["passed"] = report.get("quality_gate") == "PASS" and report.get("passed") is True
            return report, None
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        return None, f"HTTP {exc.code}: {err_body}"
    except (urllib.error.URLError, ConnectionRefusedError, TimeoutError, OSError) as exc:
        return None, f"rattel_be unreachable: {exc}"


def list_workspace_specs(workspace_root: Path) -> list[dict[str, Any]]:
    """List spec files in <workspace_root>/specs/*.json sorted by mtime desc."""
    root = workspace_root.resolve()
    specs_dir = root / "specs"
    items: list[dict[str, Any]] = []
    if not specs_dir.is_dir():
        return items
    files = sorted(
        (p for p in specs_dir.glob("*.json") if p.is_file() and not p.is_symlink()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for sp in files:
        try:
            spec = load_spec(sp, root)
            items.append({
                "task_id": spec.task_id,
                "created_at": spec.created_at,
                "allowed_paths": list(spec.allowed_paths),
                "test_files": list(spec.test_files),
                "requires_count": len(spec.requires),
                "ensures_count": len(spec.ensures),
                "hash": spec.spec_hash,
                "valid": True,
            })
        except SpecValidationError as exc:
            items.append({"task_id": sp.stem, "valid": False, "error": str(exc)})
    return items


def run_task(
    *,
    spec_id: str,
    prompt: str,
    workspace_root: Path,
    rattel_url: str = "http://127.0.0.1:8765",
    use_demo: bool | None = None,
    scenario: str = "normal_fix",
    call_rattel: bool = True,
    run_tests: bool = True,
    keep_spec: bool = False,
    timeout_s: int = 900,
    backend: LLMBackend | None = None,
    on_event: EventCallback | None = None,
    on_spec_loaded: Callable[[dict[str, Any]], None] | None = None,
    on_spec_unloaded: Callable[[], None] | None = None,
) -> dict[str, Any]:
    """Run Spec -> Carbon/Hydrogen -> Integrity -> Rattle Verify and persist report."""
    root = workspace_root.resolve()
    effective_demo = (not bool(os.environ.get("GEMINI_API_KEY")) and backend is None) if use_demo is None else bool(use_demo)
    effective_timeout = min(3600, max(10, int(timeout_s)))

    run_id = uuid.uuid4().hex[:12]
    t0 = time.monotonic()
    spec_path = root / "specs" / f"{spec_id}.json"
    spec = load_spec(spec_path, root)
    _emit(on_event, "spec_loaded", {"run_id": run_id, "spec_id": spec.task_id, "spec_hash": spec.spec_hash})

    business = os.getenv("RATTEL_HANESS_BUSINESS_MANIFEST")
    locked_scope = ActiveScope.from_spec(spec)
    if business:
        if not call_rattel or not run_tests:
            raise SpecValidationError("Configured business verification cannot be skipped")
        try:
            registry, protected = load_manifest(business, spec.workspace_root)
        except (ValueError, OSError) as exc:
            raise SpecValidationError(str(exc)) from exc
        locked_scope.test_files.extend(path for path in protected if path not in locked_scope.test_files)
    save_active_scope(root, locked_scope)
    if on_spec_loaded is not None:
        on_spec_loaded(spec.to_dict())

    try:
        snapshot_before = take_snapshot(spec.workspace_root)
        _emit(on_event, "snapshot_before", {"files": len(snapshot_before)})
        if business:
            try:
                refs = validate_manifest(spec.workspace_root, registry, protected, snapshot_before)
            except (ValueError, OSError) as exc:
                raise SpecValidationError(str(exc)) from exc

        ledger: dict[str, Any]
        if effective_demo:
            _emit(on_event, "carbon_planned", {"mode": "demo_simulation", "scenario": scenario})
            sim_result = run_isolated_simulation(scenario)
            ledger = sim_result.get("ledger") or {}
            harness_ok = bool(sim_result.get("success", True))
            harness_summary = "demo_simulation"
            _emit(on_event, "hydrogen_edit", {"mode": "demo_simulation", "calls": ledger.get("hydrogen_calls", 0)})
        else:
            policy = load_policy(spec.workspace_root)
            policy.budget.max_carbon_calls = max(1, spec.budget.carbon_calls)
            policy.budget.max_hydrogen_calls = max(1, spec.budget.hydrogen_calls)
            try:
                active_backend = backend or GeminiRESTBackend()
                harness = DualModelHarness(spec.workspace_root, active_backend, policy=policy)
                spec_prompt = (
                    f"{prompt}\n\n"
                    f"Locked spec constraints (STRICT):\n"
                    f"- allowed_paths: {list(spec.allowed_paths)}\n"
                    f"- test_files (READ-ONLY): {list(spec.test_files)}\n"
                    f"- forbidden_files (FORBIDDEN): {list(spec.forbidden_files)}"
                )
                h_result = harness.run_task(
                    spec_prompt,
                    run_tests=run_tests,
                    max_rounds=max(1, spec.budget.hydrogen_calls),
                )
                ledger = h_result.ledger.to_dict()
                harness_ok = bool(h_result.success)
                harness_summary = "live_llm"
                _emit(on_event, "carbon_planned", {"mode": "live_llm", "calls": ledger.get("carbon_calls", 0)})
                _emit(on_event, "hydrogen_edit", {"mode": "live_llm", "calls": ledger.get("hydrogen_calls", 0)})
            except (ValueError, BudgetExceededError, urllib.error.URLError, OSError) as exc:
                harness_ok = False
                ledger = {"carbon_calls": 0, "hydrogen_calls": 0, "zero_token_local_checks": 0}
                harness_summary = f"live_llm_error: {exc}"
                _emit(on_event, "live_llm_error", {"error": str(exc)})

        snapshot_after = take_snapshot(spec.workspace_root)
        integrity = compare_snapshots(snapshot_before, snapshot_after, locked_scope)

        quarantined: list[str] = []
        if integrity.forbidden_files_touched:
            for rel_path in integrity.forbidden_files_touched:
                fpath = spec.workspace_root / rel_path
                if fpath.is_file() and not fpath.is_symlink():
                    qpath = fpath.with_name(fpath.name + ".ai-modified")
                    try:
                        fpath.rename(qpath)
                        quarantined.append(rel_path)
                    except OSError:
                        pass

        _emit(
            on_event,
            "integrity_checked",
            {
                "passed": integrity.passed,
                "test_files_changed": integrity.test_files_changed,
                "forbidden_files_touched": integrity.forbidden_files_touched,
                "outside_allowed_paths": integrity.outside_allowed_paths,
                "quarantined": quarantined,
            },
        )

        verify_report: dict[str, Any] | None = None
        verify_error: str | None = None
        if integrity.passed and call_rattel:
            _emit(on_event, "verify_started", {"rattel_url": rattel_url, "run_tests": run_tests})
            if business:
                verify_report, verify_error = call_business_verify(
                    rattel_url, spec.workspace_root, registry,
                    {path: protected[path] for path in refs}, effective_timeout)
            else:
                verify_report, verify_error = call_rattel_contract_verify(
                    task_id=spec.task_id,
                    spec_hash=spec.spec_hash,
                    workspace_root=spec.workspace_root,
                    rattel_url=rattel_url,
                    run_tests=run_tests,
                    persist_history=True,
                    timeout_s=effective_timeout,
                )
            _emit(
                on_event,
                "verify_done",
                {"passed": business_passed(verify_report) if business else bool(verify_report and verify_report.get("passed")),
                 "gate": (verify_report or {}).get("gate"), "error": verify_error},
            )

        duration_s = round(time.monotonic() - t0, 2)
        if business:
            verify_ok = business_passed(verify_report)
        else:
            verify_ok = bool(verify_report.get("passed")) if verify_report is not None else (not call_rattel)
        passed = bool(harness_ok and integrity.passed and verify_ok and not verify_error)

        if not integrity.passed:
            exit_code = EXIT_INTEGRITY_VIOLATION
        elif verify_error:
            exit_code = EXIT_ERROR
        elif passed:
            exit_code = EXIT_PASSED
        else:
            exit_code = EXIT_VERIFY_FAILED

        result_payload: dict[str, Any] = {
            "run_id": run_id,
            "task_id": spec.task_id,
            "date": datetime.now(timezone.utc).isoformat(),
            "passed": passed,
            "exit_code": exit_code,
            "spec_hash": spec.spec_hash,
            "mode": harness_summary,
            "integrity": integrity.to_dict(),
            "quarantined": quarantined,
            "verify_report": verify_report,
            "verify_error": verify_error,
            "ledger": ledger,
            "duration_s": duration_s,
        }
        if integrity.forbidden_files_touched:
            result_payload["severity"] = "critical"
            result_payload["warning"] = "DO NOT COMMIT — forbidden files touched"

        try:
            from rattel_verify.security import minimize
        except ImportError:
            return {"passed": False, "exit_code": EXIT_ERROR, "reason": "PRIVACY_GUARD_UNAVAILABLE"}
        minimized = minimize(result_payload)
        if minimized.get("verify_report") != result_payload.get("verify_report"):
            minimized.update(passed=False, exit_code=EXIT_VERIFY_FAILED,
                             verify_report=None, verify_error="EVIDENCE_PRIVACY_REVIEW_REQUIRED")
        result_payload = minimized
        hist_dir = Path.home() / ".harness" / "results"
        try:
            hist_dir.mkdir(parents=True, exist_ok=True)
            report_file = hist_dir / f"{run_id}.json"
            report_file.write_text(
                json.dumps(result_payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            result_payload["report_path"] = str(report_file)
        except OSError:
            pass

        _emit(on_event, "done", {"run_id": run_id, "passed": result_payload["passed"],
                                "exit_code": result_payload["exit_code"], "duration_s": duration_s})
        return result_payload
    finally:
        if not keep_spec:
            clear_active_scope(root)
            if on_spec_unloaded is not None:
                on_spec_unloaded()


def build_spec_template(task_id: str, workspace_root: Path) -> dict[str, Any]:
    """Build a valid starter spec JSON dict for `init-spec`."""
    return {
        "task_id": task_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "workspace_root": str(workspace_root.resolve()),
        "allowed_paths": ["src/**"],
        "test_files": ["test/**", "tests/**"],
        "forbidden_files": [".env", ".env.*", "*.key", "credentials.json"],
        "budget": {"carbon_calls": 1, "hydrogen_calls": 5},
        "requires": [],
        "ensures": [],
        "invariants": [],
    }
