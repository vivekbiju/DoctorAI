"""Explicit, offline SQLite -> PostgreSQL migration for synthetic DoctorAI data."""
import argparse
from contextlib import closing
from pathlib import Path
import os
import sqlite3
from datetime import datetime, timezone
from uuid import uuid4

from app.database import configured_backend
from app.postgres import PostgresConfig, PostgresDatabase

# Fixed table/column list, dependency order. Session tokens are intentionally excluded.
TABLES = (
    ("cases", ("id","fixture","status","summary","created_at","synthetic")),
    ("case_events", ("id","case_id","event_type","occurred_at","actor")),
    ("case_drafts", ("case_id","draft_json")),
    ("case_reports", ("case_id","source_pdf","report_json")),
    ("case_interviews", ("case_id","interview_json")),
    ("users", ("id","username","role","password_hash","salt","created_at","active")),
    ("auth_events", ("id","occurred_at","actor","action","target")),
)


def backup_sqlite(source: Path, backup: Path):
    if not source.is_file():
        raise RuntimeError("Source SQLite database does not exist.")
    # Never overwrite a backup. The source is opened read-only.
    if not backup.parent.is_dir():
        raise RuntimeError("Backup directory does not exist.")
    fd = os.open(backup, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    try:
        with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as src, closing(sqlite3.connect(backup)) as dst:
            src.backup(dst)
            if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise RuntimeError("SQLite backup failed integrity validation.")
            if dst.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise RuntimeError("SQLite backup contains invalid foreign keys.")
    except BaseException:
        backup.unlink(missing_ok=True)
        raise


def migrate(source: Path, backup: Path, target: PostgresDatabase):
    backup_sqlite(source, backup)
    counts = {}
    with closing(sqlite3.connect(backup.resolve().as_uri() + "?mode=ro", uri=True)) as src:
        if src.execute("PRAGMA user_version").fetchone()[0] != 4:
            raise RuntimeError("Use a current DoctorAI SQLite database (case schema version 4).")
        # Verify required columns before touching destination data.
        for table, columns in TABLES:
            present = {row[1] for row in src.execute(f"PRAGMA table_info({table})")}
            if not set(columns).issubset(present):
                raise RuntimeError("Source schema is incomplete. Start the current SQLite application first.")
        target.initialize()
        with target.write() as dest:
            for table in [t for t,_ in TABLES] + ["sessions"]:
                if dest.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"]:
                    raise RuntimeError("PostgreSQL destination is not empty. Migration will not overwrite or merge.")
            for table, columns in TABLES:
                names = ",".join(columns)
                order = columns[0]
                source_rows = src.execute(f"SELECT {names} FROM {table} ORDER BY {order}").fetchall()
                markers = ",".join("?" for _ in columns)
                for row in source_rows:
                    dest.execute(f"INSERT INTO {table}({names}) VALUES ({markers})", row)
                # Verify values (including PDF bytes, hashes and JSON), not only counts.
                # String primary keys are sorted in Python to avoid locale differences.
                copied = [tuple(row[c] for c in columns) for row in dest.execute(f"SELECT {names} FROM {table}")]
                if sorted(source_rows, key=lambda r:r[0]) != sorted(copied, key=lambda r:r[0]):
                    raise RuntimeError("Destination verification failed. Import rolled back.")
                counts[table] = len(source_rows)
                if table in ("case_events","users","auth_events"):
                    next_id = max((row[0] for row in source_rows), default=0) + 1
                    dest.execute(f"ALTER TABLE {table} ALTER COLUMN id RESTART WITH {next_id}")
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path(os.environ.get("DOCTORAI_DB_PATH", "/app/data/doctorai.db")))
    parser.add_argument("--confirm-offline", action="store_true", help="Confirm the SQLite app is stopped and the PostgreSQL destination is empty.")
    args = parser.parse_args()
    if not args.confirm_offline:
        parser.error("Stop the application and pass --confirm-offline before importing.")
    if configured_backend() != "postgres":
        parser.error("Select the PostgreSQL backend for this one-off migration.")
    backup = args.source.with_name("doctorai-backup-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8] + ".db")
    try:
        counts = migrate(args.source, backup, PostgresDatabase(PostgresConfig.from_env()))
    except Exception:
        # Do not print database exceptions, which may contain row or credential details.
        raise SystemExit("Migration failed; destination changes rolled back. Verify source schema, empty destination and database configuration. Any completed backup is retained.") from None
    print("SQLite backup:", backup.name)
    print("Verified migrated row counts:", counts)
    print("Sessions were not copied. Sign in again with existing credentials.")


if __name__ == "__main__":
    main()
