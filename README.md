# haness_fe — Local Harness Dashboard

Vanilla HTML/CSS/JS dashboard for the AI coding orchestrator (`haness_be`). **Not a deployed web app** — runs locally on `:5173` alongside `haness_be`, primarily for development and debugging.

## Relationship to other components

One of 4 core libraries in the [Jaika-s-skill](https://github.com/duongtien291102/Jaika-s-skill) repository (per-component branches):

| Branch | Role |
|---|---|
| [`rattel_be`](https://github.com/duongtien291102/Jaika-s-skill/tree/rattel_be) | Verification engine (backend) |
| [`haness_be`](https://github.com/duongtien291102/Jaika-s-skill/tree/haness_be) | AI coding orchestrator (backend) |
| [`rattel_fe`](https://github.com/duongtien291102/Jaika-s-skill/tree/rattel_fe) | Dashboard for `rattel_be` |
| `haness_fe` (this) | Dashboard for `haness_be` |

**End-user product:** `Jaika.exe` — PySide6 desktop app (Windows). Desktop source in `desktop/` (local only — not yet published to GitHub).

## Features

- **Workspace bar** — pick source folder (with Windows folder picker)
- **Task Runner panel** — spec dropdown, spec JSON preview, prompt textarea, Demo Simulation toggle, "Chạy Task" button, elapsed timer + warning after 120s, PASSED / FAILED result card
- **KPI cards + Token Ledger** — Carbon vs Hydrogen vs 0-token local gates
- **Execution Trace timeline** — step-by-step history
- **Negative Space Firewall** — test path/command block (`.env`, `../outside.py`, `git reset --hard`, ...)
- **Active Scope & 4-Gate Verifier** — current spec lock + verify button
- **Demo mode toggle** — 0 USD simulation with clear `mode: demo_simulation` label

## Usage

```bash
# Terminal 1 — backend (haness_be)
cd haness_be
py -m ns_harness serve --port 8766

# Terminal 2 — dashboard (this branch)
cd haness_fe
py -m http.server 5173

# Open http://127.0.0.1:5173
```

Requires `haness_be` on `:8766` (and `rattel_be` on `:8765` for verify).

## Frontend stack

Vanilla HTML5 / CSS / JS. No build step — no npm, no bundler, no framework. Files served directly by `py -m http.server`.

| File | Purpose |
|---|---|
| `index.html` | UI layout, tabs, cache-bust query `?v=N` |
| `app.js` | API client, task runner logic |
| `styles.css` | Styles |

## API calls (all POST include `X-Requested-With: fetch` + `Origin`)

| Endpoint | When |
|---|---|
| `GET /api/health` | On load — server status |
| `GET /api/state` | On load + refresh — full state |
| `GET /api/specs` | Task Runner — populate spec dropdown |
| `GET /api/specs/<task_id>` | Spec preview button |
| `POST /api/run-task` | Task Runner — Chạy Task button |
| `POST /api/workspace` | Workspace bar — apply button |
| `POST /api/spec/load` | Spec load |
| `POST /api/spec/unload` | Spec unload |
| `POST /api/scope` | Active Scope lock |
| `POST /api/guard-check` | Negative Space Firewall tests |
| `POST /api/verify` | 4-Gate Verifier button |
| `POST /api/simulate` | Simulation buttons |
| `POST /api/pick-folder` | Folder picker button |

## Testing

No automated test framework — manual verification via browser. Playwright used during development to check console errors.

## Caching

`index.html` references `app.js?v=N` and `styles.css?v=N`. Bump `N` when modifying those files to force browser cache refresh (`Ctrl+Shift+R` also works).

## License

Personal project. No license file yet — see repository owner.
