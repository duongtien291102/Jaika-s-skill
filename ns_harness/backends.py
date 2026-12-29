"""Model backends: Gemini REST API, Antigravity Python SDK, and deterministic Demo simulation."""

from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.request
from typing import Any

from .router import LLMResponse, ToolCallRequest


class GeminiRESTBackend:
    """Zero-dependency stdlib client for Gemini generateContent API."""

    def __init__(self, api_key: str | None = None) -> None:
        self.api_key = api_key

    def generate(
        self,
        *,
        role: str,
        model: str,
        thinking: str,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        max_output_tokens: int | None = None,
        max_input_tokens: int | None = None,
        timeout_s: float = 60,
    ) -> LLMResponse:
        if os.getenv("RATTEL_PRIVACY_MODE", "LOCAL_PRIVATE") != "AI_ASSISTED":
            raise ValueError("AI_CONTEXT_BLOCKED_BY_PRIVACY_MODE")
        override = os.environ.get("NS_CARBON_MODEL" if role == "carbon" else "NS_HYDROGEN_MODEL")
        effective_model = model if max_output_tokens is not None else override or model
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{effective_model}:generateContent"
        )
        contents = [
            {"role": "model" if m.get("role") == "assistant" else "user", "parts": [{"text": str(m.get("content", ""))}]}
            for m in messages
        ]
        body: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "generationConfig": {"thinkingConfig": {"thinkingLevel": thinking.upper()}},
        }
        if max_output_tokens is not None:
            if type(max_output_tokens) is not int or not 1 <= max_output_tokens <= 8192:
                raise ValueError("Invalid output token budget")
            if model != "gemini-2.5-flash-lite" or tools:
                raise ValueError("Model or tool use outside the bounded generation profile")
            if type(max_input_tokens) is not int or not 1 <= max_input_tokens <= 32768:
                raise ValueError("Invalid input token budget")
            body["generationConfig"] = {
                "maxOutputTokens": max_output_tokens, "responseMimeType": "application/json",
                "thinkingConfig": {"thinkingBudget": 0},
            }
        if tools:
            body["tools"] = [{"functionDeclarations": tools}]

        wire = json.dumps(body).encode("utf-8")
        if max_output_tokens is None:
            digest = hashlib.sha256(wire).hexdigest()
            if digest not in os.getenv("RATTEL_APPROVED_AI_CONTEXTS", "").split(","):
                raise ValueError("CONTEXT_EXPANSION_DENIED")
        api_key = self.api_key or os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise ValueError("Missing GEMINI_API_KEY environment variable.")
        req = urllib.request.Request(
            url,
            data=wire,
            headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
            method="POST",
        )
        started = time.monotonic()
        if max_output_tokens is not None:
            payload = {"generateContentRequest": {**body, "model": f"models/{effective_model}"}}
            count_url = url.replace(":generateContent", ":countTokens")
            count_req = urllib.request.Request(count_url, data=json.dumps(payload).encode("utf-8"),
                                               headers=req.headers, method="POST")
            with urllib.request.urlopen(count_req, timeout=timeout_s) as response:
                tokens = json.loads(response.read(4097)).get("totalTokens")
            if type(tokens) is not int or not 1 <= tokens <= max_input_tokens:
                raise ValueError("Provider input exceeds the token budget")
        remaining = timeout_s - (time.monotonic() - started)
        if remaining <= 0:
            raise TimeoutError("Provider budget expired before generation")
        with urllib.request.urlopen(req, timeout=remaining) as resp:
            if max_output_tokens is None:
                raw = resp.read()
            else:
                raw = resp.read(65537)
                if len(raw) > 65536:
                    raise ValueError("Bounded provider response exceeds limit")
            data = json.loads(raw.decode("utf-8"))

        text_parts: list[str] = []
        calls: list[ToolCallRequest] = []
        candidates = data.get("candidates") or []
        if candidates:
            parts = ((candidates[0].get("content") or {}).get("parts")) or []
            for p in parts:
                if "text" in p:
                    text_parts.append(p["text"])
                if "functionCall" in p:
                    fc = p["functionCall"]
                    calls.append(ToolCallRequest(name=str(fc.get("name", "")), args=dict(fc.get("args") or {})))

        usage = data.get("usageMetadata") or {}
        if max_output_tokens is not None and (type(usage.get("promptTokenCount")) is not int
                                              or type(usage.get("candidatesTokenCount")) is not int):
            raise ValueError("Provider did not report token usage")
        if max_output_tokens is not None and (usage["promptTokenCount"] > max_input_tokens
                                              or usage["candidatesTokenCount"] + int(usage.get("thoughtsTokenCount") or 0)
                                              > max_output_tokens):
            raise ValueError("Provider reported usage outside the budget")
        return LLMResponse(
            text="\n".join(text_parts),
            tool_calls=calls,
            input_tokens=int(usage.get("promptTokenCount") or 0),
            output_tokens=int(usage.get("candidatesTokenCount") or 0) + int(usage.get("thoughtsTokenCount") or 0),
            cached_tokens=int(usage.get("cachedContentTokenCount") or 0),
        )


