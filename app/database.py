"""Select one backend for both case and account repositories. Never fall back."""
import os
from pathlib import Path

from app.accounts import Accounts
from app.postgres import PostgresConfig, PostgresDatabase, PostgresAccounts, PostgresCaseStore
from app.store import SQLiteCaseStore


def configured_backend():
    backend = os.environ.get("DOCTORAI_DATABASE_BACKEND", "sqlite")
    if backend not in ("sqlite", "postgres"):
        raise RuntimeError("DOCTORAI_DATABASE_BACKEND must be sqlite or postgres.")
    return backend


def configured_repositories(path: Path, *, explicit_sqlite=False, postgres_config=None):
    backend = "postgres" if postgres_config is not None else ("sqlite" if explicit_sqlite else configured_backend())
    if backend == "sqlite":
        return backend, SQLiteCaseStore(path), Accounts(path)
    db = PostgresDatabase(postgres_config or PostgresConfig.from_env())
    db.initialize()
    return backend, PostgresCaseStore(db), PostgresAccounts(db)


def configured_accounts(path: Path):
    if configured_backend() == "sqlite":
        return Accounts(path)
    db = PostgresDatabase(PostgresConfig.from_env())
    db.initialize()
    return PostgresAccounts(db)
