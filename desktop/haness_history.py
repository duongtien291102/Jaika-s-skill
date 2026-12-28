"""Persistent history for standalone Haness runs."""
import json
import os
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QPlainTextEdit, QPushButton, QSplitter, QVBoxLayout, QWidget)


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def save_run(runs, record):
    folder = runs.parent / "haness-history"
    folder.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", encoding="utf-8", dir=folder, delete=False) as temp:
        json.dump(record, temp, ensure_ascii=False)
    os.replace(temp.name, folder / (record["id"] + ".json"))


def load_runs(runs):
    records = {}
    for path in (runs.parent / "haness-history").glob("haness-*.json"):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(record, dict) and record.get("id") == path.stem:
                records[path.stem] = record
        except (OSError, ValueError):
            continue
    for path in runs.glob("haness-*/changes.diff"):
        key = path.parent.name
        if key in records:
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
            stamp = datetime.fromtimestamp(path.stat().st_mtime).astimezone().isoformat(timespec="seconds")
        except (OSError, ValueError):
            continue
        diffs = {}
        current = "changes.diff"
        for i, line in enumerate(lines):
            if line.startswith("--- ") and i + 1 < len(lines) and lines[i+1] == "+++ " + line[4:]:
                current = line[4:]
            diffs.setdefault(current, []).append(line)
        records[key] = dict(id=key, started=stamp, status="Lượt cũ", diffs=diffs)
    return sorted(records.values(), key=lambda r: (r["started"], r["id"]), reverse=True)


class HanessHistory(QWidget):
    replay = Signal(dict)

    def __init__(self, runs):
        super().__init__()
        self.runs = runs
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Lịch sử Haness"))
        self.rows = QListWidget()
        layout.addWidget(self.rows, 2)
        self.summary = QPlainTextEdit(readOnly=True)
        layout.addWidget(self.summary, 2)
        controls = QHBoxLayout()
        controls.addWidget(QLabel("So với"))
        self.baseline = QComboBox()
        controls.addWidget(self.baseline, 1)
        self.open_output = QPushButton("Mở thư mục ZIP")
        self.open_output.clicked.connect(lambda: os.startfile(str(Path(self.record["artifact"]).parent)))
        controls.addWidget(self.open_output)
        self.again = QPushButton("Dùng lại yêu cầu")
        controls.addWidget(self.again)
        layout.addLayout(controls)
        split = QSplitter(Qt.Orientation.Horizontal)
        self.files = QListWidget()
        self.patch = QPlainTextEdit(readOnly=True)
        split.addWidget(self.files)
        split.addWidget(self.patch)
        split.setSizes([220, 650])
        layout.addWidget(split, 3)
        self.record = {}
        self.rows.currentItemChanged.connect(self.select_run)
        self.baseline.currentIndexChanged.connect(self.list_files)
        self.files.currentItemChanged.connect(self.show_file)
        self.again.clicked.connect(lambda: self.replay.emit(self.record))

    def refresh(self, selected=None, busy=False):
        self.busy = busy
        selected = selected or self.record.get("id")
        records = load_runs(self.runs)
        self.rows.clear()
        self.records = records
        for record in records:
            label = (record.get("recipe") or {}).get("name") or record.get("model") or "Mặc định CLI"
            item = QListWidgetItem(f"{record['started']}  ·  {record['status']}  ·  {Path(record.get('project', '')).name}  ·  {label}")
            item.setData(Qt.ItemDataRole.UserRole, record)
            self.rows.addItem(item)
            if record["id"] == selected:
                self.rows.setCurrentItem(item)
        if self.rows.currentRow() < 0:
            self.rows.setCurrentRow(0)
        if not records:
            self.select_run(None)

    def select_run(self, item):
        self.record = item.data(Qt.ItemDataRole.UserRole) if item else {}
        r = self.record
        self.baseline.blockSignals(True)
        self.baseline.clear()
        self.baseline.addItem("Chỉ xem lượt đã chọn", {})
        for other in getattr(self, "records", []):
            if other["id"] != r.get("id") and other.get("project") and other.get("project") == r.get("project"):
                self.baseline.addItem(f"{other['started']} · {other.get('model') or 'Mặc định CLI'} · {other['id']}", other)
        self.baseline.blockSignals(False)
        pipeline = (r.get("recipe") or {}).get("kind") == "pipeline"
        self.again.setEnabled((pipeline or bool(r.get("request"))) and not self.busy)
        self.again.setText("Dùng lại pipeline" if pipeline else "Dùng lại yêu cầu")
        self.open_output.setVisible(bool(r.get("artifact")) and Path(r.get("artifact","")).is_file())
        self.baseline.setEnabled(not pipeline)
        if pipeline:
            self.summary.setPlainText("\n".join([r["recipe"]["name"], r["project"], r["started"] + " · " + r["status"],
                                                  r.get("artifact") or r.get("error","")]))
            self.files.clear()
            self.files.addItems([s["name"] + " · " + s["status"] for s in r.get("stages",[])])
            self.patch.clear()
            self.files.setCurrentRow(0)
            return
        fields = [f"Lượt: {r.get('id')}", f"Dự án: {r.get('project', 'Chưa lưu')}",
                  f"Yêu cầu: {r.get('request', 'Chưa lưu')}", f"Model đã chọn: {r.get('model', 'Chưa lưu') or 'Mặc định CLI'}",
                  f"Bắt đầu: {r.get('started')} · Kết thúc: {r.get('ended') or 'Chưa ghi nhận'}"]
        if r.get("resolved_model"):
            fields.append("Model do Codex CLI báo: " + r["resolved_model"])
        if r.get("error"):
            fields.append("Lỗi: " + r["error"])
        fields.append("\nFile trong prompt ban đầu và file bỏ qua")
        fields.extend(f"{state} · {name}" for name, state in r.get("context", {}).items())
        if not r.get("context"):
            fields.append("Chưa ghi nhận file.")
        self.summary.setPlainText("\n".join(fields) if r else "Chưa có lượt chạy Haness.")
        self.list_files()

    def list_files(self):
        self.files.clear()
        old = self.baseline.currentData() or {}
        names = sorted(set(self.record.get("diffs", {})) | set(old.get("diffs", {})))
        self.files.addItems(names)
        self.files.setCurrentRow(0)
        if not names:
            self.patch.setPlainText("Chưa có diff.")

    def show_file(self, item):
        if not item:
            return
        if self.record.get("stages"):
            stage = self.record["stages"][self.files.row(item)]
            self.patch.setPlainText("\n".join(str(stage.get(k,"")) for k in ("input","started","ended","log","error")))
            return
        name = item.text()
        old = self.baseline.currentData() or {}
        patch = "\n".join(self.record.get("diffs", {}).get(name, [])) or "File không có thay đổi."
        if old:
            prior = "\n".join(old.get("diffs", {}).get(name, [])) or "File không có thay đổi."
            patch = f"Lượt đối chiếu · {old['id']}\n{prior}\n\nLượt đã chọn · {self.record['id']}\n{patch}"
        self.patch.setPlainText(patch)
