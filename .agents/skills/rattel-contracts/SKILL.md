---
name: rattel-contracts
description: >-
  Guides AI agents to write Rattle-style `@contract(requires=..., ensures=..., forbids=...)`
  specifications in Python and verify them deterministically with `python -m rattel_verify check`.
  Use when designing safety-critical business logic, pure calculations, or Negative-Space Software
  invariants. Do NOT use for trivial print scripts, temporary notebooks, or UI CSS tweaks.
---

# Rattle-Style Contracts Workflow

1. **Specify the Contract First:** Before writing function bodies, attach `@contract(requires=..., ensures=..., forbids=...)`.
2. **Declare Negative-Space Capabilities:** Always include `forbids=("network", "subprocess", "filesystem_write", "eval")` on pure domain functions so AST + audit hooks prove absence of side effects.
3. **Never Weaken Contracts to Pass:** Do NOT delete `@contract`, loosen `ensures`, or strip items from `forbids` when verification fails. Fix the implementation instead.
4. **Verify Deterministically (0 LLM Tokens):** Run `python -m rattel_verify check .` (or `python3`). Any failure must be repaired before completing the turn.
