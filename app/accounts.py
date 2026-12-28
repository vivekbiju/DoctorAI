"""Local research account management. No public registration or default passwords."""
import argparse
import getpass
import hashlib
import hmac
import re
import secrets
import sqlite3
import sys
import time
from contextlib import closing, contextmanager
from pathlib import Path
from threading import Lock
from collections import deque
from typing import Literal
from datetime import datetime, timezone
import os

from pydantic import BaseModel, ConfigDict, Field, SecretStr

COOKIE = "doctorai_session"
SESSION_SECONDS = 8 * 3600
Role = Literal["admin", "reviewer"]
USERNAME = re.compile(r"[a-z][a-z0-9_.-]{2,31}")


class AccountError(Exception):
    pass


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=32)
    password: SecretStr = Field(min_length=1, max_length=128)


class CreateAccount(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=3, max_length=32)
    password: SecretStr = Field(min_length=15, max_length=128)
    role: Role = "reviewer"


def digest_password(password: str, salt: bytes) -> bytes:
    # OWASP scrypt profile N=2^15, r=8, p=3 (32 MiB per invocation).
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**15, r=8, p=3, dklen=32, maxmem=64*1024*1024)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class LoginLimiter:
    """Bounded, process-local throttle for a single-user-machine prototype."""
    def __init__(self, limit=8, window=60):
        self.limit = limit
        self.window = window
        self.attempts = deque()
        self.lock = Lock()

    def allow(self) -> bool:
        with self.lock:
            current = time.monotonic()
            while self.attempts and current - self.attempts[0] >= self.window:
                self.attempts.popleft()
            if len(self.attempts) >= self.limit:
                return False
            self.attempts.append(current)
            return True


class Accounts:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.write() as con:
            con.execute("""CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL UNIQUE,
                role TEXT NOT NULL CHECK(role IN ('admin','reviewer')),
                password_hash BLOB NOT NULL, salt BLOB NOT NULL, created_at TEXT NOT NULL
            )""")
            con.execute("""CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                csrf TEXT NOT NULL, expires_at INTEGER NOT NULL
            )""")
            con.execute("""CREATE TABLE IF NOT EXISTS auth_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT, occurred_at TEXT NOT NULL,
                actor TEXT NOT NULL, action TEXT NOT NULL, target TEXT NOT NULL
            )""")

    def connect(self):
        con = sqlite3.connect(self.path, timeout=5)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        return con

    @contextmanager
    def write(self):
        with closing(self.connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            try:
                yield con
                con.commit()
            except BaseException:
                con.rollback()
                raise

    @staticmethod
    def event(con, actor, action, target):
        con.execute("INSERT INTO auth_events(occurred_at,actor,action,target) VALUES (?,?,?,?)",
                    (now(), actor, action, target))

    def create(self, username: str, password: str, role: Role, actor="local-cli") -> dict:
        username = username.strip().lower()
        if not USERNAME.fullmatch(username) or username in {"local-cli", "unauthenticated", "test-only"}:
            raise AccountError("Choose a non-reserved username of 3–32 lowercase letters, numbers, dots, underscores or hyphens; start with a letter.")
        if not 15 <= len(password) <= 128 or role not in ("admin", "reviewer"):
            raise AccountError("Use a 15–128 character passphrase and a valid role.")
        salt = secrets.token_bytes(16)
        digest = digest_password(password, salt)
        try:
            with self.write() as con:
                con.execute("INSERT INTO users(username,role,password_hash,salt,created_at) VALUES (?,?,?,?,?)",
                            (username, role, digest, salt, now()))
                self.event(con, actor, "account_created", username)
        except sqlite3.IntegrityError:
            raise AccountError("Username is already registered.") from None
        return {"username": username, "role": role}

    def login(self, username: str, password: str, previous_token: str | None = None):
        username = username.strip().lower()
        with closing(self.connect()) as con:
            row = con.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        trial = digest_password(password, row["salt"] if row else bytes(16))
        if row is None or not hmac.compare_digest(trial, row["password_hash"]):
            with self.write() as con:
                self.event(con, "unauthenticated", "login_failed", "login")
            return None
        token = secrets.token_urlsafe(32)
        csrf = secrets.token_urlsafe(32)
        with self.write() as con:
            con.execute("DELETE FROM sessions WHERE expires_at<=?", (int(time.time()),))
            if previous_token:
                con.execute("DELETE FROM sessions WHERE token_hash=?", (token_digest(previous_token),))
            con.execute("INSERT INTO sessions(token_hash,user_id,csrf,expires_at) VALUES (?,?,?,?)",
                        (token_digest(token), row["id"], csrf, int(time.time()) + SESSION_SECONDS))
            self.event(con, row["username"], "login", row["username"])
        return token, {"username": row["username"], "role": row["role"], "csrf": csrf}

    def session(self, token: str | None):
        if not token or len(token) > 128:
            return None
        with closing(self.connect()) as con:
            row = con.execute("""SELECT u.username,u.role,s.csrf FROM sessions s
                JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires_at>?""",
                (token_digest(token), int(time.time()))).fetchone()
            return dict(row) if row else None

    def logout(self, token: str, actor: str):
        with self.write() as con:
            con.execute("DELETE FROM sessions WHERE token_hash=?", (token_digest(token),))
            self.event(con, actor, "logout", actor)

    def users(self):
        with closing(self.connect()) as con:
            return [dict(r) for r in con.execute("SELECT username,role,created_at FROM users ORDER BY id")]

    def events(self):
        with closing(self.connect()) as con:
            return [dict(r) for r in con.execute("SELECT id,occurred_at,actor,action,target FROM auth_events ORDER BY id DESC LIMIT 200")]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["create"])
    parser.add_argument("username")
    parser.add_argument("--role", choices=["admin", "reviewer"], required=True)
    parser.add_argument("--password-stdin", action="store_true", help="Read password from stdin (isolated CI only).")
    args = parser.parse_args()
    if args.password_stdin:
        password = sys.stdin.readline().rstrip("\r\n")
    else:
        if not sys.stdin.isatty():
            raise SystemExit("Run interactively to enter a hidden passphrase.")
        password = getpass.getpass("Passphrase (15+ characters): ")
        if password != getpass.getpass("Confirm passphrase: "):
            raise SystemExit("Passphrases do not match.")
    path = Path(os.environ.get("DOCTORAI_DB_PATH", str(Path(__file__).resolve().parent.parent / "data" / "doctorai.db")))
    try:
        user = Accounts(path).create(args.username, password, args.role)
    except AccountError as exc:
        raise SystemExit(str(exc)) from None
    print(f"Created local {user['role']} account: {user['username']}")


if __name__ == "__main__":
    main()
