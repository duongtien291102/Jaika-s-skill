"""Dual-model (Gemini Carbon + Gemini Hydrogen) token-saving harness router."""

from __future__ import annotations

import json
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Protocol

from .policy import (
    ActiveScope,
    NegativeSpacePolicy,
    TokenBudgetPolicy,
    clear_active_scope,
    load_active_scope,
    load_policy,
    save_active_scope,
    truncate_for_context,
)
from .sandbox import CodingSandbox
from .verifier import VerificationReport, run_verification


class BudgetExceededError(RuntimeError):
    """Raised when Carbon, Hydrogen, or total token limits are exceeded."""


@dataclass
class ToolCallRequest:
    name: str
    args: dict[str, Any] = field(default_factory=dict)


@dataclass
class LLMResponse:
    text: str = ""
    tool_calls: list[ToolCallRequest] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0


class LLMBackend(Protocol):
    def generate(
        self,
        *,
        role: str,
        model: str,
        thinking: str,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> LLMResponse: ...


@dataclass
class TaskPlan:
    task_summary: str
    allowed_paths: list[str]
    forbidden_paths: list[str] = field(default_factory=list)
    invariants: list[str] = field(default_factory=list)
    implementation_steps: list[str] = field(default_factory=list)
    stop_conditions: list[str] = field(default_factory=list)
    blocked: bool = False

    def to_compact_prompt(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, indent=2)


@dataclass
class TimelineStep:
    index: int
    actor: str  # "carbon" | "hydrogen" | "local_gate"
    phase: str
    summary: str
    tokens_used: int = 0
    status: str = "ok"


@dataclass
class TokenLedger:
    carbon_calls: int = 0
    hydrogen_calls: int = 0
    carbon_input_tokens: int = 0
    carbon_output_tokens: int = 0
    hydrogen_input_tokens: int = 0
    hydrogen_output_tokens: int = 0
    cached_tokens: int = 0
    zero_token_local_checks: int = 0
    # Illustrative relative cost weight: Carbon ≈ 4x Hydrogen per token for quota comparison.
    carbon_cost_weight: float = 4.0

    @property
    def carbon_total_tokens(self) -> int:
        return self.carbon_input_tokens + self.carbon_output_tokens

    @property
    def hydrogen_total_tokens(self) -> int:
        return self.hydrogen_input_tokens + self.hydrogen_output_tokens

    @property
    def total_tokens(self) -> int:
        return self.carbon_total_tokens + self.hydrogen_total_tokens

    @property
    def estimated_single_carbon_weighted_tokens(self) -> float:
        return float(self.total_tokens) * self.carbon_cost_weight

    @property
    def dual_model_weighted_tokens(self) -> float:
        return (self.carbon_total_tokens * self.carbon_cost_weight) + float(self.hydrogen_total_tokens)

    @property
    def estimated_quota_savings_pct(self) -> float:
        baseline = self.estimated_single_carbon_weighted_tokens
        if baseline <= 0:
            return 0.0
        saved = max(0.0, baseline - self.dual_model_weighted_tokens)
        return round((saved / baseline) * 100.0, 1)

    def record(self, role: str, resp: LLMResponse, budget: TokenBudgetPolicy) -> None:
        if role == "carbon":
            self.carbon_calls += 1
            self.carbon_input_tokens += resp.input_tokens
            self.carbon_output_tokens += resp.output_tokens
            if self.carbon_calls > budget.max_carbon_calls:
                raise BudgetExceededError(f"Carbon call limit exceeded ({self.carbon_calls} > {budget.max_carbon_calls}).")
        else:
            self.hydrogen_calls += 1
            self.hydrogen_input_tokens += resp.input_tokens
            self.hydrogen_output_tokens += resp.output_tokens
            if self.hydrogen_calls > budget.max_hydrogen_calls:
                raise BudgetExceededError(
                    f"Hydrogen call limit exceeded ({self.hydrogen_calls} > {budget.max_hydrogen_calls})."
                )
        self.cached_tokens += resp.cached_tokens
        if self.total_tokens > budget.max_total_tokens:
            raise BudgetExceededError(f"Total token budget exceeded ({self.total_tokens} > {budget.max_total_tokens}).")

    def to_dict(self) -> dict[str, Any]:
        return {
            "carbon_calls": self.carbon_calls,
            "hydrogen_calls": self.hydrogen_calls,
            "carbon_input_tokens": self.carbon_input_tokens,
            "carbon_output_tokens": self.carbon_output_tokens,
            "carbon_total_tokens": self.carbon_total_tokens,
            "hydrogen_input_tokens": self.hydrogen_input_tokens,
            "hydrogen_output_tokens": self.hydrogen_output_tokens,
            "hydrogen_total_tokens": self.hydrogen_total_tokens,
            "total_tokens": self.total_tokens,
            "cached_tokens": self.cached_tokens,
            "zero_token_local_checks": self.zero_token_local_checks,
            "estimated_quota_savings_pct": self.estimated_quota_savings_pct,
        }

    def format_report(self) -> str:
        return (
            "=== Token Ledger (Carbon + Hydrogen vs Single-Model Carbon) ===\n"
            f"  Carbon calls   : {self.carbon_calls} | tokens: {self.carbon_total_tokens:,}\n"
            f"  Hydrogen calls : {self.hydrogen_calls} | tokens: {self.hydrogen_total_tokens:,}\n"
            f"  Total tokens   : {self.total_tokens:,} (cached: {self.cached_tokens:,})\n"
            f"  0-token checks : {self.zero_token_local_checks}\n"
            f"  Est. savings   : {self.estimated_quota_savings_pct:.1f}% (vs all-Carbon 4x quota weight)"
        )


@dataclass
class HarnessRunResult:
    success: bool
    plan: TaskPlan | None
    verification: VerificationReport | None
    ledger: TokenLedger
    escalations: int
    timeline: list[TimelineStep] = field(default_factory=list)
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "message": self.message,
            "escalations": self.escalations,
            "plan": asdict(self.plan) if self.plan else None,
            "verification": self.verification.to_dict() if self.verification else None,
            "ledger": self.ledger.to_dict(),
            "timeline": [asdict(s) for s in self.timeline],
        }


