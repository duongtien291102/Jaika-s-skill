"""Isolated SQLite reference projection. No paths or connection strings are accepted."""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile


def checked_state(state):
    from .business import ChildFailure

    with tempfile.TemporaryDirectory(prefix="rattel-a3-synthetic-") as directory:
        with closing(sqlite3.connect(Path(directory) / "fixture.sqlite3")) as db:
            db.execute("PRAGMA foreign_keys = ON")
            if db.execute("PRAGMA foreign_keys").fetchone() != (1,):
                raise ChildFailure("BLOCKED", "SQLITE_FK_UNAVAILABLE")
            db.executescript("""
                CREATE TABLE inventory(id INTEGER PRIMARY KEY, available INTEGER NOT NULL);
                CREATE TABLE held(key TEXT PRIMARY KEY NOT NULL, quantity INTEGER NOT NULL CHECK(quantity > 0),
                                  active INTEGER NOT NULL CHECK(active IN (0,1)),
                                  inventory_id INTEGER NOT NULL REFERENCES inventory(id));
            """)
            try:
                with db:
                    db.execute("INSERT INTO inventory VALUES (?, ?)", (1, state["available"]))
                    db.executemany("INSERT INTO held VALUES (?, ?, ?, ?)",
                                   [(key, item["quantity"], int(item["active"]), 1)
                                    for key, item in state["reservations"].items()])
            except sqlite3.IntegrityError as exc:
                raise ChildFailure("ERROR", "SYNTHETIC_CONSTRAINT_REJECTED") from exc
            if db.execute("PRAGMA foreign_key_check").fetchone() or db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise ChildFailure("ERROR", "SYNTHETIC_FIXTURE_INTEGRITY")
            stock = db.execute("SELECT available FROM inventory WHERE id = 1").fetchone()[0]
            reservations = {key: {"quantity": quantity, "active": bool(active)}
                            for key, quantity, active in db.execute("SELECT key,quantity,active FROM held ORDER BY key")}
            return {"available": stock, "reservations": reservations}
