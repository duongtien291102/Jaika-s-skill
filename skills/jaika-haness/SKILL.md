---
name: jaika-haness
description: >-
  Operates Jaika's Spec-driven Coding Agent Harness (`D:\Jaika-s-skill\haness_be`)
  to create task specs, lock `allowed_paths` and `test_files`, run Carbon+Hydrogen
  or demo simulations, enforce SHA-256 workspace integrity, and verify via
  `rattel_be`. Use when asked to initialize a spec, run `ns_harness run-task`,
  generate starter AST/Carbon tests, or enforce AI edit boundaries. Do NOT use
  when you only need zero-token verification/fuzzing without AI task orchestration
  (use `jaika-rattel`), or for trivial one-line edits that need no spec lock.
---

# Jaika Harness — Spec-Driven Coding Agent Skill

Enforce the separation of powers: **Human writes spec → AI edits strictly inside `allowed_paths` → Independent verifier (`rattel_be`) grades the result.**

## Hard Rules (Negative Space)
- Do NOT weaken, delete, or modify files matching `spec.test_files` to make verification pass.
- Do NOT attempt to widen `allowed_paths` via `POST /api/scope` while a spec is loaded (returns `409 Conflict`).
- Do NOT use `ast.Pow` (`**`), `Call`, `Lambda`, `Attribute`, comprehensions, f-strings, or unknown variable names inside spec `requires`/`ensures` expressions.
- Do NOT commit any file flagged as `forbidden_files_touched` / `*.ai-modified` (`severity: "critical"`).
- Do NOT hardcode or print `GEMINI_API_KEY` (REST backend passes it via the `x-goog-api-key` header).
- On Windows where `python` may hit the Microsoft Store stub, prefer `py`.

## Core CLI Commands (`D:\Jaika-s-skill\haness_be`)

```powershell
# Create a new starter spec in <workspace>/specs/<task-id>.json
py -m ns_harness init-spec --workspace D:\Path\To\Project --task-id my-task

# List and validate workspace specs
py -m ns_harness run-task --list-specs --workspace D:\Path\To\Project

# Run full Spec -> AI/Demo -> Integrity -> Rattle Verify workflow
py -m ns_harness run-task --spec my-task --workspace D:\Path\To\Project --demo --format jsonl

# Verify a spec via rattel_be without running AI
py -m ns_harness verify-spec --spec my-task --workspace D:\Path\To\Project

# Run 4-gate 0-token workspace verification
py -m ns_harness verify --compact

# Start HTTP JSON API server (:8766) for haness_fe (:5173)
py -m ns_harness serve --port 8766
```

## CI Exit Codes (`run-task`)
| Code | Meaning |
| --- | --- |
| `0` | Passed (integrity + verification OK) |
| `1` | AI/demo ran, verification failed |
| `2` | **Integrity violation** (`test_files_changed`, `forbidden_files_touched`, or `outside_allowed_paths`) — **DO NOT COMMIT** |
| `3` | Error (invalid spec, `rattel_be` unreachable, timeout, missing args) |