def _parse_task_plan(raw_text: str) -> TaskPlan:
    text = raw_text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        text = "\n".join(lines[1:-1] if len(lines) > 2 else lines)
    data = json.loads(text)
    return TaskPlan(
        task_summary=str(data.get("task_summary") or ""),
        allowed_paths=list(data.get("allowed_paths") or []),
        forbidden_paths=list(data.get("forbidden_paths") or []),
        invariants=list(data.get("invariants") or []),
        implementation_steps=list(data.get("implementation_steps") or []),
        stop_conditions=list(data.get("stop_conditions") or []),
        blocked=bool(data.get("blocked", False)),
    )


def _compact_git_diff(workspace_root: Path, max_chars: int = 1200) -> str:
    if not (workspace_root / ".git").exists():
        return "(no git diff available)"
    try:
        proc = subprocess.run(
            ["git", "diff", "--stat"],
            cwd=str(workspace_root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        return truncate_for_context(proc.stdout.strip() or "(clean diff)", max_chars=max_chars)
    except Exception:
        return "(diff unavailable)"


CARBON_SYSTEM_PROMPT = (
    "You are Gemini Carbon, the Architect & Escalation Debugger in a dual-model Harness. "
    "Return ONLY strict JSON matching TaskPlan keys: task_summary, allowed_paths, forbidden_paths, "
    "invariants, implementation_steps, stop_conditions, blocked. Do NOT write full implementation code; "
    "minimize output tokens so Gemini Hydrogen can execute cheaply."
)

HYDROGEN_SYSTEM_PROMPT = (
    "You are Gemini Hydrogen, the fast Coder in a dual-model Harness. Stay strictly inside allowed_paths. "
    "Prefer surgical replace_in_file edits and read short line slices. Call tools to complete the plan."
)


class DualModelHarness:
    """Coordinates Gemini Carbon (planning/escalation) + Gemini Hydrogen (coding) + 0-token verifier."""

    def __init__(
        self,
        workspace_root: Path,
        backend: LLMBackend,
        policy: NegativeSpacePolicy | None = None,
    ) -> None:
        self.workspace_root = workspace_root.resolve()
        self.backend = backend
        self.policy = policy or load_policy(self.workspace_root)
        self.sandbox = CodingSandbox(self.workspace_root, policy=self.policy)

    def run_task(self, task: str, *, run_tests: bool = True, max_rounds: int = 6) -> HarnessRunResult:
        ledger = TokenLedger()
        timeline: list[TimelineStep] = []
        prior_scope = load_active_scope(self.workspace_root)
        escalations = 0
        plan: TaskPlan | None = None
        last_report: VerificationReport | None = None

        def add_step(actor: str, phase: str, summary: str, tokens: int = 0, status: str = "ok") -> None:
            timeline.append(
                TimelineStep(
                    index=len(timeline) + 1,
                    actor=actor,
                    phase=phase,
                    summary=summary,
                    tokens_used=tokens,
                    status=status,
                )
            )

        try:
            # Phase 1: Carbon plans & locks Negative-Space scope once.
            carbon_resp = self.backend.generate(
                role="carbon",
                model=self.policy.budget.carbon_model,
                thinking=self.policy.budget.carbon_thinking,
                system_prompt=CARBON_SYSTEM_PROMPT,
                messages=[{"role": "user", "content": f"Task: {task}"}],
                tools=None,
            )
            ledger.record("carbon", carbon_resp, self.policy.budget)
            plan = _parse_task_plan(carbon_resp.text)
            add_step(
                "carbon",
                "plan_and_lock_scope",
                f"Locked allowed_paths={plan.allowed_paths} | {plan.task_summary}",
                tokens=carbon_resp.input_tokens + carbon_resp.output_tokens,
                status="blocked" if plan.blocked else "ok",
            )

            if plan.blocked:
                return HarnessRunResult(
                    success=False,
                    plan=plan,
                    verification=None,
                    ledger=ledger,
                    escalations=escalations,
                    timeline=timeline,
                    message=f"Halted by Carbon stop_conditions: {plan.stop_conditions}",
                )

            if not (prior_scope is not None and prior_scope.spec_locked):
                save_active_scope(
                    self.workspace_root,
                    ActiveScope(task=task, allowed_paths=plan.allowed_paths, invariants=plan.invariants),
                )

            # Phase 2 & 3: Hydrogen executes + 0-token verification loop with Carbon escalation.
            hydrogen_messages: list[dict[str, Any]] = [
                {"role": "user", "content": f"Task and evidence:\n{task}\nExecute plan strictly inside scope:\n{plan.to_compact_prompt()}"}
            ]
            hydrogen_failures = 0
            tools = self.sandbox.tool_schemas()

            for round_idx in range(1, max_rounds + 1):
                h_resp = self.backend.generate(
                    role="hydrogen",
                    model=self.policy.budget.hydrogen_model,
                    thinking=self.policy.budget.hydrogen_thinking,
                    system_prompt=HYDROGEN_SYSTEM_PROMPT,
                    messages=hydrogen_messages,
                    tools=tools,
                )
                ledger.record("hydrogen", h_resp, self.policy.budget)

                tool_outputs: list[str] = []
                for tc in h_resp.tool_calls:
                    out = self.sandbox.execute_tool(tc.name, tc.args)
                    tool_outputs.append(f"[{tc.name}] -> {out}")

                summary = h_resp.text.strip() or f"Executed {len(h_resp.tool_calls)} tool call(s)"
                add_step(
                    "hydrogen",
                    f"code_round_{round_idx}",
                    summary,
                    tokens=h_resp.input_tokens + h_resp.output_tokens,
                )

                last_report = run_verification(self.workspace_root, run_tests=run_tests)
                ledger.zero_token_local_checks += 1
                add_step(
                    "local_gate",
                    f"verify_round_{round_idx}",
                    "All 4 gates PASSED (0 LLM tokens)." if last_report.passed else last_report.compact_summary(280),
                    tokens=0,
                    status="pass" if last_report.passed else "fail",
                )

                if last_report.passed:
                    return HarnessRunResult(
                        success=True,
                        plan=plan,
                        verification=last_report,
                        ledger=ledger,
                        escalations=escalations,
                        timeline=timeline,
                        message="Task completed and verified across all 0-token gates.",
                    )

                hydrogen_failures += 1
                if hydrogen_failures <= self.policy.budget.max_hydrogen_retries_before_escalate:
                    compact_err = last_report.compact_summary()
                    hydrogen_messages.append({
                        "role": "user",
                        "content": (
                            f"Verification failed (attempt {hydrogen_failures}). Repair surgically.\n"
                            f"{'\n'.join(tool_outputs)}\n{compact_err}"
                        ),
                    })
                    continue

                # Escalate to Carbon with ONLY compact plan + diff + error summary (no full chat history!).
                escalations += 1
                esc_prompt = (
                    f"Hydrogen failed verification {hydrogen_failures} times.\n"
                    f"Original plan:\n{plan.to_compact_prompt()}\n"
                    f"Compact diff:\n{_compact_git_diff(self.workspace_root)}\n"
                    f"Failure summary:\n{last_report.compact_summary()}\n"
                    "Return an updated TaskPlan JSON with targeted repair steps."
                )
                esc_resp = self.backend.generate(
                    role="carbon",
                    model=self.policy.budget.carbon_model,
                    thinking=self.policy.budget.carbon_thinking,
                    system_prompt=CARBON_SYSTEM_PROMPT,
                    messages=[{"role": "user", "content": esc_prompt}],
                    tools=None,
                )
                ledger.record("carbon", esc_resp, self.policy.budget)
                plan = _parse_task_plan(esc_resp.text)
                if not (prior_scope is not None and prior_scope.spec_locked):
                    save_active_scope(
                        self.workspace_root,
                        ActiveScope(task=task, allowed_paths=plan.allowed_paths, invariants=plan.invariants),
                    )
                add_step(
                    "carbon",
                    f"escalation_{escalations}",
                    f"Repaired plan after {hydrogen_failures} Hydrogen failures: {plan.task_summary}",
                    tokens=esc_resp.input_tokens + esc_resp.output_tokens,
                    status="escalated",
                )
                hydrogen_failures = 0
                hydrogen_messages = [
                    {
                        "role": "user",
                        "content": (
                            f"Follow Carbon's repaired plan strictly:\n{plan.to_compact_prompt()}\n"
                            f"Previous failure:\n{last_report.compact_summary()}"
                        ),
                    }
                ]

            return HarnessRunResult(
                success=False,
                plan=plan,
                verification=last_report,
                ledger=ledger,
                escalations=escalations,
                timeline=timeline,
                message=f"Verification still failing after {max_rounds} rounds.",
            )
        finally:
            if prior_scope is not None:
                save_active_scope(self.workspace_root, prior_scope)
            else:
                clear_active_scope(self.workspace_root)