class AntigravitySDKBackend:
    """Adapter for optional `google-antigravity` Python SDK."""

    def __init__(self) -> None:
        try:
            import google.antigravity  # noqa: F401
        except ImportError as exc:
            raise RuntimeError(
                "Optional package 'google-antigravity' is not installed. "
                "Install with: pip install google-antigravity"
            ) from exc

    def generate(
        self,
        *,
        role: str,
        model: str,
        thinking: str,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> LLMResponse:
        del tools
        import asyncio

        from google.antigravity import (  # type: ignore[import-not-found]
            Agent,
            GeminiAPIEndpoint,
            GeminiModelOptions,
            LocalAgentConfig,
            ModelTarget,
            ThinkingLevel,
        )

        level_map = {
            "low": ThinkingLevel.LOW,
            "medium": ThinkingLevel.MEDIUM,
            "high": ThinkingLevel.HIGH,
        }
        target_name = os.environ.get("NS_CARBON_MODEL" if role == "carbon" else "NS_HYDROGEN_MODEL") or model
        prompt = "\n\n".join(str(m.get("content", "")) for m in messages)

        async def _run() -> str:
            cfg = LocalAgentConfig(
                system_instructions=system_prompt,
                model=ModelTarget(
                    name=target_name,
                    endpoint=GeminiAPIEndpoint(
                        options=GeminiModelOptions(thinking_level=level_map.get(thinking, ThinkingLevel.MEDIUM))
                    ),
                ),
            )
            async with Agent(cfg) as agent:
                resp = await agent.chat(prompt)
                return await resp.text()

        text = asyncio.run(_run())
        return LLMResponse(text=text, input_tokens=len(prompt) // 4, output_tokens=len(text) // 4)


class DemoSimulationBackend:
    """Deterministic offline backend demonstrating Carbon+Hydrogen token savings & escalation."""

    def __init__(self, mode: str = "normal_fix") -> None:
        self.mode = mode
        self._carbon_calls = 0
        self._hydrogen_calls = 0

    def generate(
        self,
        *,
        role: str,
        model: str,
        thinking: str,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> LLMResponse:
        del model, thinking, system_prompt, messages, tools
        if role == "carbon":
            self._carbon_calls += 1
            if self._carbon_calls == 1:
                plan = {
                    "task_summary": "Implement safe_discount(price, pct) clamped to [0, price] with unit tests.",
                    "allowed_paths": ["demo_pricing.py", "tests/test_demo_pricing.py"],
                    "forbidden_paths": [".env", ".agents/negative-space.json"],
                    "invariants": ["Never return negative price", "Reject pct < 0 or pct > 100"],
                    "implementation_steps": [
                        "Write demo_pricing.py with explicit ValueError bounds check",
                        "Write tests/test_demo_pricing.py covering nominal and invalid bounds",
                    ],
                    "stop_conditions": ["Stop if negative prices are requested"],
                    "blocked": False,
                }
                return LLMResponse(text=json.dumps(plan), input_tokens=420, output_tokens=190, cached_tokens=180)
            repaired_plan = {
                "task_summary": "Escalation fix: raise ValueError when pct > 100 or pct < 0 before multiplication.",
                "allowed_paths": ["demo_pricing.py", "tests/test_demo_pricing.py"],
                "forbidden_paths": [".env", ".agents/negative-space.json"],
                "invariants": ["0 <= result <= price"],
                "implementation_steps": ["Replace condition with strict 0 <= pct <= 100 guard in demo_pricing.py"],
                "stop_conditions": [],
                "blocked": False,
            }
            return LLMResponse(text=json.dumps(repaired_plan), input_tokens=360, output_tokens=130, cached_tokens=200)

        self._hydrogen_calls += 1
        test_code = (
            "import unittest\n"
            "from demo_pricing import safe_discount\n\n"
            "class TestDemoPricing(unittest.TestCase):\n"
            "    def test_nominal(self):\n"
            "        self.assertEqual(safe_discount(100.0, 20.0), 80.0)\n"
            "    def test_reject_over_100(self):\n"
            "        with self.assertRaises(ValueError):\n"
            "            safe_discount(100.0, 150.0)\n"
        )
        buggy_code = (
            "def safe_discount(price: float, pct: float) -> float:\n"
            "    if price < 0:\n"
            "        raise ValueError('price must be non-negative')\n"
            "    return price * (1.0 - pct / 100.0)\n"
        )
        if self.mode == "carbon_escalation":
            if self._hydrogen_calls == 1:
                return LLMResponse(
                    text="Drafted demo_pricing.py and test file.",
                    tool_calls=[
                        ToolCallRequest("write_file", {"path": "demo_pricing.py", "content": buggy_code}),
                        ToolCallRequest("write_file", {"path": "tests/test_demo_pricing.py", "content": test_code}),
                    ],
                    input_tokens=620,
                    output_tokens=210,
                    cached_tokens=400,
                )
            if self._hydrogen_calls in (2, 3):
                # Simulates two cheap failed retries before escalating back to Carbon.
                return LLMResponse(
                    text="Retried check with minor adjustment (still failing pct > 100).",
                    tool_calls=[
                        ToolCallRequest(
                            "replace_in_file",
                            {
                                "path": "demo_pricing.py",
                                "old_text": "if price < 0:",
                                "new_text": "if price < 0 or pct < 0:",
                            },
                        )
                    ]
                    if self._hydrogen_calls == 2
                    else [],
                    input_tokens=510,
                    output_tokens=110,
                    cached_tokens=420,
                )
            return LLMResponse(
                text="Applied Carbon's escalated strict 0 <= pct <= 100 guard.",
                tool_calls=[
                    ToolCallRequest(
                        "replace_in_file",
                        {
                            "path": "demo_pricing.py",
                            "old_text": "if price < 0 or pct < 0:",
                            "new_text": "if price < 0 or not (0.0 <= pct <= 100.0):",
                        },
                    )
                ],
                input_tokens=480,
                output_tokens=95,
                cached_tokens=390,
            )

        # Default normal_fix scenario: 1 Hydrogen draft + 1 cheap Hydrogen repair (no Carbon escalation needed!).
        if self._hydrogen_calls == 1:
            return LLMResponse(
                text="Created demo_pricing.py and tests/test_demo_pricing.py.",
                tool_calls=[
                    ToolCallRequest("write_file", {"path": "demo_pricing.py", "content": buggy_code}),
                    ToolCallRequest("write_file", {"path": "tests/test_demo_pricing.py", "content": test_code}),
                ],
                input_tokens=620,
                output_tokens=210,
                cached_tokens=410,
            )
        return LLMResponse(
            text="Surgically patched pct bounds check in demo_pricing.py.",
            tool_calls=[
                ToolCallRequest(
                    "replace_in_file",
                    {
                        "path": "demo_pricing.py",
                        "old_text": "if price < 0:",
                        "new_text": "if price < 0 or not (0.0 <= pct <= 100.0):",
                    },
                )
            ],
            input_tokens=540,
            output_tokens=90,
            cached_tokens=460,
        )
