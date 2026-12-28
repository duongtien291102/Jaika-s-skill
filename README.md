# rattel_be — Contract Verifier & Multi-Language Test Runner

Core verification library for the **Jaika** desktop app. Static AST analysis + runtime contract verification + multi-language test execution. **Zero LLM tokens.**

## Relationship to other components

One of 4 core libraries in the [Jaika-s-skill](https://github.com/duongtien291102/Jaika-s-skill) repository (per-component branches):

| Branch | Role | Runtime |
|---|---|---|
| `rattel_be` (this) | Verification engine | Python — HTTP `:8765` or importable |
| [`haness_be`](https://github.com/duongtien291102/Jaika-s-skill/tree/haness_be) | AI coding orchestrator | Python — HTTP `:8766` or importable |
| [`rattel_fe`](https://github.com/duongtien291102/Jaika-s-skill/tree/rattel_fe) | Local dashboard (auxiliary) | Vanilla HTML/JS on `:5174` |
| [`haness_fe`](https://github.com/duongtien291102/Jaika-s-skill/tree/haness_fe) | Local dashboard (auxiliary) | Vanilla HTML/JS on `:5173` |

### End-user product

**`Jaika.exe`** — a PySide6 desktop application (Windows). It bundles these core libraries into a single executable.

- Desktop source: `desktop/` — **local only (not yet published to GitHub)**
- Build: `desktop/build.ps1` (PyInstaller)
- Output: `release-desktop/Jaika/Jaika.exe`

> Note: `desktop/` source is not versioned in this branch. To rebuild `Jaika.exe`, you need the local `desktop/` directory (PySide6 + PyInstaller + `jaika.py`, `project_workflow.py`, `build.ps1`, icon assets).

## Features

- **Contract verification** — `@contract(requires, ensures, forbids)` decorator on Python functions; runtime check via `sys.addaudithook` + AST proof of forbidden capabilities (`network`, `subprocess`, `filesystem_write`, `eval`)
- **Optional Z3 SMT prover** — proves pure `int`/`bool` `@contract` functions for all inputs (`PROVEN_ALL_X`), finds concrete `COUNTEREXAMPLE` witnesses, and fails closed as `UNSUPPORTED` for `float` (`float_semantics`) and trivial predicates
- **Multi-language test runner** — Python (`unittest`), Node (`vitest` / `jest` / `mocha` / `node --test` via direct binary, no npm wrapper), Go (`go test`), Rust (`cargo test`), .NET (`dotnet test`) with structured `TestResult` parsing and coverage support
- **Negative-space proof** — AST verifies the *absence* of capabilities, not just presence of tests
- **Auto-Fuzz (0-token)** — sandboxed property/edge-case fuzzing for pure typed Python functions
- **Secret masking** — reports are sanitized before persistence
- **SSE streaming** — `POST /api/project-inspect-stream` streams logs with 5s heartbeat + cancel support
- **Session token** — Bearer token gates internal `/api/contract-verify` endpoint (called by `haness_be`)

## Supported languages (E2E verified)

| Language | Test execution | Test generation | Coverage |
|---|---|---|---|
| Python | ✅ | ✅ | ✅ |
| TypeScript / JS | ✅ | ✅ | ✅ |
| React Native | ✅ | ✅ | ✅ |
| Go | ✅ | ✅ | ✅ |
| .NET (xUnit) | ✅ | ✅ | ⚠️ `PASS_PARTIAL` (see `coverage_note` in report) |
| Rust | ⚠️ requires `cargo` | ❌ | ❌ |

Coverage status levels in reports: `PASS_STRONG`, `PASS_PARTIAL`, `PASS_TRIVIAL`.

## Quick start (CLI)

```bash
# Serve HTTP API (default :8765)
py -m rattel_verify serve --port 8765

# Or use CLI directly
py -m rattel_verify check <file.py>      # static + runtime on one file
py -m rattel_verify inspect <folder>     # multi-language project scan
py -m rattel_verify history              # last 25 reports
py -m rattel_verify demo                 # built-in examples
```

Requires Python 3.11+ (stdlib only; `z3-solver` is optional via `py -m pip install ".[smt]"`).

## API endpoints

| Endpoint | Auth | Purpose |
|---|---|---|
| `GET /api/health` | — | Server status, `capabilities`, and `runtime` tool versions |
| `GET /api/presets` | — | 3 built-in demo presets |
| `GET /api/history` | — | Last 25 reports |
| `GET /api/jobs` | — | Active streaming jobs |
| `POST /api/verify-snippet` | CSRF\* | Static AST + optional Z3 `∀x` + preset runtime |
| `POST /api/scan-workspace` | CSRF\* | AST scan of `.py` files |
| `POST /api/project-inspect` | CSRF\* | Multi-language test + report |
| `POST /api/project-inspect-stream` | CSRF\* | SSE version of above |
| `POST /api/fuzz` | CSRF\* | 0-token Auto-Fuzz on pure typed Python functions |
| `POST /api/cancel` | CSRF\* | Cancel a running stream job |
| `POST /api/pick-folder` | CSRF\* + cooldown | Windows folder picker |
| `POST /api/contract-verify` | Bearer | Internal — called by `haness_be` |

*\*CSRF = requires `Origin` in allowlist + `X-Requested-With: fetch`.*

## Security

- **CSRF/CORS** — allowlist-only `Origin` reflection, `X-Requested-With: fetch` required on all POST; no `Access-Control-Allow-Origin: *`
- **Body cap** — 256 KB; `Transfer-Encoding: chunked` rejected (`411`); body drained before `403` to prevent TCP RST on Windows
- **Env strip** — subprocess env is allowlist-only (`PATH`, `HOME`, `SYSTEMROOT`, ...) — `GEMINI_API_KEY`, `GITHUB_TOKEN`, `AWS_*`, `NPM_TOKEN`, `NODE_OPTIONS`, `LD_PRELOAD`, `PYTHONPATH` never leak
- **Folder validation** — `C:/Windows`, `C:/Program Files`, `~/.ssh`, `~/.aws`, `AppData` (except `%TEMP%`), `.config`, `.kube`, `.docker`, `.npm`, `.netrc` are blocked
- **Node test resolution** — invokes `node_modules/.bin/{vitest,jest,mocha}` or `node --test` directly; never runs `npm test` (avoids `pretest` / `posttest` hijack)
- **Session token** — Bearer token at `~/.rattel/session.token` required for `/api/contract-verify`; compared with `hmac.compare_digest`
- **CSP** — `default-src 'self'`, `frame-ancestors 'none'`, etc. on JSON responses

## Testing

```bash
py -m unittest discover -s tests -v
# Expected: 94 tests PASS

py scripts/hot_conformance.py --rattel-url http://127.0.0.1:8765
```

Cross-language E2E (optional — needs Node/Go/.NET/Rust toolchains):

```bash
py -m rattel_verify inspect <path-to-project>
```

## Storage

| Path | Purpose |
|---|---|
| `~/.rattel/results/<timestamp>.json` | Reports (last 25 listed by `/api/history`) |
| `~/.rattel/session.token` | Bearer token shared with `haness_be` |
| `~/.rattel/allowed_roots.json` | Optional folder allowlist (UTF-8 with or without BOM) |

## Packaging (desktop app — local)

```powershell
# Requires local desktop/ directory (not published to GitHub)
cd desktop
.\build.ps1
# -> release-desktop\Jaika\Jaika.exe
```

**PyInstaller spec note:** `contracts.py` uses `sys.addaudithook` (dynamic import chain) — the spec must include explicit `hidden_imports` for `rattel_verify.*` and `ns_harness.*` or the EXE will fail to import at runtime.

## License

Personal project. No license file yet — see repository owner.
