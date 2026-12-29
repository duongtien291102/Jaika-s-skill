"""Native Windows entry point for Jaika.

Designed with:
- negative-space-thinking: read-only file explorer, fail-closed sensitive-file
  preview block (via rattel_verify.security.is_sensitive_path), explicit
  "what this mode does / does NOT do" invariants, zero destructive UI actions.
- apple-design: material weight hierarchy, light-catching top edges, optical
  typography scale, instant :pressed feedback, interruptible sidebar toggle,
  4-state semantic feedback (idle / running / pass / fail), and direct labels.
"""
import ctypes
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest


def child_tests():
    # A windowed executable has no Python console streams. Rattel supplies a pipe.
    sys.path.insert(0, os.getcwd())
    sys.dont_write_bytecode = True
    start_dir = sys.argv[sys.argv.index("-s") + 1] if "-s" in sys.argv else "."
    suite = unittest.defaultTestLoader.discover(start_dir)
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    import msvcrt
    handle = ctypes.windll.kernel32.GetStdHandle
    handle.restype = ctypes.c_void_p
    with os.fdopen(msvcrt.open_osfhandle(handle(-11), os.O_BINARY), "wb") as pipe:
        pipe.write(stream.getvalue().encode("utf-8"))
    return 0 if result.wasSuccessful() and result.testsRun else 1


if sys.argv[1:3] == ["-m", "unittest"]:
    sys.exit(child_tests())

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QThread, Qt, Signal, QSettings
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QInputDialog, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox,
    QPlainTextEdit, QProgressBar, QPushButton, QSplitter, QStackedWidget,
    QTabWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)
from haness_pipeline import WorkflowPicker, matches_scope, run_pipeline
from haness_history import HanessHistory, now, save_run
from discount_workflow import new_workspace, run
from project_workflow import project_copy, editable_files, execute_suite, find_python_executable, repair, run_project
from rattel_verify.history import DEFAULT_HISTORY_DIR, diff_path, list_reports, report_items
from rattel_verify.security import is_sensitive_path, mask_secrets

IGNORED_TREE_DIRS = {
    ".git", "node_modules", "__pycache__", ".venv", "venv",
    "dist", "build", "target", "coverage", ".demo-runs", ".pytest_cache",
}
RECENT_FILE = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Jaika" / "recent.json"
MAX_PREVIEW_BYTES = 65536

ENGINE_BOUNDARIES = {
    "rattel": (
        "Chạy test cục bộ và kiểm tra AnTT hoặc target Rattle đã chọn",
        "Không sửa code · không gọi AI · 0 token · tự bỏ qua tệp nhạy cảm",
    ),
    "haness": (
        "Đề xuất sửa mã theo yêu cầu & xuất changes.diff riêng",
        "Không ghi đè thẳng file gốc · không đụng tệp test hoặc .env",
    ),
    "combined": (
        "Sao chép dự án → Rattel test trước → Codex sửa bản sao → test lại & diff",
        "Không sửa thư mục gốc · không copy node_modules/dist · tự loại secret",
    ),
}

APP_QSS = """
QMainWindow, QWidget {
    background-color: #121720;
    color: #E6EAF0;
    font-family: "Segoe UI Variable Text", "Segoe UI", system-ui, sans-serif;
    font-size: 13px;
}
QLabel {
    background-color: transparent;
    border: none;
}

/* --- Material Hierarchy: Sidebar (heavier, deeper) --- */
#Sidebar {
    background-color: #0C1016;
    border-right: 1px solid #1C2330;
}
#BrandTitle {
    font-family: "Segoe UI Variable Display", "Segoe UI", system-ui, sans-serif;
    font-size: 16px;
    font-weight: 700;
    color: #F3F5F8;
}
#BrandSub {
    font-size: 11px;
    color: #6B7688;
}
#SectionLabel {
    font-size: 10px;
    font-weight: 700;
    color: #5E6A7D;
    letter-spacing: 0.9px;
    padding-top: 8px;
    padding-left: 2px;
}

/* --- Workspace Chrome & Cards (light-catching top edge) --- */
#TopBar {
    background-color: #161C27;
    border: 1px solid #222B3B;
    border-top: 1px solid #2C374C;
    border-radius: 10px;
}
#Breadcrumb {
    font-size: 11px;
    color: #6E7A8D;
    letter-spacing: 0.3px;
}
#PageTitle {
    font-family: "Segoe UI Variable Display", "Segoe UI", system-ui, sans-serif;
    font-size: 19px;
    font-weight: 700;
    color: #F3F5F8;
}
#ProjectPill {
    background-color: #0F141D;
    border: 1px solid #222B3B;
    border-radius: 6px;
    padding: 3px 9px;
    font-family: Consolas, monospace;
    font-size: 11.5px;
    color: #93A0B4;
}
#BoundaryCard {
    background-color: #151B25;
    border: 1px solid #202836;
    border-top: 1px solid #283244;
    border-radius: 8px;
}
#BoundaryDo {
    color: #C7D0DC;
    font-size: 12px;
    font-weight: 600;
}
#BoundaryNot {
    color: #7D899C;
    font-size: 11.5px;
}
#PreviewFrame {
    background-color: #151B25;
    border: 1px solid #222B3B;
    border-top: 1px solid #2C374C;
    border-radius: 9px;
}
#EmptyStateCard {
    background-color: #0E131B;
    border: 1px solid #1E2634;
    border-radius: 9px;
}
#EmptyTitle {
    font-size: 14px;
    font-weight: 600;
    color: #C7D0DC;
}
#EmptySub {
    font-size: 12px;
    color: #6E7A8D;
}
#StatusPill {
    border-radius: 10px;
    padding: 3px 10px;
    font-size: 11.5px;
    font-weight: 600;
    background-color: #1B2330;
    color: #9CA6B6;
    border: 1px solid #283346;
}
#StatusFooter {
    font-size: 11.5px;
    color: #7D899C;
    padding-top: 4px;
    border-top: 1px solid #18202D;
}

/* --- Controls with Instant :pressed Feedback --- */
QPushButton {
    background-color: #1C2432;
    color: #E2E8F0;
    border: 1px solid #2B3648;
    border-top: 1px solid #364359;
    border-radius: 7px;
    padding: 6px 12px;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #253042;
    border-color: #3A4860;
}
QPushButton:pressed {
    background-color: #151B26;
    border-color: #263143;
}
QPushButton:disabled {
    color: #4A5568;
    background-color: #141923;
    border-color: #1E2633;
}
QPushButton#IconBtn {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 0px;
    min-width: 30px;
    max-width: 30px;
    min-height: 30px;
    max-height: 30px;
    color: #93A0B4;
    font-size: 15px;
}
QPushButton#IconBtn:hover {
    background-color: #1F2838;
    color: #F3F5F8;
}
QPushButton#IconBtn:pressed {
    background-color: #161C27;
}
QPushButton#PrimaryBtn {
    background-color: #10B981;
    color: #052017;
    border: 1px solid #10B981;
    border-top: 1px solid #34D399;
    border-radius: 7px;
    font-weight: 700;
    padding: 7px 16px;
}
QPushButton#PrimaryBtn:hover {
    background-color: #22C992;
    border-color: #22C992;
}
QPushButton#PrimaryBtn:pressed {
    background-color: #0D9E6E;
    border-color: #0D9E6E;
}
QPushButton#PrimaryBtn:disabled {
    background-color: #18322A;
    color: #4B6E63;
    border-color: #18322A;
}
QPushButton#NavBtn {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    text-align: left;
    padding: 7px 10px;
    color: #8E9AAF;
    font-weight: 500;
}
QPushButton#NavBtn:hover {
    background-color: #161D29;
    color: #E6EAF0;
}
QPushButton#NavBtn:pressed {
    background-color: #121822;
}
QPushButton#NavBtn:checked {
    background-color: #142A23;
    border: 1px solid #1D4B3C;
    color: #34D399;
    font-weight: 600;
}

QComboBox, QLineEdit {
    background-color: #0E131B;
    color: #E6EAF0;
    border: 1px solid #263042;
    border-radius: 7px;
    padding: 6px 10px;
}
QComboBox:hover, QLineEdit:hover {
    border-color: #344158;
}
QComboBox:focus, QLineEdit:focus {
    border-color: #10B981;
}
QComboBox::drop-down {
    border: none;
    width: 22px;
}
QComboBox QAbstractItemView {
    background-color: #161C27;
    color: #E6EAF0;
    selection-background-color: #142A23;
    selection-color: #34D399;
    border: 1px solid #2B3648;
    border-radius: 6px;
}

/* --- Data Surfaces --- */
QListWidget, QTreeWidget {
    background-color: #0E131B;
    border: 1px solid #1E2634;
    border-radius: 9px;
    padding: 5px;
    outline: none;
}
QTreeWidget#SidebarTree, QListWidget#RecentList {
    background-color: #090C11;
    border: 1px solid #18202C;
    border-radius: 7px;
    font-size: 12px;
}
QListWidget::item, QTreeWidget::item {
    padding: 5px 7px;
    border-radius: 5px;
}
QListWidget::item:hover, QTreeWidget::item:hover {
    background-color: #161D29;
}
QListWidget::item:selected, QTreeWidget::item:selected {
    background-color: #142A23;
    color: #34D399;
}
QPlainTextEdit {
    background-color: #0A0E14;
    color: #D1D8E2;
    border: 1px solid #1E2634;
    border-radius: 7px;
    padding: 9px;
    font-family: Consolas, monospace;
    font-size: 12.5px;
}
QProgressBar {
    background-color: #161C27;
    border: 1px solid #202836;
    border-radius: 5px;
    height: 14px;
    text-align: center;
    font-size: 10.5px;
    color: #C7D0DC;
}
QProgressBar::chunk {
    background-color: #10B981;
    border-radius: 4px;
}
QTabWidget::pane {
    border: 1px solid #1E2634;
    border-radius: 8px;
    background-color: #0E131B;
}
QTabBar::tab {
    background-color: transparent;
    color: #7D899C;
    padding: 7px 14px;
    border-bottom: 2px solid transparent;
    font-weight: 500;
}
QTabBar::tab:selected {
    color: #34D399;
    border-bottom: 2px solid #10B981;
}
QTabBar::tab:hover {
    color: #E6EAF0;
}
QSplitter::handle {
    background-color: transparent;
}
QSplitter::handle:horizontal { width: 6px; }
QSplitter::handle:vertical { height: 6px; }
"""


