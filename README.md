# haness_be — AI Coding Orchestrator (Harness)

Core orchestration library for the **Jaika** desktop app. Coordinates Gemini Carbon + Hydrogen to write code, runs 4 zero-token local gates, and delegates final verification to `rattel_be`. Enforces Negative Space policy (spec-locked `allowed_paths`, `test_files` protection).

## Relationship to other components

One of 4 core libraries in the [Jaika-s-skill](https://github.com/duongtien291102/Jaika-s-skill) repository (per-component branches):

| Branch | Role | Runtime |
|---|---|---|
| [`rattel_be`](https://github.com/duongtien291102/Jaika-s-skill/tree/rattel_be) | Verification engine | Python — HTTP `:8765` or importable |
| `haness_be` (this) | AI coding orchestrator | Python — HTTP `:8766` or importable |
| [`rattel_fe`](https://github.com/duongtien291102/Jaika-s-skill/tree/rattel_fe) | Local dashboard (auxiliary) | Vanilla HTML/JS on `:5174` |
| [`haness_fe`](https://github.com/duongtien291102/Jaika-s-skill/tree/haness_fe) | Local dashboard (auxiliary) | Vanilla HTML/JS on `:5173` |

**End-user product:** `Jaika.exe` — PySide6 desktop app (Windows). Desktop source in `desktop/` (local only — not yet published to GitHub).

## Features

- **Dual-model routing** — Gemini Carbon (`high`) plans once; Hydrogen (`medium`) edits and retries; Carbon escalates only after 2 failed Hydrogen attempts (compact diff + errors, not full transcript)
- **Spec-driven workflow** — JSON specs (`<workspace>/specs/<task_id>.json`) define `allowed_paths`, `test_files`, `forbidden_files`, `requires`, `ensures`, `budget`; AST-validated `requires`/`ensures` expressions
- **Zero-token local gates** — 4 deterministic gates (blast radius, secrets, Python AST, unit tests) run without LLM calls
- **Sandbox enforcement** — `write_file` / `replace_in_file` refuse writes to `test_files`, `forbidden_files`, symlinks, and paths escaping `workspace_root`
- **Multi-language AST test generator** — `test_gen.py` generates 0-token scaffolds for Python, TS/JS (Jest/Vitest, config-aware path placement), Go (`_test.go`), and .NET (`AutoTests.cs`), plus Carbon LLM mode for Python & JS/TS with quality gates
- **Integrity snapshot** — SHA-256 before/after; forbidden-file changes are quarantined (`.ai-modified`), critical warning in report
- **Independent verify** — delegates contract + multi-language test verification to `rattel_be` via Bearer session token
- **CLI + HTTP** — headless CLI and local HTTP API (`on_event` callback chain)

## Quick start (CLI — headless)

```bash
# Create spec for a project
py -m ns_harness init-spec --workspace D:\MyProject --task-id my-task

# Edit specs/my-task.json: allowed_paths, test_files, requires, ensures

# Run full task (demo = 0 USD, no API key)
py -m ns_harness run-task --spec my-task --workspace D:\MyProject --demo --verbose

# Verify only (no AI — just contract check)
py -m ns_harness verify-spec --spec my-task --workspace D:\MyProject

# List available specs
py -m ns_harness run-task --list-specs --workspace D:\MyProject
```

Exit codes: `0` passed · `1` verify failed · `2` integrity violation (do not commit) · `3` error.

Requires `rattel_be` running on `:8765` for verify stage.

## Quick start (HTTP)

```bash
py -m ns_harness serve --port 8766
```

## API endpoints

| Endpoint | Auth | Purpose |
|---|---|---|
| `GET /api/health` | — | Server status and auto-negotiated `runtime` tool versions |
| `GET /api/state` | — | Workspace, policy, active scope, last simulation |
| `GET /api/specs` | — | List specs in current workspace |
| `GET /api/specs/<task_id>` | — | Spec detail + validation + hash |
| `POST /api/workspace` | CSRF\* | Set workspace root |
| `POST /api/spec/load` | CSRF\* | Load spec → lock `allowed_paths` (blocked during `run-task`) |
| `POST /api/spec/unload` | CSRF\* | Unload spec (requires `confirm: true`) |
| `POST /api/scope` | CSRF\* | Legacy — `409 Conflict` when spec is loaded |
| `POST /api/guard-check` | CSRF\* | Test path/command firewall (0 tokens) |
| `POST /api/verify` | CSRF\* | Run 4 local gates |
| `POST /api/simulate` | CSRF\* | Demo simulation (`normal_fix` / `carbon_escalation`) |
| `POST /api/run-task` | CSRF\* | End-to-end: spec → AI → integrity → rattel verify |
| `POST /api/pick-folder` | CSRF\* + cooldown | Windows folder picker |

*\*CSRF = requires `Origin` in allowlist + `X-Requested-With: fetch`.*

## Spec format (JSON)

```json
{
  "task_id": "my-task",
  "workspace_root": "D:\\MyProject",
  "allowed_paths": ["src/**"],
  "test_files": ["tests/**"],
  "forbidden_files": [".env", "*.key"],
  "budget": {"carbon_calls": 1, "hydrogen_calls": 3},
  "requires": [
    {"target": "calc_advance", "expr": "amount > 0"}
  ],
  "ensures": [
    {"target": "calc_advance", "expr": "result >= 0"}
  ]
}
```

`requires`/`ensures` expressions are AST-parsed (no `eval`); `Call`, `Lambda`, `Attribute`, comprehensions, f-strings, walrus, `bytes`, `Pow` are rejected. Variable names must match the target function's signature.

Overly broad wildcards (`*`, `**`, `**/*`) are rejected. Specific folder overlaps (such as Go `src/*.go` + `src/math_test.go`) are allowed with a warning because `policy.check_path_access` always checks `forbidden_files` and `test_files` before `allowed_paths`.

## Security

- **CSRF/CORS** — allowlist-only `Origin`, `X-Requested-With: fetch` on all POST
- **Env strip** — subprocess env is allowlist-only
- **Sandbox** — refuses `test_files`, `forbidden_files`, symlinks, and escape paths; check order is `escape -> policy -> forbidden_files -> test_files -> allowed_paths` (no short-circuit)
- **Integrity** — SHA-256 snapshot before/after; detects additions, deletions, modifications; forbidden-file changes renamed to `.ai-modified` with `severity: critical`
- **Spec lock** — `POST /api/scope` returns `409` when a spec is loaded; `POST /api/spec/load` blocked during active `run-task`
- **Session token** — Bearer token at `~/.rattel/session.token` for `rattel_be` calls

## Testing

```bash
py -m unittest discover -s tests -v
# Expected: 56 tests PASS
```

## Storage

| Path | Purpose |
|---|---|
| `~/.harness/results/<run_id>.json` | Task reports (ledger, integrity, verify) |
| `~/.rattel/session.token` | Bearer token (shared with `rattel_be`) |

## Packaging (desktop app — local)

See [`rattel_be/README.md`](https://github.com/duongtien291102/Jaika-s-skill/blob/rattel_be/README.md) — `Jaika.exe` bundles this library. PyInstaller spec needs `hidden_imports` for `ns_harness.*` (dynamic imports in `task_runner.py`).

## License

Personal project. No license file yet — see repository owner.
