"""Offline tests for the shell tool safeguards; real restore is tested in Docker CI."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "pg_recovery.sh"


@unittest.skipUnless(shutil.which("bash") and os.name == "posix", "Linux recovery script tests")
class RecoveryTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(TemporaryDirectory())
        self.directory = Path(tmp)
        self.env = {**os.environ, "PGDATABASE": "doctorai", "DOCTORAI_BACKUP_DIR": tmp}

    def archive(self, day, valid=True):
        name = f"doctorai-202612{day:02d}T010000Z-" + "a" * 32 + ".dump"
        path = self.directory / name
        path.write_bytes(b"fictional-test-archive")
        digest = hashlib.sha256(path.read_bytes()).hexdigest() if valid else "0" * 64
        path.with_name(name + ".sha256").write_text(digest + "\n")
        return path

    def run_tool(self, *args, env=None):
        return subprocess.run(["bash", str(SCRIPT), *args], env=env or self.env,
                              text=True, capture_output=True, timeout=10)

    def test_empty_and_checksum_list(self):
        self.assertIn("No completed backups", self.run_tool("list").stdout)
        a, b = self.archive(26), self.archive(27, False)
        text = self.run_tool("list").stdout
        self.assertIn(a.name+" | checksum OK", text)
        self.assertIn(b.name+" | checksum FAILED", text)

    def test_refuse_corruption_traversal_and_unsafe_database(self):
        corrupt = self.archive(27, False)
        for name in (corrupt.name, "../other.dump", "latest"):
            res = self.run_tool("verify", name)
            self.assertNotEqual(res.returncode, 0)
        res = self.run_tool("list", env={**self.env, "PGDATABASE":"postgres"})
        self.assertNotEqual(res.returncode, 0)

    def test_prune_preview_and_explicit_apply(self):
        oldest, latest, invalid = self.archive(25), self.archive(26), self.archive(27, False)
        unrelated = self.directory / "other.dump"
        unrelated.write_text("keep")
        result = self.run_tool("prune", "1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Would remove: "+oldest.name, result.stdout)
        self.assertTrue(oldest.exists())
        result = self.run_tool("prune", "1", "--apply")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(oldest.exists())
        self.assertFalse(oldest.with_name(oldest.name+".sha256").exists())
        self.assertTrue(latest.exists())
        self.assertTrue(invalid.exists())
        self.assertTrue(unrelated.exists())
        self.assertNotEqual(self.run_tool("prune","0","--apply").returncode,0)

    def test_mock_backup_and_restore_never_target_live_database(self):
        tools = self.directory / "bin"
        tools.mkdir()
        log = self.directory / "commands.log"
        stub = """#!/usr/bin/env bash
set -eu
name=${0##*/}
printf '%s %s\n' "$name" "$*" >>"$RECOVERY_TEST_LOG"
case "$name" in
  pg_dump)
    for arg in "$@"; do
      case "$arg" in --file=*) printf 'fake archive' >"${arg#--file=}";; esac
    done;;
  psql)
    case "$*" in
      *'SELECT version'*) echo 1;;
      *'SELECT count(*) FROM public.sessions'*) echo 0;;
      *) echo cases=1;;
    esac;;
  pg_restore)
    if [[ "$*" == *"--dbname="* && "${MOCK_FAIL_RESTORE:-0}" == 1 ]]; then exit 2; fi;;
esac
"""
        for name in ("pg_dump", "pg_restore", "createdb", "dropdb", "psql"):
            path = tools / name
            path.write_text(stub)
            path.chmod(0o700)
        env = {**self.env, "PATH":str(tools)+os.pathsep+self.env["PATH"], "RECOVERY_TEST_LOG":str(log)}
        created = self.run_tool("backup", env=env)
        self.assertEqual(created.returncode, 0, created.stderr)
        self.assertIn("Isolated restore verified", created.stdout)
        self.assertEqual(len(list(self.directory.glob("*.dump"))), 1)
        self.assertIn("--exclude-table-data=public.sessions",log.read_text())
        recovered = self.run_tool("restore","latest", env=env)
        self.assertEqual(recovered.returncode, 0, recovered.stderr)
        self.assertRegex(recovered.stdout, r"Restored database: doctorai_recovery_[a-f0-9]{32}")
        before = log.read_text().count("dropdb ")
        failed = self.run_tool("verify","latest", env={**env,"MOCK_FAIL_RESTORE":"1"})
        self.assertNotEqual(failed.returncode,0)
        self.assertEqual(log.read_text().count("dropdb "), before + 1)
        lines = log.read_text().splitlines()
        for line in lines:
            if line.startswith(("createdb ", "dropdb ")):
                self.assertRegex(line, r"doctorai_recovery_[a-f0-9]{32}$")
            if line.startswith("pg_restore ") and "--dbname=" in line:
                self.assertRegex(line, r"--dbname=doctorai_recovery_[a-f0-9]{32} ")
                self.assertNotIn("--clean",line)
                self.assertNotIn("--create",line)
