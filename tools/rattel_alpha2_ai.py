"""Opt-in Alpha 2 proposal generation. Verification has no provider dependency."""
import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import sys
import time

from rattel_verify.alpha.business_spec import plan
from rattel_verify.alpha.proposals import validate_draft
from rattel_verify.alpha.schema import canonical, digest, need, record
from rattel_verify.security import approve_ai_context

MODEL = "gemini-2.5-flash-lite"
SYSTEM = "Draft synthetic test ideas as JSON. Never return approval, provenance, tools, or executable code."


@dataclass(frozen=True)
class Budget:
    requests: int = 2
    input_tokens: int = 8000
    output_tokens: int = 3000
    seconds: int = 60

    def check(self):
        for value, lower, upper in ((self.requests, 2, 6), (self.input_tokens, 1, 32768),
                                    (self.output_tokens, 1, 8192), (self.seconds, 1, 120)):
            need(type(value) is int and lower <= value <= upper, "Invalid provider budget")


def unique(pairs):
    data = dict(pairs)
    need(len(data) == len(pairs), "Duplicate proposal key")
    return data


def load(path):
    with Path(path).open("rb") as stream:
        data = stream.read(65537)
    need(len(data) <= 65536, "Input document exceeds limit")
    return json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique)


def propose(context, *, mode, budget=Budget(), retrieve=None, provider="gemini"):
    from rattel_ai_assist import provider_call

    record(context, "mode rule statement actions")
    need(context["mode"] == "synthetic", "Only synthetic context is accepted")
    need(mode in ("ai-assisted", "hybrid"), "Use the verification CLI for Pure Engine")
    need(isinstance(context["rule"], str) and isinstance(context["statement"], str)
         and isinstance(context["actions"], dict), "Invalid synthetic context")
    budget.check()
    context_text = canonical(context).decode()
    need(len(context_text.encode()) <= 12000, "Unsafe context")
    approve_ai_context(context_text)
    approvals = os.getenv("RATTEL_APPROVED_AI_CONTEXTS", "").split(",")
    need(digest(context) in approvals, "CONTEXT_EXPANSION_DENIED")
    if provider != "gemini":
        raise RuntimeError("BLOCKED · selected provider has no bounded Alpha 2 transport")
    if retrieve is None:
        from ns_harness.backends import GeminiRESTBackend
        if not os.getenv("GEMINI_API_KEY"):
            raise RuntimeError("NOT_VERIFIED · GEMINI_API_KEY missing")
        retrieve = GeminiRESTBackend().generate
    prefix = (
        'Return exactly these JSON keys: rule_ideas, invariant_ideas, scenario_ideas, traces, unit_cases. '
        'Each value is a list. A trace is an array of {action,args} objects from the provided domains. '
        'A unit case can contain module, function, args, expected scalar only. Leave unit_cases empty if '
        'no independently reviewable target exists. Proposed expected values require review.'
    )
    deadline = time.monotonic() + budget.seconds
    remaining_in, remaining_out = budget.input_tokens, budget.output_tokens
    for attempt in range(budget.requests // 2):
        seconds = deadline - time.monotonic()
        need(seconds > 0 and remaining_in > 0 and remaining_out > 0, "Provider budget exhausted")
        response = provider_call(lambda: retrieve(
            role="carbon", model=MODEL, thinking="low", system_prompt=SYSTEM,
            messages=[{"role": "user", "content": prefix + "\n" + context_text}],
            max_input_tokens=remaining_in, max_output_tokens=remaining_out, timeout_s=seconds,
        ), lambda: False, timeout=seconds)
        need(0 < response.input_tokens <= remaining_in and 0 < response.output_tokens <= remaining_out,
             "Provider usage missing or outside policy")
        remaining_in -= response.input_tokens
        remaining_out -= response.output_tokens
        need(not response.tool_calls, "Provider requested tools")
        need(len(response.text.encode()) <= 16384, "Provider proposed oversized output")
        try:
            draft = validate_draft(json.loads(response.text, object_pairs_hook=unique), context["actions"])
            return {
                "schema_version": 1, "origin": "AI_PROPOSED", "effective_provenance": "UNCONFIRMED",
                "mode": mode, "context_sha256": digest(context), "rule": context["rule"], "draft": draft,
                "test_id": digest({"rule": context["rule"], "draft": draft}),
                "generation": {"provider": provider, "model": MODEL, "requests_reserved": (attempt + 1) * 2,
                               "input_tokens": budget.input_tokens - remaining_in,
                               "output_tokens": budget.output_tokens - remaining_out},
            }
        except (ValueError, TypeError, RecursionError):
            if attempt == budget.requests // 2 - 1:
                raise ValueError("Provider proposal did not pass schema validation") from None


def compile_reviewed(sts, proposal, *, authority_pins, unit_candidate=None):
    need(digest(proposal) in authority_pins, "Proposal has no operator review pin")
    rule = proposal["rule"]
    plan(sts, rule)
    draft = validate_draft(proposal["draft"], sts["actions"])
    examples = {canonical(case): case for case in [*sts["examples"], *draft["traces"]]}
    new_sts = dict(sts, examples=list(examples.values()))
    plan(new_sts, rule)
    rendered = None
    if unit_candidate is not None and draft["unit_cases"]:
        from rattel_ai_assist import render_cases
        rendered = render_cases(json.dumps(draft["unit_cases"]), [unit_candidate])
    return new_sts, rendered


def save(path, value):
    data = (json.dumps(value, indent=2, ensure_ascii=True) + "\n").encode()
    need(len(data) <= 65536, "Artifact exceeds limit")
    with Path(path).open("xb") as stream:
        stream.write(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True)
    gen = sub.add_parser("propose")
    gen.add_argument("context")
    gen.add_argument("out")
    gen.add_argument("--mode", choices=("ai-assisted", "hybrid"), default="ai-assisted")
    gen.add_argument("--provider", choices=("gemini", "codex"), default="gemini")
    gen.add_argument("--requests", type=int, default=2)
    gen.add_argument("--input-tokens", type=int, default=8000)
    gen.add_argument("--output-tokens", type=int, default=3000)
    gen.add_argument("--seconds", type=int, default=60)
    compile_parser = sub.add_parser("compile")
    compile_parser.add_argument("sts")
    compile_parser.add_argument("proposal")
    compile_parser.add_argument("out")
    compile_parser.add_argument("--unit-candidate")
    compile_parser.add_argument("--unit-out")
    args = parser.parse_args()
    try:
        if args.operation == "propose":
            save(args.out, propose(load(args.context), mode=args.mode, provider=args.provider,
                                   budget=Budget(args.requests, args.input_tokens, args.output_tokens, args.seconds)))
        else:
            need(bool(args.unit_candidate) == bool(args.unit_out), "Unit Candidate requires an explicit output path")
            unit = None
            if args.unit_candidate:
                path = Path(args.unit_candidate)
                with path.open("rb") as stream:
                    data = stream.read(16385)
                need(path.suffix == ".py" and len(data) <= 16384, "Invalid Unit Test candidate")
                unit = (path.name, data.decode("utf-8-sig"))
            sts, rendered = compile_reviewed(load(args.sts), load(args.proposal), unit_candidate=unit,
                                              authority_pins=os.getenv("RATTEL_APPROVED_PROPOSALS", "").split(","))
            save(args.out, sts)
            if rendered is not None:
                with Path(args.unit_out).open("x", encoding="utf-8") as stream:
                    stream.write(rendered)
        return 0
    except RuntimeError as exc:
        message = str(exc)
        print(message if message.startswith(("BLOCKED ·", "NOT_VERIFIED ·")) else "AI proposal unavailable", file=sys.stderr)
        return 2
    except (ValueError, TypeError, KeyError, OSError) as exc:
        print(f"AI proposal or compilation stopped ({type(exc).__name__})", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
