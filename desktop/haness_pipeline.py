"""Named local workflows for Haness."""
import fnmatch
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QWidget)
from rattel_verify.security import is_sensitive_path, mask_secrets
from haness_history import now, save_run


def default_pipeline(source):
    build, test = "", ""
    if (source / "package.json").is_file():
        build, test = "npm ci && npm run build", "npm test"
    elif any(source.glob("*.sln")) or any(source.glob("*.csproj")):
        build, test = "dotnet build", "dotnet test --no-build"
    elif (source / "Cargo.toml").is_file():
        build, test = "cargo build", "cargo test"
    elif (source / "go.mod").is_file():
        build, test = "go build ./...", "go test ./..."
    elif any(source.glob("*.py")) or (source / "tests").is_dir() or (source / "pyproject.toml").is_file():
        build = "py -3 -m compileall -q ."
        test = "py -3 -m unittest discover -v" + (" -s tests" if (source / "tests").is_dir() else "")
    return dict(kind="pipeline", name="Build → Test → ZIP", build=build, test=test, artifact=".")


def matches_scope(path, patterns):
    return not patterns.strip() or any(fnmatch.fnmatchcase(path, p.strip()) for p in patterns.split(";") if p.strip())


class WorkflowPicker(QWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(QLabel("Quy trình Haness"))
        self.combo = QComboBox()
        row.addWidget(self.combo, 1)
        edit = QPushButton("Thiết lập / lưu mẫu")
        edit.clicked.connect(self.edit)
        row.addWidget(edit)

    def load(self, choose=None):
        source = self.owner._effective_root()
        if source is None:
            self.key = None
            self.saved = {}
            self.combo.blockSignals(True)
            self.combo.clear()
            self.combo.addItem("Codex · yêu cầu mới", {})
            self.combo.setCurrentIndex(0)
            self.combo.blockSignals(False)
            return
        key = hashlib.sha256(os.path.normcase(str(source.resolve())).encode()).hexdigest()
        self.key = "haness/workflows/" + key
        self.saved = json.loads(self.owner.settings.value(self.key, "{}", type=str))
        self.combo.blockSignals(True)
        self.combo.clear()
        self.combo.addItem("Codex · yêu cầu mới", {})
        self.combo.addItem("Pipeline · Build → Test → ZIP", default_pipeline(source))
        for name, recipe in self.saved.items():
            self.combo.addItem(name, recipe)
        self.combo.setCurrentIndex(self.combo.findText(choose) if choose in self.saved else 0)
        self.combo.blockSignals(False)

    def edit(self):
        if not getattr(self, "key", None):
            QMessageBox.information(self, "Haness", "Chọn thư mục dự án trước khi thiết lập quy trình.")
            return
        recipe = self.combo.currentData() or {}
        pipeline = recipe.get("kind") == "pipeline"
        dialog = QDialog(self)
        dialog.setWindowTitle("Lưu quy trình cho dự án")
        form = QFormLayout(dialog)
        fields = {}
        definitions = [("name", "Tên quy trình", recipe.get("name", ""))]
        if pipeline:
            definitions += [(k, label, recipe[k]) for k, label in
                            (("build", "Lệnh build (cmd.exe)",), ("test", "Lệnh test (cmd.exe)"),
                             ("artifact", "Đường dẫn đóng ZIP (để trống để bỏ qua)",))]
        else:
            definitions += [("request", "Yêu cầu", self.owner.request.text()), ("model", "Model (trống = CLI)", recipe.get("model", self.owner.model)),
                            ("scope", "File được sửa (*.py;src/*.js)", recipe.get("scope", ""))]
        for key, label, value in definitions:
            fields[key] = QLineEdit(value)
            fields[key].setMinimumWidth(350)
            form.addRow(label, fields[key])
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if not dialog.exec():
            return
        result = {key: widget.text().strip() for key, widget in fields.items()}
        required = ("name","build","test") if pipeline else ("name","request")
        if not all(result[k] for k in required):
            QMessageBox.warning(self, "Haness", "Điền tên và các trường bắt buộc của quy trình.")
            return
        result["kind"] = "pipeline" if pipeline else "codex"
        self.saved[result["name"]] = result
        self.owner.settings.setValue(self.key, json.dumps(self.saved, ensure_ascii=False))
        self.load(result["name"])
        self.owner.workflow_changed()


SKIP = {".git", "__pycache__", ".venv", "venv", "node_modules", ".pytest_cache", ".codex", ".demo-runs"}


def excluded(path):
    return (path.name.lower() in SKIP or path.is_symlink() or path.is_junction()
            or is_sensitive_path(path.name))


def run_pipeline(source, output, runs, record, recipe, progress):
    from rattel_verify.trust import ISOLATION_REQUIRED
    raise PermissionError(ISOLATION_REQUIRED)
