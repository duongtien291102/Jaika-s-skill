---
name: jaika-rattel
description: >-
  Runs zero-token verification, AST negative-space contract checks, multi-language
  test discovery (Node/Jest/Go/Rust/Python/.NET), and sandboxed Python Auto-Fuzz
  using Jaika's `rattel_be` backend (`D:\Jaika-s-skill\rattel_be`). Use when asked
  to inspect a project, check `@contract` invariants, run project tests without
  burning LLM tokens, or review `~/.rattel/results/` history. Do NOT use when
  asked to generate AI code fixes (use `jaika-haness`), or when editing UI/CSS
  or unrelated non-verification tasks.
---

# Jaika Rattle — Zero-Token Verification Skill

For a spec-driven implementation, follow [the 12-step workflow](references/workflow.txt).
For Rattle crates use [Rattle](references/rattle.txt). For standalone AnTT
projects use [AnTT](references/antt.txt). Consult [open goals](references/goals.txt)
and [list and natural-number lemmas](references/lemmas.txt) when a proof stalls.

Use `rattel_be` as an **independent, deterministic, 0-token referee** before and after code changes.

## Hard Rules (Negative Space)
- Do NOT claim mathematical `∀x` proof — Rattle here performs static AST capability checks (`network`, `subprocess`, `filesystem_write`, `eval`), runtime `@contract` checks, native test execution, and randomized Auto-Fuzz.
- Do NOT execute untrusted user code snippets inside `/api/verify-snippet` (runtime preset tests are restricted to trusted presets).
- Do NOT bypass `node_modules/.bin` direct runner resolution by running raw `npm test` on untrusted repos (avoids `pretest`/`posttest` hooks).
- Do NOT expose secret files (`.env`, `credentials`, `*.pem`, `*.key`) in reports or chat output.
- On Windows where `python` may hit the Microsoft Store stub, prefer `py`.

## Core CLI Commands (`D:\Jaika-s-skill\rattel_be`)

```powershell
# Inspect a multi-language project + run native tests + Auto-Fuzz (0 tokens)
py -m rattel_verify inspect D:\Path\To\Project

# Check Python @contract AST invariants on a file or directory
py -m rattel_verify check examples/safe_wallet.py

# View recent verification reports (~/.rattel/results/)
py -m rattel_verify history

# Start HTTP JSON API + SSE server (:8765) for rattel_fe (:5174)
py -m rattel_verify serve --port 8765
```

## HTTP Endpoints (`http://127.0.0.1:8765`)
- `GET /api/health`, `GET /api/presets`, `GET /api/history`, `GET /api/jobs`
- Browser `POST` endpoints require `X-Requested-With: fetch` and an allowed localhost `Origin`:
  - `POST /api/project-inspect-stream` (SSE: `started` → `log` → `heartbeat` every 5s → `done`; supports `run_fuzz`)
  - `POST /api/cancel` (`{"job_id": "..."}` — kills full process tree)
  - `POST /api/scan-workspace`, `POST /api/verify-snippet`, `POST /api/pick-folder`
- Internal server-to-server endpoint (Bearer token from `~/.rattel/session.token`):
  - `POST /api/contract-verify` (verifies `task_id`, canonical `spec_hash`, and runs `inspect_project`)
