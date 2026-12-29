"""SHA-256 workspace snapshotting and post-edit spec integrity verification."""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .policy import ActiveScope, match_glob

MAX_SNAPSHOT_FILES = 10_000
MAX_SNAPSHOT_BYTES = 500 * 1024 * 1024  # 500 MB

IGNORED_DIRS = frozenset({
    "node_modules", ".git", "dist", "build", "target", "coverage",
    ".venv", "venv", "__pycache__",
})


@dataclass(frozen=True)
class IntegrityReport:
    passed: bool
    added: list[str] = field(default_factory=list)
    modified: list[str] = field(default_factory=list)
    deleted: list[str] = field(default_factory=list)
    test_files_changed: list[str] = field(default_factory=list)
    forbidden_files_touched: list[str] = field(default_factory=list)
    outside_allowed_paths: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _is_ignored(rel_parts: tuple[str, ...]) -> bool:
    return any(part in IGNORED_DIRS for part in rel_parts)


def is_private_path(path):
    if any(part.lower().startswith(".env") or part.lower() in {"secrets", "credentials", "backups", "dumps"}
           for part in path.parts):
        return True
    return (path.suffix.lower() in {".db", ".sqlite", ".sqlite3", ".dump", ".bak", ".sql", ".pem", ".key", ".csv"}
            or path.name.lower().startswith(("backup", "dump", "credentials", "secrets")))


def take_snapshot(
    workspace_root: Path,
    *,
    max_files: int = MAX_SNAPSHOT_FILES,
    max_bytes: int = MAX_SNAPSHOT_BYTES,
) -> dict[str, str]:
    """Compute SHA-256 hashes for non-symlink, non-ignored files in workspace_root."""
    root = workspace_root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError(f"Workspace is not a directory: {root}")

    candidates: list[tuple[str, Path]] = []
    for item in sorted(root.rglob("*")):
        if item.is_symlink():
            continue
        rel = item.relative_to(root)
        if (_is_ignored(rel.parts) or is_private_path(rel)
                or getattr(item, "is_junction", lambda: False)()
                or any(getattr(parent, "is_junction", lambda: False)() for parent in item.parents if parent != root)):
            continue
        if not item.is_file():
            continue
        candidates.append((rel.as_posix(), item))
        if len(candidates) > max_files:
            raise ValueError(f"Snapshot exceeds max_files={max_files}")

    if not candidates:
        raise ValueError("Snapshot is empty — workspace_root may be wrong.")

    hashes: dict[str, str] = {}
    total_bytes = 0
    for rel_posix, path in candidates:
        try:
            data = path.read_bytes()
        except OSError:
            continue
        total_bytes += len(data)
        if total_bytes > max_bytes:
            raise ValueError(f"Snapshot exceeds max_bytes={max_bytes}")
        hashes[rel_posix] = hashlib.sha256(data).hexdigest()
    return hashes


def compare_snapshots(
    before: dict[str, str],
    after: dict[str, str],
    scope: ActiveScope,
) -> IntegrityReport:
    """Compare pre/post snapshots against spec-locked allowed_paths, test_files, and forbidden_files."""
    before_keys = set(before)
    after_keys = set(after)

    added = sorted(after_keys - before_keys)
    deleted = sorted(before_keys - after_keys)
    modified = sorted(k for k in (before_keys & after_keys) if before[k] != after[k])
    changed = sorted(set(added) | set(modified) | set(deleted))

    test_files_changed = [
        p for p in changed if any(match_glob(p, pat) for pat in scope.test_files)
    ]
    forbidden_files_touched = [
        p for p in changed if any(match_glob(p, pat) for pat in scope.forbidden_files)
    ]
    outside_allowed_paths = [
        p for p in changed
        if scope.allowed_paths and not any(match_glob(p, pat) for pat in scope.allowed_paths)
    ]

    passed = not (test_files_changed or forbidden_files_touched or outside_allowed_paths)
    return IntegrityReport(
        passed=passed,
        added=added,
        modified=modified,
        deleted=deleted,
        test_files_changed=test_files_changed,
        forbidden_files_touched=forbidden_files_touched,
        outside_allowed_paths=outside_allowed_paths,
    )
