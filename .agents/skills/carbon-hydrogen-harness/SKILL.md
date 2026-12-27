---
name: carbon-hydrogen-harness
description: >-
  Workflow for pairing Gemini Carbon (planning, scope locks, 2-failure escalations)
  with Gemini Hydrogen (coding, surgical edits, unit tests) and 0-token deterministic
  verification (`ns_harness`) to minimize token burn. Do NOT use for one-line typos
  or pure factual questions where dual-model planning adds overhead.
---

# Carbon + Hydrogen Token-Saving Workflow

1. **Plan & Lock Scope (Carbon — 1 call):** Define `allowed_paths` and invariants via `carbon-architect`, then lock them at 0 tokens:
   `python -m ns_harness scope set --task "..." --allow src/target.py --allow tests/test_target.py`
2. **Execute Surgically (Hydrogen):** Implement and test strictly inside `allowed_paths`. Avoid reading entire large files.
3. **Verify at 0 Tokens:** Run `python -m ns_harness verify --compact` (enforces `blast_radius`, `secrets_and_shortcuts`, `python_ast_syntax`, `unit_tests`).
4. **Escalation Rule:** Let Hydrogen repair cheaply up to 2 failures. On failure #3, escalate ONLY `(plan, compact diff, compact error)` back to Carbon — never send the full chat history.
5. **Cleanup:** Run `python -m ns_harness scope clear` when finished.