def _asset_path(name: str) -> Path | None:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    for candidate in (base / "desktop" / name, Path(__file__).resolve().parent / name):
        if candidate.is_file():
            return candidate
    return None


def _load_recent() -> list[str]:
    try:
        data = json.loads(RECENT_FILE.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [str(x) for x in data if Path(str(x)).is_dir()][:6]
    except (OSError, ValueError):
        pass
    return []


def _save_recent(paths: list[str]) -> None:
    try:
        RECENT_FILE.parent.mkdir(parents=True, exist_ok=True)
        RECENT_FILE.write_text(json.dumps(paths[:6], ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def _format_rattel_suite_summary(commands: list[dict], verdict: str) -> tuple[str, list[str]]:
    suite_total = len(commands)
    suite_pass = sum(1 for c in commands if c.get("kind") == "pass")
    test_pass = 0
    test_total = 0
    any_parsed = False
    lines: list[str] = []
    for cmd in commands:
        kind = str(cmd.get("kind") or "info").upper()
        title = str(cmd.get("title") or "test")
        tr = cmd.get("test_result") if isinstance(cmd.get("test_result"), dict) else {}
        parts: list[str] = []
        if tr.get("parsed_ok"):
            any_parsed = True
            p = int(tr.get("passed") or 0)
            t = int(tr.get("total") or 0)
            f = int(tr.get("failed") or 0)
            test_pass += p
            test_total += t
            count_text = f"{p}/{t}"
            if f:
                count_text += f" ({f} fail)"
            parts.append(count_text)
        cov = tr.get("coverage")
        if isinstance(cov, dict) and cov.get("TOTAL") is not None:
            parts.append(f"cov {cov['TOTAL']}%")
        line = f"  [{kind}] {title}" + (f" · {' · '.join(parts)}" if parts else "")
        lines.append(line)
        if kind == "FAIL" and not tr.get("parsed_ok"):
            for raw_line in str(cmd.get("detail") or "").splitlines():
                stripped = raw_line.strip()
                if stripped and not stripped.startswith("exit=") and not stripped.startswith("file://"):
                    lines.append(f"    ↳ {stripped[:140]}")
                    break
        elif tr.get("coverage_note") and kind == "PASS":
            lines.append(f"    ↳ {str(tr['coverage_note'])[:140]}")
    if suite_total == 1 and any_parsed:
        badge = f"Test: {verdict} ({test_pass}/{test_total})"
    elif suite_total > 1:
        badge = f"Test: {verdict} ({suite_pass}/{suite_total} suite"
        badge += f" · {test_pass}/{test_total})" if any_parsed else ")"
    else:
        badge = f"Test: {verdict}"
    return badge, lines


class Runner(QThread):
    progress = Signal(int, str, str)
    completed = Signal(str, str)
    failed = Signal(str)

    def __init__(self, engine, mode, project, request, parent, codex_options=None, recipe=None):
        super().__init__(parent)
        self.mode = mode
        self.project = project
        self.engine = engine
        self.request = request
        self.recipe = recipe or {}
        self.codex_options = codex_options

    def run(self):
        try:
            root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
            runs = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Jaika" / "runs"
            if self.project is None:
                raise RuntimeError("Chưa chọn thư mục dự án.")
            source = self.project
            if self.engine not in ("rattel", "rattel_ai", "haness"):
                from rattel_verify.trust import ISOLATION_REQUIRED
                raise PermissionError(ISOLATION_REQUIRED)
            if self.engine == "rattel_ai":
                from rattel_ai_assist import boost_tests_with_ai, triage_rattel_report, provider_call

                opts = dict(self.codex_options or {})
                provider = opts.get("provider", "gemini")
                model = opts.get("model", "")
                api_key = opts.get("api_key", "")
                self.progress.emit(1, "Rattel quét ban đầu", str(source))
                key, report, commands, _ = execute_suite(source, find_python_executable(source), target=self.request, cancel=self.isInterruptionRequested)
                verdict = report["quality_gate"]
                badge, _ = _format_rattel_suite_summary(commands, report["test_status"])
                vlevel = str(report.get("verification_level") or "")
                if self.isInterruptionRequested():
                    self.completed.emit(key, f"{badge} · Gate: INCOMPLETE · CANCELLED")
                    return
                triage_text = ""
                if not self.isInterruptionRequested() and any(i.get("kind") in ("fail", "warn") for i in (report.get("items") or [])):
                    self.progress.emit(2, f"AI phân tích nguyên nhân ({provider})", f"{badge} · {vlevel}")
                    try:
                        triage_text = provider_call(lambda: triage_rattel_report(report, provider=provider, model=model, api_key=api_key), self.isInterruptionRequested)
                    except Exception as exc:
                        triage_text = "SKIPPED · " + type(exc).__name__
                    self.progress.emit(2, "Kết quả AI Root-Cause Triage", triage_text)
                else:
                    self.progress.emit(2, "AI Root-Cause Triage", "Không có lỗi hoặc cảnh báo nào.")
                runs.mkdir(parents=True, exist_ok=True)
                output = Path(tempfile.mkdtemp(prefix="rattel-ai-", dir=runs))
                if triage_text:
                    (output / "triage.txt").write_text(mask_secrets(triage_text), encoding="utf8")
                boost = boost_tests_with_ai(
                    source, report, output,
                    provider=provider, model=model, api_key=api_key,
                    python_executable=find_python_executable(source),
                    project_copy_fn=project_copy,
                    execute_suite_fn=execute_suite, cancelled=self.isInterruptionRequested,
                    on_step=self.progress.emit,
                )
                detail_5 = f"AI Test Booster: {boost['status']} · {boost['reason']}"
                if boost.get("diff_file"):
                    detail_5 += f"\nDiff: {boost['diff_file']}"
                self.progress.emit(5, "Tổng kết Rattel + AI", detail_5)
                final_summary = f"{badge} · Contract: {report.get('contract_status','NOT_RUN')} · Fuzz: {report.get('fuzz_status','NOT_RUN')} · PBT: {report.get('pbt_status','NOT_RUN')} · Z3: {report['smt']['status']} · Gate: {verdict} · AI Test: {boost['status']}"
                if self.isInterruptionRequested():
                    final_summary = f"{badge} · AI CANCELLED · Gate: {verdict}"
                self.completed.emit(key, final_summary + " · " + boost["reason"] + " · " + str(output))
                return
            if self.engine == "rattel":
                self.progress.emit(1, "Mở dự án", str(source))
                self.progress.emit(2, "Rattel kiểm tra và chạy test", str(source))
                key, report, commands, skipped = execute_suite(
                    source, find_python_executable(source), cancel=self.isInterruptionRequested, target=self.request, profile=self.recipe.get("profile","STANDARD"),
                    check_proof=lambda: self.progress.emit(3, "Kiểm tra chứng minh", self.request or str(source)))
                verdict = report["quality_gate"]
                proof = report["items"][-1]
                proof_status = {"pass": "PASS", "fail": "FAIL", "skip": "Chưa kiểm tra"}[proof["kind"]]
                label = "Build Rattle" if self.request else "Chứng minh"
                badge, suite_lines = _format_rattel_suite_summary(commands, report["test_status"])
                vlevel = str(report.get("verification_level") or "")
                summary = f"{badge} · Contract: {report.get('contract_status','NOT_RUN')} · Fuzz: {report.get('fuzz_status','NOT_RUN')} · PBT: {report.get('pbt_status','NOT_RUN')}"
                if report.get("cancelled") or report.get("incomplete_reason") == "CANCELLED":
                    summary += " · CANCELLED"
                summary += f" · Gate: {report.get('quality_gate', '—')} · Z3: {report['smt']['status']}"
                if proof["kind"] != "skip" or self.request or (source / "antt-project.json").is_file():
                    summary += f" · {label}: {proof_status}"
                if report["total_violations"]:
                    summary += f" · Hợp đồng: FAIL ({report['total_violations']})"
                step4_detail = f"{summary} · #{key}"
                extra_lines = list(suite_lines)
                for item in report.get("items") or []:
                    if item.get("scope") in ("static", "fuzz"):
                        ikind = str(item.get("kind") or "info").upper()
                        extra_lines.append(f"  [{ikind}] {item.get('title')}")
                        if ikind in ("FAIL", "WARN") and item.get("detail"):
                            first = next(
                                (ln.strip() for ln in str(item["detail"]).splitlines()
                                 if ln.strip() and not ln.strip().startswith("exit=")),
                                "",
                            )
                            if first:
                                extra_lines.append(f"    ↳ {first[:140]}")
                cov_warnings = report.get("coverage_warnings") or []
                if cov_warnings:
                    extra_lines.append("  Chưa bao phủ: " + " · ".join(str(w) for w in cov_warnings))
                if extra_lines:
                    step4_detail += "\n" + "\n".join(extra_lines)
                self.progress.emit(4, "Lưu báo cáo", step4_detail)
                self.completed.emit(key, summary)
                return
            if self.engine == "haness":

                runs.mkdir(parents=True, exist_ok=True)
                output = Path(tempfile.mkdtemp(prefix="haness-", dir=runs))
                self.haness_id = output.name
                record = dict(id=output.name, started=now(), status="Chưa kết thúc", project=str(source),
                              request=mask_secrets(self.request), model=(self.codex_options or {}).get("model", ""))
                record["recipe"] = self.recipe
                save_run(runs, record)
                if self.recipe.get("kind") == "pipeline":
                    run_pipeline(source, output, runs, record, self.recipe, self.progress.emit)
                    record.update(status="Hoàn tất", ended=now())
                    save_run(runs, record)
                    self.completed.emit(str(output / "artifact.zip") if record.get("artifact") else str(output),
                                        "Pipeline · Build và test đạt" + (" · đã tạo ZIP" if record.get("artifact") else ""))
                    return
                self.progress.emit(1, "Đọc yêu cầu và phạm vi mã", self.request)
                def record_context(manifest):
                    record["context"] = manifest
                    save_run(runs, record)
                def record_model(name):
                    record["resolved_model"] = name
                    save_run(runs, record)
                files = [p for p in editable_files(source) if matches_scope(p, self.recipe.get("scope", ""))]
                if not files:
                    raise ValueError("Không tìm thấy file mã nguồn có thể sửa.")
                self.progress.emit(2, "Haness gọi Codex để sửa mã", str(source))
                changes = repair(source, files, self.request, destination=output,
                                 codex_options={**(self.codex_options or {}), "record_model": record_model},
                                 record_context=record_context)
                patch = output / "changes.diff"
                patch.write_text(mask_secrets("\n".join(line for _, lines in changes for line in lines)), encoding="utf-8")
                self.progress.emit(3, "Lưu file đã sửa và diff", str(output))
                record.update(status="Hoàn tất", ended=now(), diffs=dict(changes))
                save_run(runs, record)
                self.completed.emit(str(patch), "Haness · đã tạo bản sửa")
                return
            if self.project:
                after, message = run_project(self.project, runs, self.progress.emit, codex_options=self.codex_options)
                self.completed.emit(after, message)
                return
            workspace = new_workspace(root, runs)
            _, after = run(workspace, self.mode, self.progress.emit, local=True, codex_options=self.codex_options)
            self.completed.emit(after, "PASS · test_reject_over_100 đã đạt sau khi sửa")
        except Exception as exc:
            if self.engine == "haness" and hasattr(self, "haness_id"):
                record.update(status="Lỗi", ended=now(), error=mask_secrets(str(exc)))
                try:
                    save_run(runs, record)
                except OSError as storage_error:
                    self.failed.emit(mask_secrets(f"{exc} · Không lưu được lịch sử: {storage_error}"))
                    return
            self.failed.emit(mask_secrets(str(exc)))


def viewer():
    box = QPlainTextEdit()
    box.setReadOnly(True)
    box.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
    return box


class Jaika(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Jaika • Haness & Rattel")
        self.resize(1240, 780)
        self.worker = None
        self.api_key = ""
        self.gemini_api_key = os.environ.get("GEMINI_API_KEY", "")
        self.settings = QSettings("Jaika", "Desktop")
        self.provider = self.settings.value("ai/provider", "gemini" if self.gemini_api_key else "codex", type=str)
        if self.provider not in ("codex", "gemini"):
            self.provider = "codex"
        self.model = self.settings.value("codex/model", "", type=str)
        self.gemini_model = self.settings.value("gemini/model", "gemini-2.5-flash", type=str)
        self.project: Path | None = None
        self.patch: Path | None = None
        self.recent_projects = _load_recent()
        self.pairs: dict[str, str] = {}
        self._sidebar_open = True
        self._sidebar_target_w = 276
        self._sidebar_anim: QPropertyAnimation | None = None

        root_layout = QHBoxLayout()
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        container = QWidget()
        container.setLayout(root_layout)
        self.setCentralWidget(container)

        # ===== LEFT SIDEBAR (Heavier material, strictly read-only explorer) =====
        self.sidebar = QFrame()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setMinimumWidth(0)
        self.sidebar.setMaximumWidth(self._sidebar_target_w)
        self.sidebar.setFixedWidth(self._sidebar_target_w)
        sb_layout = QVBoxLayout(self.sidebar)
        sb_layout.setContentsMargins(14, 16, 14, 12)
        sb_layout.setSpacing(7)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        logo_lbl = QLabel()
        png = _asset_path("jaika.png")
        if png:
            logo_lbl.setPixmap(
                QPixmap(str(png)).scaled(
                    32, 32,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
        brand_row.addWidget(logo_lbl)
        brand_text = QVBoxLayout()
        brand_text.setSpacing(0)
        t_lbl = QLabel("Jaika")
        t_lbl.setObjectName("BrandTitle")
        s_lbl = QLabel("Haness & Rattel")
        s_lbl.setObjectName("BrandSub")
        brand_text.addWidget(t_lbl)
        brand_text.addWidget(s_lbl)
        brand_row.addLayout(brand_text)
        brand_row.addStretch()
        sb_layout.addLayout(brand_row)

        nav_lbl = QLabel("ĐIỀU HƯỚNG")
        nav_lbl.setObjectName("SectionLabel")
        sb_layout.addWidget(nav_lbl)

        self.nav_run = QPushButton("▸  Chạy tác vụ")
        self.nav_run.setObjectName("NavBtn")
        self.nav_run.setCheckable(True)
        self.nav_run.setChecked(True)
        self.nav_run.clicked.connect(lambda: self.switch_page(0))
        sb_layout.addWidget(self.nav_run)

        self.nav_haness = QPushButton("Lịch sử Haness")
        self.nav_haness.setObjectName("NavBtn")
        self.nav_haness.setCheckable(True)
        self.nav_haness.clicked.connect(lambda: self.switch_page(2))
        sb_layout.addWidget(self.nav_haness)

        self.nav_history = QPushButton("≡  Lịch sử Rattel")
        self.nav_history.setObjectName("NavBtn")
        self.nav_history.setCheckable(True)
        self.nav_history.clicked.connect(lambda: self.switch_page(1))
        sb_layout.addWidget(self.nav_history)

        proj_lbl = QLabel("DỰ ÁN")
        proj_lbl.setObjectName("SectionLabel")
        sb_layout.addWidget(proj_lbl)

        proj_btns = QHBoxLayout()
        proj_btns.setSpacing(6)
        self.select_folder = QPushButton("Mở thư mục…")
        self.select_folder.clicked.connect(self.choose_project)
        proj_btns.addWidget(self.select_folder)
        sb_layout.addLayout(proj_btns)

        tree_lbl = QLabel("TỆP DỰ ÁN (CHỈ ĐỌC)")
        tree_lbl.setObjectName("SectionLabel")
        sb_layout.addWidget(tree_lbl)

        self.file_tree = QTreeWidget()
        self.file_tree.setObjectName("SidebarTree")
        self.file_tree.setHeaderHidden(True)
        self.file_tree.itemExpanded.connect(self._on_tree_expand)
        self.file_tree.itemClicked.connect(self._on_tree_click)
        sb_layout.addWidget(self.file_tree, stretch=1)

        recent_lbl = QLabel("MỞ GẦN ĐÂY")
        recent_lbl.setObjectName("SectionLabel")
        sb_layout.addWidget(recent_lbl)

        self.recent_list = QListWidget()
        self.recent_list.setObjectName("RecentList")
        self.recent_list.setMaximumHeight(112)
        self.recent_list.itemClicked.connect(self._on_recent_click)
        sb_layout.addWidget(self.recent_list)

        self.sidebar_status = QLabel("●  Sẵn sàng")
        self.sidebar_status.setObjectName("StatusFooter")
        sb_layout.addWidget(self.sidebar_status)

        root_layout.addWidget(self.sidebar)

        # ===== RIGHT MAIN STACK =====
        self.stack = QStackedWidget()
        root_layout.addWidget(self.stack, stretch=1)

        # --- Page 0: Run Workspace ---
        run_page = QWidget()
        layout = QVBoxLayout(run_page)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        top_bar = QFrame()
        top_bar.setObjectName("TopBar")
        tb_layout = QHBoxLayout(top_bar)
        tb_layout.setContentsMargins(12, 10, 12, 10)
        tb_layout.setSpacing(10)

        self.toggle_sb_btn = QPushButton("◧")
        self.toggle_sb_btn.setObjectName("IconBtn")
        self.toggle_sb_btn.setToolTip("Ẩn / hiện thanh bên")
        self.toggle_sb_btn.clicked.connect(self.toggle_sidebar)
        tb_layout.addWidget(self.toggle_sb_btn)

        header_left = QVBoxLayout()
        header_left.setSpacing(2)
        self.breadcrumb = QLabel("Jaika  /  Chạy tác vụ")
        self.breadcrumb.setObjectName("Breadcrumb")
        self.page_title = QLabel("Kiểm tra và sửa lỗi dự án")
        self.page_title.setObjectName("PageTitle")
        self.location = QLabel("Chưa chọn thư mục dự án")
        self.location.setObjectName("ProjectPill")
        header_left.addWidget(self.breadcrumb)
        header_left.addWidget(self.page_title)
        header_left.addWidget(self.location, alignment=Qt.AlignmentFlag.AlignLeft)
        tb_layout.addLayout(header_left)
        tb_layout.addStretch()

        self.engines = QButtonGroup(self)
        self.engine_row = QWidget()
        buttons = QHBoxLayout(self.engine_row)
        buttons.setContentsMargins(0, 0, 0, 0)
        for title, key in [("Haness · Codex", "haness"), ("Rattel · Cục bộ", "rattel"),
                           ("Haness + Rattel", "combined")]:
            button = QPushButton(title)
            button.setCheckable(True)
            button.setProperty("engine", key)
            button.setStyleSheet("QPushButton:checked {background: #145445; border: 2px solid #34D399; color: white;}")
            self.engines.addButton(button)
            buttons.addWidget(button)
            button.setChecked(key == "rattel")
        buttons.addStretch()
        self.provider_btn = QPushButton("Provider: Gemini" if self.provider == "gemini" else "Provider: Codex")
        self.provider_btn.clicked.connect(self.toggle_provider)
        buttons.addWidget(self.provider_btn)
        self.key_btn = QPushButton("Đổi API key" if (self.gemini_api_key if self.provider == "gemini" else self.api_key) else "Nhập API key")
        self.key_btn.clicked.connect(self.edit_key)
        buttons.addWidget(self.key_btn)
        self.model_btn = QPushButton("Đổi model")
        self.model_btn.clicked.connect(self.edit_model)
        buttons.addWidget(self.model_btn)

        self.mode = QComboBox()
        self.mode.addItem("Demo · bản sửa mẫu", "demo")
        self.mode.addItem("Codex thật · CLI", "codex")
        tb_layout.addWidget(self.mode)

        self.start = QPushButton("Chạy Rattel")
        self.start.setObjectName("PrimaryBtn")
        self.start.clicked.connect(self.launch)
        tb_layout.addWidget(self.start)
        self.cancel_run = QPushButton("Hủy lượt chạy")
        self.cancel_run.hide()
        self.cancel_run.clicked.connect(self.cancel_current)
        tb_layout.addWidget(self.cancel_run)

        self.ai_rattel_btn = QPushButton("Rattel + AI")
        self.ai_rattel_btn.setToolTip("Chạy Rattel + AI phân tích nguyên nhân lỗi + AI viết thêm test biên (trên bản sao riêng)")
        self.ai_rattel_btn.clicked.connect(lambda: self.launch(use_rattel_ai=True))
        tb_layout.addWidget(self.ai_rattel_btn)
        layout.addWidget(top_bar)
        layout.addWidget(self.engine_row)

        # Negative-Space Boundary Strip (explicitly states what IS & is NOT allowed)
        boundary_card = QFrame()
        boundary_card.setObjectName("BoundaryCard")
        bc_layout = QHBoxLayout(boundary_card)
        bc_layout.setContentsMargins(12, 8, 12, 8)
        bc_layout.setSpacing(12)
        bc_text = QVBoxLayout()
        bc_text.setSpacing(1)
        self.boundary_do = QLabel()
        self.boundary_do.setObjectName("BoundaryDo")
        self.boundary_not = QLabel()
        self.boundary_not.setObjectName("BoundaryNot")
        bc_text.addWidget(self.boundary_do)
        bc_text.addWidget(self.boundary_not)
        bc_layout.addLayout(bc_text)
        bc_layout.addStretch()
        self.status_pill = QLabel("Sẵn sàng")
        self.status_pill.setObjectName("StatusPill")
        bc_layout.addWidget(self.status_pill)
        layout.addWidget(boundary_card)

        self.workflow = WorkflowPicker(self)
        layout.addWidget(self.workflow)
        self.workflow.load()
        self.workflow.combo.currentIndexChanged.connect(self.workflow_changed)
        self.request = QLineEdit()
        self.request.setPlaceholderText("Nhập yêu cầu sửa mã cho Haness (ví dụ: sửa lỗi giảm giá vượt 100%)…")
        layout.addWidget(self.request)
        self.rattel_profile = QComboBox()
        self.rattel_profile.addItems(["STANDARD","QUICK","DEEP"])
        self.rattel_profile.setAccessibleName("Profile Rattel")
        layout.addWidget(self.rattel_profile)
        self.proof_target = QLineEdit()
        self.proof_target.setPlaceholderText("Target build Rattle (ví dụ //lib:sift). Để trống để tự nhận dự án AnTT.")
        layout.addWidget(self.proof_target)

        self.bar = QProgressBar()
        self.bar.setRange(0, 3)
        self.bar.setFormat("%v / 3")
        self.bar.setValue(0)
        layout.addWidget(self.bar)

        self.work_split = QSplitter(Qt.Orientation.Horizontal)

        # Left side: Empty State OR Timeline
        self.run_content_stack = QStackedWidget()
        empty_card = QFrame()
        empty_card.setObjectName("EmptyStateCard")
        ec_layout = QVBoxLayout(empty_card)
        ec_layout.addStretch()
        e_title = QLabel("Sẵn sàng chạy kiểm chứng")
        e_title.setObjectName("EmptyTitle")
        e_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        e_sub = QLabel("Chọn thư mục dự án ở thanh bên trái, rồi nhấn nút chạy ở góc phải.\nBấm vào bất kỳ tệp mã nguồn nào để xem trước ở chế độ chỉ đọc.")
        e_sub.setObjectName("EmptySub")
        e_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ec_layout.addWidget(e_title)
        ec_layout.addWidget(e_sub)
        ec_layout.addStretch()
        self.run_content_stack.addWidget(empty_card)

        self.timeline = QListWidget()
        self.run_content_stack.addWidget(self.timeline)
        self.work_split.addWidget(self.run_content_stack)

        # Right side: Read-only file preview drawer
        self.preview_wrap = QFrame()
        self.preview_wrap.setObjectName("PreviewFrame")
        pw_layout = QVBoxLayout(self.preview_wrap)
        pw_layout.setContentsMargins(10, 8, 10, 10)
        pw_layout.setSpacing(6)
        pw_head = QHBoxLayout()
        self.preview_title = QLabel("Xem trước tệp (chỉ đọc)")
        self.preview_title.setStyleSheet("font-family: Consolas, monospace; font-size: 12px; color: #93A0B4;")
        close_prev = QPushButton("×")
        close_prev.setObjectName("IconBtn")
        close_prev.setFixedWidth(28)
        close_prev.clicked.connect(lambda: self.preview_wrap.setVisible(False))
        pw_head.addWidget(self.preview_title)
        pw_head.addStretch()
        pw_head.addWidget(close_prev)
        pw_layout.addLayout(pw_head)
        self.file_preview = viewer()
        pw_layout.addWidget(self.file_preview)
        self.preview_wrap.setVisible(False)
        self.work_split.addWidget(self.preview_wrap)
        self.work_split.setSizes([560, 380])
        layout.addWidget(self.work_split, stretch=1)

        bottom = QHBoxLayout()
        self.guide = QPushButton("Quy trình 12 bước · Rattle / AnTT")
        self.guide.clicked.connect(self.open_guide)
        bottom.addWidget(self.guide)
        bottom.addStretch()
        self.compare = QPushButton("Xem log Rattel")
        self.compare.setEnabled(False)
        self.compare.clicked.connect(self.show_result)
        bottom.addWidget(self.compare)
        layout.addLayout(bottom)

        self.stack.addWidget(run_page)

        # --- Page 1: History ---
        history = QWidget()
        h_layout = QVBoxLayout(history)
        h_layout.setContentsMargins(18, 16, 18, 16)
        h_layout.setSpacing(12)

        h_bar = QFrame()
        h_bar.setObjectName("TopBar")
        hb_layout = QHBoxLayout(h_bar)
        hb_layout.setContentsMargins(12, 10, 12, 10)
        h_toggle = QPushButton("◧")
        h_toggle.setObjectName("IconBtn")
        h_toggle.setToolTip("Ẩn / hiện thanh bên")
        h_toggle.clicked.connect(self.toggle_sidebar)
        hb_layout.addWidget(h_toggle)
        h_head_text = QVBoxLayout()
        h_head_text.setSpacing(1)
        h_bc = QLabel("Jaika  /  Lịch sử Rattel")
        h_bc.setObjectName("Breadcrumb")
        h_title = QLabel("Lịch sử kiểm chứng & so sánh mã")
        h_title.setObjectName("PageTitle")
        h_head_text.addWidget(h_bc)
        h_head_text.addWidget(h_title)
        hb_layout.addLayout(h_head_text)
        hb_layout.addStretch()
        refresh = QPushButton("Tải lại lịch sử")
        refresh.clicked.connect(lambda: self.refresh())
        hb_layout.addWidget(refresh)
        h_layout.addWidget(h_bar)

        split = QSplitter(Qt.Orientation.Vertical)
        self.rows = QListWidget()
        self.rows.currentItemChanged.connect(self.display)
        split.addWidget(self.rows)
        self.details = QTabWidget()
        self.diff, self.before, self.after = viewer(), viewer(), viewer()
        for label, box in [("So sánh mã", self.diff), ("Log trước", self.before), ("Log đã chọn", self.after)]:
            self.details.addTab(box, label)
        self.proofs = viewer()
        self.details.addTab(self.proofs, "Chứng minh Z3")
        split.addWidget(self.details)
        split.setSizes([230, 420])
        h_layout.addWidget(split, stretch=1)
        self.stack.addWidget(history)
        self.haness_history = HanessHistory(RECENT_FILE.parent / "runs")
        self.haness_history.replay.connect(self.replay_haness)
        self.stack.addWidget(self.haness_history)
        self.haness_id = None

        self.engines.buttonClicked.connect(self.configure)
        self.mode.currentIndexChanged.connect(self.mode_hint)
        self._populate_recent()
        self._populate_tree(self._effective_root())
        self.refresh()
        self.configure()

    def _set_status(self, text: str, tone: str = "idle"):
        palettes = {
            "idle": ("#1B2330", "#9CA6B6", "#283346"),
            "running": ("#132C25", "#34D399", "#1E5242"),
            "pass": ("#112D23", "#10B981", "#1B5E46"),
            "fail": ("#30181B", "#F87171", "#5E2429"),
            "warn": ("#2E2414", "#FBBF24", "#5C441D"),
        }
        bg, fg, bd = palettes.get(tone, palettes["idle"])
        self.status_pill.setText(text)
        self.status_pill.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border: 1px solid {bd}; "
            "border-radius: 10px; padding: 3px 10px; font-size: 11.5px; font-weight: 600;"
        )
        self.sidebar_status.setText(f"●  {text}")
        self.sidebar_status.setStyleSheet(f"color: {fg}; padding-top: 4px; border-top: 1px solid #18202D;")

    def toggle_sidebar(self):
        # Interruptible: starts from the current on-screen width (apple-design §3).
        self._sidebar_open = not self._sidebar_open
        end_w = self._sidebar_target_w if self._sidebar_open else 0
        start_w = self.sidebar.width()
        if self._sidebar_anim and self._sidebar_anim.state() == QPropertyAnimation.State.Running:
            self._sidebar_anim.stop()
        anim = QPropertyAnimation(self.sidebar, b"maximumWidth", self)
        anim.setDuration(200)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.setStartValue(start_w)
        anim.setEndValue(end_w)

        def _sync_min(val):
            self.sidebar.setFixedWidth(int(val))

        anim.valueChanged.connect(_sync_min)
        self._sidebar_anim = anim
        anim.start()

    def _effective_root(self) -> Path | None:
        return self.project

    def switch_page(self, index: int):
        self.stack.setCurrentIndex(index)
        self.nav_run.setChecked(index == 0)
        self.nav_history.setChecked(index == 1)
        self.nav_haness.setChecked(index == 2)
        if index == 2:
            self.haness_history.refresh(self.haness_id, busy=self.worker is not None)

    def replay_haness(self, record):
        if self.worker is not None:
            return
        source = Path(record["project"])
        if not source.is_dir():
            QMessageBox.warning(self, "Haness", "Thư mục dự án của lượt này không còn tồn tại.")
            return
        self.switch_page(0)
        self.set_project(source)
        self.engines.buttons()[0].click()
        recipe = record.get("recipe")
        if recipe:
            self.workflow.combo.addItem("Từ lịch sử · " + recipe["name"], recipe)
            self.workflow.combo.setCurrentIndex(self.workflow.combo.count()-1)
        self.request.setText(record["request"])
        self.request.setFocus()

    def _populate_recent(self):
        self.recent_list.clear()
        for p_str in self.recent_projects:
            norm = p_str.replace("\\", "/").lower()
            if "/examples/" in norm or "z3-counterexample" in norm or "demo_pricing" in norm:
                continue
            p = Path(p_str)
            item = QListWidgetItem(f"{p.name}  ·  {p.parent.name}")
            item.setToolTip(p_str)
            item.setData(Qt.ItemDataRole.UserRole, p_str)
            self.recent_list.addItem(item)

    def _on_recent_click(self, item: QListWidgetItem):
        path = Path(item.data(Qt.ItemDataRole.UserRole))
        if not path.is_dir():
            self._set_status("Thư mục không còn tồn tại", "warn")
            return
        self.set_project(path)
        self.switch_page(0)

    def _populate_tree(self, folder: Path | None):
        self.file_tree.clear()
        if folder is None or not folder.is_dir():
            return
        self._add_tree_children(self.file_tree.invisibleRootItem(), folder, depth=0)

    def _add_tree_children(self, parent_item, folder: Path, depth: int):
        try:
            entries = sorted(folder.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        except OSError:
            return
        for entry in entries[:150]:
            if entry.name in IGNORED_TREE_DIRS or entry.is_symlink():
                continue
            label = entry.name
            node = QTreeWidgetItem(parent_item, [label])
            node.setData(0, Qt.ItemDataRole.UserRole, str(entry))
            if entry.is_dir():
                node.setData(0, Qt.ItemDataRole.UserRole + 1, False)
                if depth == 0:
                    node.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)

    def _on_tree_expand(self, item: QTreeWidgetItem):
        if item.data(0, Qt.ItemDataRole.UserRole + 1) is not False:
            return
        folder = Path(item.data(0, Qt.ItemDataRole.UserRole))
        item.setData(0, Qt.ItemDataRole.UserRole + 1, True)
        if folder.is_dir():
            self._add_tree_children(item, folder, depth=1)

    def _on_tree_click(self, item: QTreeWidgetItem):
        target = Path(item.data(0, Qt.ItemDataRole.UserRole))
        if not target.is_file():
            return
        # Negative-Space gate: fail closed on symlinks and sensitive files.
        eff_root = self._effective_root()
        if eff_root is None:
            return
        root = eff_root.resolve()
        try:
            rel = target.resolve().relative_to(root).as_posix()
        except ValueError:
            self.preview_title.setText(f"BỊ CHẶN · {target.name}")
            self.file_preview.setPlainText("Từ chối xem trước: đường dẫn nằm ngoài phạm vi dự án.")
            self.preview_wrap.setVisible(True)
            self.switch_page(0)
            return
        if target.is_symlink() or is_sensitive_path(rel) or target.suffix.lower() in {".pem", ".key", ".pfx", ".p12"}:
            self.preview_title.setText(f"BỊ CHẶN · {target.name}")
            self.file_preview.setPlainText(
                f"Negative Space Guard: từ chối mở tệp nhạy cảm ({rel}) để tránh lộ secret / credentials."
            )
            self.preview_wrap.setVisible(True)
            self.switch_page(0)
            return
        try:
            raw = target.read_bytes()[:MAX_PREVIEW_BYTES]
            text = raw.decode("utf-8", errors="replace")
            if target.stat().st_size > MAX_PREVIEW_BYTES:
                text += "\n\n... (đã cắt bớt sau 64 KB để giữ ứng dụng mượt)"
        except OSError as exc:
            text = f"Không đọc được tệp: {exc}"
        self.preview_title.setText(f"{rel}  ·  chỉ đọc")
        self.file_preview.setPlainText(text)
        self.preview_wrap.setVisible(True)
        self.switch_page(0)

    def show_result(self):
        if self.engines.checkedButton().property("engine") == "haness":
            self.switch_page(2)
        else:
            self.switch_page(1)

    def workflow_changed(self):
        recipe = self.workflow.combo.currentData() or {}
        if recipe.get("kind") == "codex":
            self.request.setText(recipe["request"])
        self.configure()

    def configure(self):
        engine = self.engines.checkedButton().property("engine")
        self.mode.setVisible(engine == "combined")
        self.workflow.setVisible(engine == "haness")
        pipeline = engine == "haness" and (self.workflow.combo.currentData() or {}).get("kind") == "pipeline"
        self.request.setVisible(engine == "haness" and not pipeline)
        self.start.setText({"rattel": "Chạy Rattel", "haness": "Chạy Haness", "combined": "Chạy 8 bước"}[engine])
        self.compare.setText({"rattel": "Xem log Rattel", "haness": "Xem diff Haness", "combined": "Xem log và diff"}[engine])
        self.rattel_profile.setVisible(engine == "rattel")
        self.proof_target.setVisible(engine == "rattel")
        self.guide.setVisible(engine == "rattel")
        self.ai_rattel_btn.setVisible(engine == "rattel")
        count = {"combined": 8, "rattel": 4, "haness": 3}[engine]
        if pipeline:
            self.start.setText("Chạy pipeline")
            self.compare.setText("Xem log pipeline")
            count = 4 if self.workflow.combo.currentData().get("artifact") else 3
        self.bar.setMaximum(count)
        self.bar.setFormat(f"%v / {count}")
        self.bar.setValue(0)
        self.timeline.clear()
        self.run_content_stack.setCurrentIndex(0)
        self._set_status("Sẵn sàng", "idle")
        self.compare.setEnabled(False)
        self.patch = None
        self.mode_hint()

    def toggle_provider(self):
        self.provider = "codex" if self.provider == "gemini" else "gemini"
        self.settings.setValue("ai/provider", self.provider)
        self.provider_btn.setText("Provider: Gemini" if self.provider == "gemini" else "Provider: Codex")
        has_key = bool(self.gemini_api_key if self.provider == "gemini" else self.api_key)
        self.key_btn.setText("Đổi API key" if has_key else "Nhập API key")
        self.mode_hint()

    def edit_key(self):
        if self.provider == "gemini":
            value, ok = QInputDialog.getText(
                self, "API key Gemini", "Khóa chỉ dùng trong phiên Jaika này (hoặc đặt biến môi trường GEMINI_API_KEY).",
                QLineEdit.EchoMode.Password, self.gemini_api_key)
            if ok:
                self.gemini_api_key = value.strip()
                self.key_btn.setText("Đổi API key" if self.gemini_api_key else "Nhập API key")
                self.mode_hint()
            return
        value, ok = QInputDialog.getText(
            self, "API key OpenAI", "Khóa chỉ dùng trong phiên Jaika này. Để trống để dùng xác thực CLI.",
            QLineEdit.EchoMode.Password, self.api_key)
        if ok:
            self.api_key = value.strip()
            self.key_btn.setText("Đổi API key" if self.api_key else "Nhập API key")
            self.mode_hint()

    def edit_model(self):
        is_gemini = self.provider == "gemini"
        current = self.gemini_model if is_gemini else self.model
        title = "Model Gemini" if is_gemini else "Model Codex"
        hint = "Nhập ID model Gemini (mặc định: gemini-2.5-flash)." if is_gemini else "Nhập ID model Codex của bạn. Để trống để dùng mặc định CLI."
        value, ok = QInputDialog.getText(self, title, hint, QLineEdit.EchoMode.Normal, current)
        if ok:
            value = value.strip()
            if value and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]*", value):
                QMessageBox.warning(self, title, "ID model không hợp lệ.")
                return
            if is_gemini:
                self.gemini_model = value or "gemini-2.5-flash"
                self.settings.setValue("gemini/model", self.gemini_model)
            else:
                self.model = value
                self.settings.setValue("codex/model", value)
            self.mode_hint()

    def mode_hint(self):
        engine = self.engines.checkedButton().property("engine")
        do_text, not_text = ENGINE_BOUNDARIES[engine]
        uses_ai = engine == "haness" or (engine == "combined" and self.mode.currentData() == "codex")
        recipe = (self.workflow.combo.currentData() or {}) if engine == "haness" else {}
        if recipe.get("kind") == "pipeline":
            provider = "Pipeline cục bộ"
            do_text = "Lấy mã nguồn → Build → Test" + (" → Đóng gói ZIP" if recipe.get("artifact") else "")
            not_text = "Dừng ở bước đầu tiên bị lỗi"
        elif uses_ai and self.provider == "gemini":
            key_state = "API key" if self.gemini_api_key else "chưa có GEMINI_API_KEY"
            provider = f"Google Gemini · {recipe.get('model') or self.gemini_model} · {key_state}"
        elif uses_ai:
            provider = f"OpenAI Codex · {recipe.get('model', self.model) or 'model mặc định CLI'} · " + ("API key" if self.api_key else "xác thực CLI")
        elif engine == "combined":
            provider = "Demo cục bộ · bản sửa mẫu"
            do_text = "Rattel test trước và sau khi áp dụng bản sửa mẫu"
        else:
            provider = "Cục bộ · 0 token"
        self.boundary_do.setWordWrap(True)
        self.boundary_do.setText(f"{provider}  |  {do_text}")
        self.boundary_not.setText(not_text if recipe.get("kind") == "pipeline" else f"Không làm: {not_text}")

    def open_guide(self):
        root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
        docs = root / "skills" / "jaika-rattel" / "references"
        dialog = QDialog(self)
        dialog.setWindowTitle("Quy trình và tài liệu Rattle / AnTT")
        dialog.resize(850, 580)
        tabs = QTabWidget()
        for name, title in [("workflow", "12 bước"), ("rattle", "Rattle"), ("antt", "AnTT"),
                            ("goals", "Mục tiêu còn mở"), ("lemmas", "Bổ đề")]:
            box = viewer()
            box.setPlainText((docs / (name + ".txt")).read_text(encoding="utf-8-sig"))
            tabs.addTab(box, title)
        eff_root = self._effective_root()
        project = str(eff_root.resolve()).casefold() if eff_root is not None else "global"
        key = hashlib.sha256(project.encode("utf-8")).hexdigest()
        note_path = RECENT_FILE.parent / "notes" / (key + ".txt")
        notes = QPlainTextEdit()
        template = "Hợp đồng đã chốt\n\nMục tiêu còn mở\n\nBổ đề đã có\n"
        notes.setPlainText(note_path.read_text(encoding="utf-8") if note_path.is_file() else template)
        tabs.addTab(notes, "Ghi chú dự án")
        layout = QVBoxLayout(dialog)
        layout.addWidget(tabs)
        save = QPushButton("Lưu ghi chú")
        save.setVisible(False)
        tabs.currentChanged.connect(lambda _: save.setVisible(tabs.currentWidget() is notes))
        def save_notes():
            try:
                note_path.parent.mkdir(parents=True, exist_ok=True)
                note_path.write_text(mask_secrets(notes.toPlainText()), encoding="utf-8")
                save.setText("Đã lưu ghi chú")
            except OSError as exc:
                QMessageBox.warning(dialog, "Lưu ghi chú", str(exc))
        notes.textChanged.connect(lambda: save.setText("Lưu ghi chú"))
        save.clicked.connect(save_notes)
        layout.addWidget(save)
        dialog.exec()

    def choose_project(self):
        folder = QFileDialog.getExistingDirectory(self, "Chọn thư mục gốc của dự án", str(self.project or Path.home()))
        if folder:
            self.set_project(Path(folder))

    def set_project(self, project: Path | None):
        self.project = project
        self.workflow.load()
        self.configure()
        self.proof_target.clear()
        name = project.name if project else "Chưa chọn dự án"
        self.breadcrumb.setText(f"Jaika  /  {name}")
        self.location.setText(str(project) if project else "Chưa chọn thư mục dự án")
        self.mode.setCurrentIndex(1)
        self.mode.setEnabled(False)
        if project:
            p_str = str(project)
            self.recent_projects = [p_str] + [x for x in self.recent_projects if x != p_str]
            self.recent_projects = self.recent_projects[:6]
            _save_recent(self.recent_projects)
            self._populate_recent()
        self._populate_tree(self._effective_root())
        self.preview_wrap.setVisible(False)
        self.mode_hint()
        self.timeline.clear()
        self.run_content_stack.setCurrentIndex(0)
        self.bar.setValue(0)
        self._set_status("Sẵn sàng", "idle")
        self.compare.setEnabled(False)

    def cancel_current(self):
        if self.worker and self.worker.isRunning():
            self.worker.requestInterruption()
            self.cancel_run.setEnabled(False)
            self._set_status("Đang hủy…", "warn")

    def launch(self, use_rattel_ai: bool = False):
        if self.project is None:
            self._set_status("Chưa chọn dự án", "warn")
            QMessageBox.information(self, "Jaika", "Hãy bấm 'Mở thư mục…' để chọn dự án cần kiểm tra.")
            return
        if use_rattel_ai:
            from rattel_verify.trust import trusted_project
            if not trusted_project(self.project):
                self._set_status("AI SKIPPED · Chưa cấp quyền chạy dự án", "warn")
                return
        engine = "rattel_ai" if use_rattel_ai else self.engines.checkedButton().property("engine")
        request = self.request.text().strip()
        if engine in ("rattel", "rattel_ai"):
            request = self.proof_target.text().strip()
        recipe = (self.workflow.combo.currentData() or {}) if engine == "haness" else {}
        pipeline = recipe.get("kind") == "pipeline"
        if pipeline and not (recipe["build"].strip() and recipe["test"].strip()):
            QMessageBox.information(self, "Pipeline", "Dùng Thiết lập / lưu mẫu để nhập lệnh build và test của dự án.")
            return
        if engine == "haness" and not pipeline and not request:
            self._set_status("Thiếu yêu cầu sửa mã", "warn")
            self.request.setFocus()
            return
        self.timeline.clear()
        self.run_content_stack.setCurrentIndex(1)
        self.bar.setValue(0)
        for w in (self.start, self.ai_rattel_btn, self.mode, self.compare, self.engine_row, self.request, self.select_folder):
            w.setEnabled(False)
        self.patch = None
        self.workflow.setEnabled(False)
        self.proof_target.setEnabled(False)
        label_run = "Rattel + AI" if engine == "rattel_ai" else self.engines.checkedButton().text()
        self._set_status(f"Đang chạy {label_run}…", "running")
        if engine == "rattel_ai":
            self.bar.setRange(0, 5)
        ai_opts = None
        if engine != "rattel" and not pipeline:
            if self.provider == "gemini":
                ai_opts = dict(provider="gemini", model=recipe.get("model") or self.gemini_model, api_key=self.gemini_api_key)
            else:
                ai_opts = dict(provider="codex", model=recipe.get("model", self.model), api_key=self.api_key)
        if engine == "rattel":
            recipe = {"profile":self.rattel_profile.currentText()}
        self.worker = Runner(engine, self.mode.currentData(), self.project, request, self, ai_opts, recipe=recipe)
        self.cancel_run.setEnabled(True)
        self.cancel_run.setVisible(engine in ("rattel","rattel_ai"))
        self.worker.progress.connect(self.update_step)
        self.worker.completed.connect(self.success)
        self.worker.failed.connect(self.failure)
        self.worker.finished.connect(self.finished)
        self.worker.start()

    def update_step(self, number, title, detail):
        self.bar.setValue(number)
        self.timeline.addItem(f"{number}.  {title}\n     {detail}")
        self.timeline.scrollToBottom()

    def success(self, report_id, message):
        is_fail = ("Gate: FAIL" in message if "Gate:" in message else ("FAIL" in message or "COUNTEREXAMPLE" in message) and "→ PASS" not in message)
        warn = any(t in message for t in ("Chưa", "INCOMPLETE", "UNAVAILABLE", "CANCELLED", "SKIPPED", "REJECTED"))
        self._set_status(message, "fail" if is_fail else ("warn" if warn else "pass"))
        if self.engines.checkedButton().property("engine") == "haness":
            self.haness_id = self.worker.haness_id
            self.patch = Path(report_id)
        else:
            self.refresh(report_id)
        self.compare.setEnabled(True)

    def failure(self, message):
        self._set_status(f"Dừng tại bước {self.bar.value()}", "fail")
        self.timeline.addItem(f"✗  {message}")
        self.timeline.scrollToBottom()
        if self.worker and self.worker.engine == "haness":
            self.haness_id = getattr(self.worker, "haness_id", None)
            self.compare.setEnabled(bool(self.haness_id))
        else:
            self.refresh()

    def finished(self):
        self.workflow.setEnabled(True)
        self.proof_target.setEnabled(True)
        for w in (self.engine_row, self.request, self.start, self.ai_rattel_btn, self.select_folder):
            w.setEnabled(True)
        self.mode.setEnabled(False)
        self.cancel_run.hide()
        self.worker.deleteLater()
        self.worker = None
        if self.stack.currentIndex() == 2:
            self.haness_history.refresh(self.haness_id)

    def refresh(self, selected=None):
        self.rows.clear()
        self.pairs = {}
        for path in DEFAULT_HISTORY_DIR.glob("*.diff.json"):
            match = re.fullmatch(r"(\d+)-(\d+)\.diff\.json", path.name)
            if match:
                self.pairs[match[2]] = match[1]
        try:
            reports = list_reports(limit=sys.maxsize)
        except (ValueError, OSError, TypeError) as exc:
            self.diff.setPlainText(str(exc))
            return
        for report in reports:
            key = report["id"]
            state = report.get("quality_gate") or "LEGACY_UNVERIFIED"
            state += " · " + str(report.get("evidence_state", "UNVERIFIED"))
            if key in self.pairs:
                state = "FAIL → " + state
            if report.get("proof_status"):
                state += f" · Test {report['test_status']} · Z3 {report['proof_status']} · Contract {report.get('contract_status') or '—'} · Fuzz {report.get('fuzz_status') or '—'} · PBT {report.get('pbt_status') or '—'}"
            item = QListWidgetItem(f"{state}   ·   {report['project']}   ·   #{key}")
            item.setData(Qt.ItemDataRole.UserRole, key)
            self.rows.addItem(item)
            if key == selected:
                self.rows.setCurrentItem(item)
        if self.rows.currentRow() < 0:
            self.rows.setCurrentRow(0)

    def display(self, item):
        for box in (self.diff, self.before, self.after, self.proofs):
            box.clear()
        if not item:
            return
        key = item.data(Qt.ItemDataRole.UserRole)

        def log(k):
            return "\n\n".join(f"{i['kind'].upper()} · {i['title']}\n{i['detail']}" for i in report_items(k)) or "Chưa có log."

        try:
            self.after.setPlainText(log(key))
            findings = [i for i in report_items(key) if i["scope"] == "z3"]
            self.proofs.setPlainText("\n\n".join(i["title"] + "\n" + i["detail"] for i in findings)
                                     or "Lượt này chưa lưu kết quả Z3.")
            previous = self.pairs.get(key)
            if not previous:
                self.diff.setPlainText("Lượt này chưa lưu diff.")
                self.details.setCurrentIndex(3 if any(i["kind"] == "fail" for i in findings) else 2)
                return
            self.before.setPlainText(log(previous))
            data = json.loads(diff_path(previous, key).read_text(encoding="utf-8"))
            self.diff.setPlainText(f"#{previous} → #{key}\n{data['file']}\n{data['source']}\n\n" + "\n".join(data["lines"]))
            self.details.setCurrentIndex(0)
        except (OSError, ValueError, KeyError) as exc:
            self.diff.setPlainText(str(exc))

    def closeEvent(self, event):
        if self.worker and self.worker.isRunning():
            QMessageBox.information(self, "Jaika", "Lượt chạy đang thực hiện. Bạn có thể đóng cửa sổ khi lượt này kết thúc.")
            event.ignore()
        else:
            event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyleSheet(APP_QSS)
    icon_file = _asset_path("jaika.ico")
    if icon_file:
        app.setWindowIcon(QIcon(str(icon_file)))
    window = Jaika()
    if icon_file:
        window.setWindowIcon(QIcon(str(icon_file)))
    window.show()
    sys.exit(app.exec())
