#!/usr/bin/env python3
"""Hot conformance test for live running rattel_be (and optional haness_be) servers.

Inspired by harness/harness `make hot-conformance-test`: verifies API contract
and runtime feature parity directly against the live HTTP server process.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from typing import Any


def _request_json(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 5.0,
) -> tuple[int, dict[str, Any], float]:
    hdrs = dict(headers or {})
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            return resp.status, body, round((time.perf_counter() - start) * 1000, 2)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            body = json.loads(raw)
        except json.JSONDecodeError:
            body = {"raw": raw}
        return exc.code, body, round((time.perf_counter() - start) * 1000, 2)


def _check_rattel(base_url: str) -> list[tuple[str, bool, str, float]]:
    base = base_url.rstrip("/")
    results: list[tuple[str, bool, str, float]] = []

    # 1. Health + runtime capabilities
    code, body, ms = _request_json(f"{base}/api/health")
    rt = body.get("runtime") if isinstance(body, dict) else None
    ok = (
        code == 200
        and body.get("service") == "rattel_be"
        and isinstance(body.get("capabilities"), list)
        and isinstance(rt, dict)
        and isinstance(rt.get("features"), list)
    )
    detail = f"HTTP {code}, z3={rt.get('z3_available') if rt else None}, node={rt.get('node_version') if rt else None}"
    results.append(("rattel GET /api/health (runtime)", ok, detail, ms))
    z3_available = bool(rt and rt.get("z3_available"))

    # 2. Presets
    code, body, ms = _request_json(f"{base}/api/presets")
    presets = body.get("presets") if isinstance(body, dict) else None
    ok = code == 200 and isinstance(presets, list) and len(presets) >= 1
    results.append(("rattel GET /api/presets", ok, f"HTTP {code}, count={len(presets) if isinstance(presets, list) else 0}", ms))

    # 3. Jobs
    code, body, ms = _request_json(f"{base}/api/jobs")
    ok = code == 200 and isinstance(body.get("jobs"), list)
    results.append(("rattel GET /api/jobs", ok, f"HTTP {code}", ms))

    # 4. History
    code, body, ms = _request_json(f"{base}/api/history")
    hist = body.get("history") if isinstance(body, dict) else None
    has_level_key = (not hist) or ("verification_level" in hist[0])
    ok = code == 200 and isinstance(hist, list) and has_level_key
    results.append(("rattel GET /api/history (verification_level)", ok, f"HTTP {code}, rows={len(hist) if isinstance(hist, list) else 0}", ms))

    # 5. CSRF guard check (missing X-Requested-With -> 403)
    code, _, ms = _request_json(f"{base}/api/verify-snippet", method="POST", payload={"source": ""})
    results.append(("rattel POST CSRF guard (403)", code == 403, f"HTTP {code}", ms))

    # 6. verify-snippet safe_wallet (+ Z3 PROVEN_ALL_X when available)
    safe_src = (
        "from rattel_verify import contract\n"
        "@contract(requires=[lambda a, b: a >= 0 and b > 0], ensures=[lambda result, a, b: result == a + b])\n"
        "def add_pos(a: int, b: int) -> int:\n"
        "    return a + b\n"
    )
    code, body, ms = _request_json(
        f"{base}/api/verify-snippet",
        method="POST",
        payload={"source": safe_src},
        headers={"X-Requested-With": "fetch"},
    )
    smt = body.get("smt") or {}
    smt_ok = (not z3_available) or (smt.get("available") is True and smt.get("proven_count") == 1)
    ok = code == 200 and body.get("passed") is True and "integrity_warnings" in body and smt_ok
    results.append(("rattel POST /api/verify-snippet (PROVEN_ALL_X)", ok, f"HTTP {code}, passed={body.get('passed')}, smt_proven={smt.get('proven_count')}", ms))

    # 7. verify-snippet trivial contract rejected
    trivial_src = (
        "from rattel_verify import contract\n"
        "@contract(ensures=[lambda result: True])\n"
        "def fake(x: int) -> int:\n"
        "    return x\n"
    )
    code, body, ms = _request_json(
        f"{base}/api/verify-snippet",
        method="POST",
        payload={"source": trivial_src},
        headers={"X-Requested-With": "fetch"},
    )
    rules = {v.get("rule") for v in (body.get("violations") or [])}
    ok = code == 200 and body.get("passed") is False and "trivial_contract_predicate" in rules
    results.append(("rattel POST /api/verify-snippet (proof integrity)", ok, f"HTTP {code}, rules={sorted(r for r in rules if r)}", ms))

    # 8. verify-snippet broken_discount (int) finds Z3 counterexample when Z3 available
    if z3_available:
        broken_src = (
            "from rattel_verify import contract\n"
            "@contract(requires=[lambda p, pct: p >= 0 and pct >= 0], ensures=[lambda result, p: 0 <= result <= p])\n"
            "def disc(p: int, pct: int) -> int:\n"
            "    return p * (100 - pct) // 100\n"
        )
        code, body, ms = _request_json(
            f"{base}/api/verify-snippet",
            method="POST",
            payload={"source": broken_src},
            headers={"X-Requested-With": "fetch"},
        )
        smt = body.get("smt") or {}
        ok = code == 200 and body.get("passed") is False and smt.get("counterexample_count") == 1
        results.append(("rattel POST /api/verify-snippet (COUNTEREXAMPLE)", ok, f"HTTP {code}, ce={smt.get('counterexample_count')}", ms))

        float_src = (
            "from rattel_verify import contract\n"
            "@contract(ensures=[lambda result, x: result > x])\n"
            "def inc_float(x: float) -> float:\n"
            "    return x + 1.0\n"
        )
        code, body, ms = _request_json(
            f"{base}/api/verify-snippet",
            method="POST",
            payload={"source": float_src},
            headers={"X-Requested-With": "fetch"},
        )
        smt_fns = (body.get("smt") or {}).get("functions") or []
        ok = code == 200 and smt_fns and smt_fns[0].get("status") == "UNSUPPORTED" and smt_fns[0].get("detail") == "float_semantics"
        results.append(("rattel POST /api/verify-snippet (float UNSUPPORTED)", ok, f"HTTP {code}, status={smt_fns[0].get('status') if smt_fns else None}", ms))

    return results


def _check_haness(base_url: str) -> list[tuple[str, bool, str, float]]:
    base = base_url.rstrip("/")
    results: list[tuple[str, bool, str, float]] = []

    code, body, ms = _request_json(f"{base}/api/health")
    rt = body.get("runtime") if isinstance(body, dict) else None
    ok = code == 200 and body.get("service") == "haness_be" and isinstance(rt, dict) and isinstance(rt.get("features"), list)
    results.append(("haness GET /api/health (runtime)", ok, f"HTTP {code}, node={rt.get('node_version') if rt else None}", ms))

    code, body, ms = _request_json(f"{base}/api/state")
    results.append(("haness GET /api/state", code == 200 and "policy" in body, f"HTTP {code}", ms))

    code, body, ms = _request_json(f"{base}/api/specs")
    results.append(("haness GET /api/specs", code == 200 and isinstance(body.get("specs"), list), f"HTTP {code}", ms))
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Hot conformance test for live Jaika backend server(s).")
    parser.add_argument("--rattel-url", default="http://127.0.0.1:8765", help="Live rattel_be base URL")
    parser.add_argument("--haness-url", default="", help="Optional live haness_be base URL (e.g. http://127.0.0.1:8766)")
    args = parser.parse_args()

    all_checks: list[tuple[str, bool, str, float]] = []
    try:
        all_checks.extend(_check_rattel(args.rattel_url))
    except OSError as exc:
        all_checks.append(("rattel reachability", False, str(exc), 0.0))

    if args.haness_url:
        try:
            all_checks.extend(_check_haness(args.haness_url))
        except OSError as exc:
            all_checks.append(("haness reachability", False, str(exc), 0.0))

    failed = 0
    for name, ok, detail, ms in all_checks:
        tag = "PASS" if ok else "FAIL"
        if not ok:
            failed += 1
        print(f"[{tag}] {name:<50} {ms:6.2f} ms  ({detail})")

    print(f"\nSummary: {len(all_checks) - failed}/{len(all_checks)} passed")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
