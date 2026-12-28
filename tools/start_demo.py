"""Run the discount example through the same local HTTP APIs as the dashboards."""

import argparse
from contextlib import ExitStack
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import os
import shutil
import sys

from threading import Lock, Thread
from time import sleep

import webbrowser


ROOT = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1"


class Workflow:
    def __init__(self):
        self.lock = Lock()
        self.state = {"status": "idle", "steps": []}

    def snapshot(self):
        with self.lock:
            return {**self.state, "steps": list(self.state["steps"]),
                    "live_available": bool(os.environ.get("GEMINI_API_KEY")),
                    "codex_available": bool(shutil.which("codex"))}

    def start(self, mode, workspace=None):
        with self.lock:
            if self.state["status"] == "running":
                raise RuntimeError("Một lượt đang chạy.")
            if mode == "live" and not os.environ.get("GEMINI_API_KEY"):
                raise ValueError("Cần đặt GEMINI_API_KEY rồi khởi động lại máy chủ.")
            self.state = {"status": "running", "mode": mode, "steps": []}
        worker = Thread(target=self.execute, args=(mode, workspace), daemon=True)
        worker.start()
        return worker

    def execute(self, mode, workspace):
        from discount_workflow import new_workspace, run

        def step(number, title, detail):
            with self.lock:
                self.state["steps"].append({"number": number, "title": title, "detail": detail})
            print(f"[{number}/8] {title} · {detail}", flush=True)

        try:
            run(workspace or new_workspace(ROOT), mode, step)
        except Exception as exc:
            with self.lock:
                self.state.update(status="failed", error=str(exc))
        else:
            with self.lock:
                self.state["status"] = "passed"


def dashboard_handler(workflow):
    class Dashboard(SimpleHTTPRequestHandler):
        def reply(self, status, data):
            raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            if self.path == "/workflow":
                self.reply(200, workflow.snapshot())
            else:
                super().do_GET()

        def do_POST(self):
            if self.path not in ("/workflow/demo", "/workflow/live", "/workflow/codex"):
                return self.reply(404, {})
            if (self.headers.get("Host") not in ("localhost:5173", "127.0.0.1:5173")
                    or self.headers.get("Origin") not in ("http://localhost:5173", "http://127.0.0.1:5173")
                    or self.headers.get("X-Requested-With") != "fetch"):
                return self.reply(403, {})
            try:
                workflow.start(self.path.rsplit("/", 1)[1])
            except (RuntimeError, ValueError) as exc:
                return self.reply(409, {"error": str(exc)})
            self.reply(202, workflow.snapshot())

    return partial(Dashboard, directory=str(ROOT / "haness_fe"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    if sys.version_info < (3, 12):
        raise RuntimeError("Demo cần Python 3.12 trở lên.")
    sys.path[:0] = [str(ROOT / "haness_be"), str(ROOT / "rattel_be")]
    os.environ.setdefault("NS_CARBON_MODEL", "gemini-4-carbon")
    os.environ.setdefault("NS_HYDROGEN_MODEL", "gemini-4-neon")
    from ns_harness.server import create_server as haness
    from rattel_verify.server import create_server as rattel

    from discount_workflow import new_workspace
    workspace = new_workspace(ROOT)
    workflow = Workflow()

    with ExitStack() as stack:
        for port, factory in [
            (8765, partial(rattel, workspace_root=workspace)),
            (8766, partial(haness, workspace_root=workspace)),
            (5173, None), (5174, None),
        ]:
            try:
                if factory:
                    server = factory(host=HOST, port=port)
                else:
                    folder = "haness_fe" if port == 5173 else "rattel_fe"
                    handler = partial(SimpleHTTPRequestHandler, directory=str(ROOT / folder))
                    if port == 5173:
                        handler = dashboard_handler(workflow)
                    server = ThreadingHTTPServer((HOST, port), handler)
            except OSError as exc:
                raise RuntimeError(f"Không mở được cổng {port}: {exc}") from exc
            stack.enter_context(server)
            Thread(target=server.serve_forever, daemon=True).start()
            stack.callback(server.shutdown)

        print(f"Workspace: {workspace}", flush=True)
        worker = workflow.start('demo', workspace)
        if args.check_only:
            worker.join()
            if workflow.snapshot()['status'] != 'passed':
                raise RuntimeError(workflow.snapshot().get('error'))
        if not args.check_only:
            print(f"Haness http://{HOST}:5173 · Rattel http://{HOST}:5174\nCtrl+C để dừng.", flush=True)
            webbrowser.open(f"http://{HOST}:5173")
            while True:
                sleep(1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (OSError, RuntimeError) as error:
        sys.exit(str(error))

