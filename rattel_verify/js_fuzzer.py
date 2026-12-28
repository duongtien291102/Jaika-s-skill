"""Zero-token automatic pure-function fuzzer for JS/TS repositories."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from . import governor
import tempfile
from pathlib import Path
from typing import Any

from .project_runner import _build_safe_env

JS_EXTS = {".ts", ".js", ".mjs"}
TEST_PATH_RE = re.compile(r"(^|/)(__tests__|tests?|spec|api)(/|$)|\.(test|spec)\.[cm]?[jt]sx?$", re.IGNORECASE)
UNSAFE_IMPORT_RE = re.compile(
    r"""(?:from\s+["'](?:node:)?(?:fs|child_process|http|https|net|dgram|worker_threads|os|cluster|vm|crypto|dns|tls|react|react-native|expo|express|fastify|pg|mysql2?|mongodb|redis|ioredis|axios)[^"']*["'])"""
    r"""|(?:require\(\s*["'](?:node:)?(?:fs|child_process|http|https|net|dgram|react|express|axios)[^"']*["']\s*\))"""
    r"""|\b(?:process\.env|process\.exit|fetch\s*\(|XMLHttpRequest|localStorage|sessionStorage|window\.|document\.)""",
)
EXPORT_FN_RE = re.compile(
    r"^\s*export\s+(?!async\b)(?:function\s+([A-Za-z_]\w*)\s*\(([^)]{0,200})\)|const\s+([A-Za-z_]\w*)\s*=\s*\(([^)]{0,200})\)\s*(?::[^=]+)?=>)",
    re.MULTILINE,
)

HARNESS_MJS = r"""
import { pathToFileURL } from "node:url";

const targets = JSON.parse(process.argv[2]);
const maxCases = Number(process.argv[3] || 20);
let seed = Number(process.argv[4] || 42) >>> 0;

function rand() {
  seed = (seed * 1664525 + 1013904223) >>> 0;
  return seed / 4294967296;
}

const POOL_NUM = [0, 1, -1, 2, -2, 100, -100, 0.5, -0.5, 1e9, -1e9, Number.MAX_SAFE_INTEGER, Number.MIN_SAFE_INTEGER, NaN, Infinity, -Infinity];
const POOL_STR = ["", " ", "0", "-1", "abc", "hello", "<script>", "Tiếng Việt", "a".repeat(200)];
const POOL_BOOL = [true, false];
const POOL_ANY = [0, 1, -1, "", "0", "abc", true, false, NaN];

function pickValue(kind, idx) {
  if (kind === "number") {
    if (idx < POOL_NUM.length) return POOL_NUM[idx];
    return Math.round((rand() * 20000 - 10000) * 100) / 100;
  }
  if (kind === "string") {
    if (idx < POOL_STR.length) return POOL_STR[idx];
    return "s" + Math.floor(rand() * 100000);
  }
  if (kind === "boolean") {
    return POOL_BOOL[idx % POOL_BOOL.length];
  }
  return POOL_ANY[idx % POOL_ANY.length];
}

const results = { functions_fuzzed: 0, cases_run: 0, findings: [], import_errors: 0 };

for (const target of targets) {
  let mod;
  try {
    mod = await import(pathToFileURL(target.file).href);
  } catch (err) {
    results.import_errors += 1;
    continue;
  }
  for (const fnSpec of target.functions) {
    const fn = mod[fnSpec.name];
    if (typeof fn !== "function") continue;
    results.functions_fuzzed += 1;
    let recorded = false;
    for (let i = 0; i < maxCases; i++) {
      const args = fnSpec.params.map((p, pIdx) => pickValue(p, i + pIdx));
      results.cases_run += 1;
      try {
        fn(...args);
      } catch (err) {
        if (!recorded && (err instanceof RangeError || err instanceof ReferenceError || err instanceof SyntaxError)) {
          recorded = true;
          results.findings.push({
            file: target.rel,
            function: fnSpec.name,
            args: args.map((a) => (Number.isNaN(a) ? "NaN" : a === Infinity ? "Infinity" : a === -Infinity ? "-Infinity" : a)),
            error: `${err?.name || "Error"}: ${String(err?.message || err).slice(0, 160)}`,
          });
        }
      }
    }
  }
}

process.stdout.write(JSON.stringify(results));
"""


def _classify_param(raw_param: str) -> str | None:
    p = raw_param.strip()
    if not p or p.startswith("{") or p.startswith("[") or p.startswith("..."):
        return None
    if ":" in p:
        t = p.split(":", 1)[1].split("=", 1)[0].strip().lower()
        if t in ("number", "bigint"):
            return "number"
        if t == "string":
            return "string"
        if t == "boolean":
            return "boolean"
        if t in ("any", "unknown"):
            return "any"
        # Skip complex object/interface/callback parameters.
        return None
    return "any"


def discover_js_fuzz_targets(root: Path, files: list[str], max_files: int = 25) -> list[dict[str, Any]]:
    targets: list[dict[str, Any]] = []
    for rel in files:
        if len(targets) >= max_files:
            break
        norm = rel.replace("\\", "/")
        if TEST_PATH_RE.search(norm):
            continue
        p = root / rel
        if p.suffix.lower() not in JS_EXTS or p.name.endswith(".d.ts"):
            continue
        if not (norm.startswith(("src/", "lib/", "packages/", "utils/")) or "/" not in norm):
            continue
        try:
            text = p.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        if len(text) > 100_000 or UNSAFE_IMPORT_RE.search(text):
            continue
        fns: list[dict[str, Any]] = []
        for m in EXPORT_FN_RE.finditer(text):
            name = m.group(1) or m.group(3)
            raw_params = (m.group(2) if m.group(1) else m.group(4)) or ""
            if not name or not raw_params.strip():
                continue
            parts = [part.strip() for part in raw_params.split(",") if part.strip()]
            if not (1 <= len(parts) <= 4):
                continue
            kinds = [_classify_param(part) for part in parts]
            if any(k is None for k in kinds):
                continue
            fns.append({"name": name, "params": kinds})
            if len(fns) >= 12:
                break
        if fns:
            targets.append({"rel": norm, "file": str(p.resolve()), "functions": fns})
    return targets


def fuzz_js_project(
    root: Path,
    *,
    files: list[str],
    max_cases: int = 20,
    seed: int = 42,
    timeout_s: int = 15,
) -> dict[str, Any] | None:
    from .trust import require_trust
    require_trust(root)
    targets = discover_js_fuzz_targets(root, files)
    if not targets:
        return None
    if shutil.which("node") is None:
        return None

    tmp_dir = Path(tempfile.mkdtemp(prefix="rattel_jsfuzz_"))
    try:
        harness = tmp_dir / "fuzz.mjs"
        harness.write_text(HARNESS_MJS, encoding="utf-8")
        proc = governor.run(
            ["node", "--no-warnings", str(harness), json.dumps(targets), str(max_cases), str(seed)],
            cwd=str(root),
            env=_build_safe_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
        )
        if proc.returncode != 0 or not (proc.stdout or "").strip():
            return None
        data = json.loads(proc.stdout.strip().splitlines()[-1])
        fuzzed = int(data.get("functions_fuzzed") or 0)
        if fuzzed <= 0:
            return None
        return {
            "runner": "js_fuzz",
            "functions_fuzzed": fuzzed,
            "cases_run": int(data.get("cases_run") or 0),
            "findings": list(data.get("findings") or []),
            "import_errors": int(data.get("import_errors") or 0),
            "targets_scanned": len(targets),
        }
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError, ValueError):
        return None
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def js_fuzz_to_inspect_items(report: dict[str, Any]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    findings = report.get("findings") or []
    for f in findings:
        items.append({
            "kind": "warn",
            "scope": "fuzz",
            "file": str(f.get("file") or ""),
            "title": f"JS Auto-Fuzz · {f.get('function')} ({f.get('file')})",
            "detail": f"args={json.dumps(f.get('args'), ensure_ascii=False)}\n{f.get('error')}",
        })
    items.append({
        "kind": "pass" if not findings else "warn",
        "scope": "fuzz",
        "file": "",
        "title": f"JS Auto-Fuzz · {report['functions_fuzzed']} hàm · {report['cases_run']} ca",
        "detail": (
            f"Đã fuzz tự động {report['functions_fuzzed']} hàm thuần JS/TS "
            f"({report['cases_run']} ca biên & ngẫu nhiên, {len(findings)} cảnh báo)."
        ),
    })
    return items
