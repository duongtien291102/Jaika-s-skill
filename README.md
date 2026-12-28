# rattel_fe — Local Rattle Dashboard

Vanilla HTML/CSS/JS dashboard for the Rattle verification engine (`rattel_be`). **Not a deployed web app** — runs locally on `:5174` alongside `rattel_be`, primarily for development and debugging.

## Relationship to other components

One of 4 core libraries in the [Jaika-s-skill](https://github.com/duongtien291102/Jaika-s-skill) repository (per-component branches):

| Branch | Role |
|---|---|
| [`rattel_be`](https://github.com/duongtien291102/Jaika-s-skill/tree/rattel_be) | Verification engine (backend) |
| [`haness_be`](https://github.com/duongtien291102/Jaika-s-skill/tree/haness_be) | AI coding orchestrator (backend) |
| `rattel_fe` (this) | Dashboard for `rattel_be` |
| [`haness_fe`](https://github.com/duongtien291102/Jaika-s-skill/tree/haness_fe) | Dashboard for `haness_be` |

**End-user product:** `Jaika.exe` — PySide6 desktop app (Windows). It bundles these core libraries. Desktop source in `desktop/` (local only — not yet published to GitHub).

## Features

- **Snippet analysis tab** — pick a preset or paste Python code; view Negative-Space Proof Matrix (`PROVEN ABSENT` / `VIOLATION` / `unconstrained`), AST diagnostics per line, Z3 `∀x` proofs (`PROVEN_ALL_X` / `COUNTEREXAMPLE` / `UNVERIFIED` / `UNSUPPORTED`), and runtime results
- **Workspace scan tab** — enter folder path, run `project-inspect` (multi-language tests + report + `PASS_STRONG` / `PASS_PARTIAL` / `PASS_TRIVIAL` badge), or AST-only scan; browse history
- **SSE streaming** — live log output with elapsed timer and Cancel button during long-running test suites
- **Browser AST fallback** — if backend unreachable, falls back to browser-side pattern analysis

## Usage

```bash
# Terminal 1 — backend (rattel_be)
cd rattel_be
py -m rattel_verify serve --port 8765

# Terminal 2 — dashboard (this branch)
cd rattel_fe
py -m http.server 5174

# Open http://127.0.0.1:5174
```

Requires `rattel_be` running on `:8765` for full functionality.

## Frontend stack

Vanilla HTML5 / CSS / JS. No build step — no npm, no bundler, no framework. Files served directly by `py -m http.server`.

| File | Purpose |
|---|---|
| `index.html` | UI layout, tabs, cache-bust query `?v=N` |
| `app.js` | API client, AST fallback, SSE stream reader |
| `styles.css` | Styles |

## API calls (all POST include `X-Requested-With: fetch` + `Origin`)

| Endpoint | When |
|---|---|
| `GET /api/health` | On load — server status |
| `GET /api/presets` | Snippet tab — populate dropdown |
| `GET /api/history` | History panel refresh |
| `POST /api/verify-snippet` | Snippet tab — verify button |
| `POST /api/scan-workspace` | Workspace tab — AST-only scan |
| `POST /api/project-inspect-stream` | Workspace tab — SSE stream (live logs + report) |
| `POST /api/cancel` | Cancel button during stream |
| `POST /api/pick-folder` | Folder picker button |

## Testing

No automated test framework — manual verification via browser. Playwright used during development to check console errors.

## Caching

`index.html` references `app.js?v=N` and `styles.css?v=N`. Bump `N` when modifying those files to force browser cache refresh (`Ctrl+Shift+R` also works).

## License

Personal project. No license file yet — see repository owner.
