"""Local-First Remote Commander — P0 core.

A self-hosted, local-only task executor for this Mac: persistent task
queue (SQLite under <root>/.local-commander/), workspace-confined file
operations, and shell execution WITHOUT a shell (argv list only).
Dangerous commands (deletes, deploys, pushes, privilege escalation,
remote shells) are queued as `awaiting_approval` and never run until a
human approves them here in the CLI. Every transition is audit-logged.

Out of scope for P0 (explicitly deferred): GUI/keyboard/mouse control
and browser automation (need the operator's macOS Accessibility grant
in System Settings), networking/remote dashboard, and any production,
financial, or external action — those remain approval-gated by design.
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import shlex
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

ALLOWED_EXECUTABLES = {
    "echo", "true", "false", "ls", "cat", "touch", "pwd", "whoami",
    "git", "python3", "cargo", "sqlite3", "stat", "wc", "head", "tail",
    "date", "sleep",
}

# argv[0] or argv patterns that always require human approval.
DANGER_EXECUTABLES = {
    "rm", "rmdir", "sudo", "su", "ssh", "scp", "sftp", "kill", "killall",
    "chmod", "chown", "diskutil", "launchctl", "defaults", "open",
}
DANGER_PHRASES = [
    ("git", "push"), ("gcloud", "run", "deploy"), ("gcloud", "app", "deploy"),
    ("firebase", "deploy"), ("vercel", "deploy"), ("fly", "deploy"),
    ("kubectl", "apply"), ("terraform", "apply"), ("docker", "push"),
    ("curl",), ("wget",), ("nc",), ("python3", "-c"),
]
SHELL_METACHARS = set("|&;<>`$(){}*?~#%") - {"%"}
MAX_OUTPUT = 8192
DEFAULT_TIMEOUT = 30


class CommanderError(ValueError):
    pass


def mask_secret(secret: str) -> str:
    if len(secret) <= 8:
        return "***"
    return f"{secret[:4]}…{secret[-4:]}"


GIT_READONLY = {"status", "log", "diff", "show", "rev-parse", "describe"}


def _git_subcommand(argv: list[str]) -> str | None:
    """First non-option token after `git`, skipping global options
    (`-c k=v`, `--no-pager`, `-C <path>`, `--git-dir=<path>`, …).
    Returns "__path_option__" when a path-taking global option is used."""
    i = 1
    while i < len(argv):
        tok = argv[i]
        if tok == "-c" or (tok.startswith("-c") and len(tok) > 2) \
                or tok == "--config" or tok.startswith("--config="):
            # `-c` config can set pager/sshCommand/editor — never ungated.
            return "__config_option__"
        if tok.startswith("-C") or tok in ("--git-dir", "--work-tree") \
                or tok.startswith("--git-dir=") or tok.startswith("--work-tree="):
            return "__path_option__"
        if tok.startswith("-"):
            i += 1
            continue
        return tok
    return None


def classify_command(cmd: str) -> str:
    """'run' | 'approval' | 'reject' for a shell-kind payload."""
    try:
        argv = shlex.split(cmd)
    except ValueError:
        return "reject"
    if not argv:
        return "reject"
    if any(ch in SHELL_METACHARS for ch in cmd):
        return "reject"  # no shell: metacharacters are never honoured
    exe = Path(argv[0]).name
    if exe in DANGER_EXECUTABLES:
        return "approval"
    # Code-execution forms always wait for a human: interpreter `-c`
    # anywhere in argv, script paths, cargo subcommands, git writes.
    if exe in ("python3", "python"):
        return "run" if argv[1:] in (["--version"], ["-V"]) else "approval"
    if exe == "cargo":
        return "run" if argv[1:] in (["--version"], ["-V"], ["--help"]) else "approval"
    if exe == "git":
        if argv[1:] in (["--version"], ["-V"]):
            return "run"
        sub = _git_subcommand(argv)
        if sub == "branch":
            rest = argv[argv.index("branch") + 1:]
            return "run" if all(t.startswith("-") for t in rest) else "approval"
        return "run" if sub in GIT_READONLY else "approval"
    joined = " ".join(argv)
    for phrase in DANGER_PHRASES:
        if " ".join(phrase) in joined or argv[: len(phrase)] == list(phrase):
            return "approval"
    if exe not in ALLOWED_EXECUTABLES:
        return "approval"  # unknown executables wait for a human
    return "run"


class Commander:
    def __init__(self, root: Path | str):
        self.root = Path(root).resolve()
        self.state_dir = self.root / ".local-commander"
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.state_dir / "queue.db"
        self.audit_path = self.state_dir / "audit.log"
        self._init_db()

    # -- storage ---------------------------------------------------------
    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._conn() as conn:
            conn.execute(
                """CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    status TEXT NOT NULL,
                    result TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                )""")

    def _audit(self, message: str) -> None:
        with self.audit_path.open("a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {message}\n")

    # -- pairing token -----------------------------------------------------
    def ensure_token(self) -> str:
        token_path = self.state_dir / "token"
        if token_path.exists():
            try:  # repair loose modes on pre-existing tokens
                os.chmod(token_path, 0o600)
            except OSError:
                pass
            return token_path.read_text(encoding="utf-8").strip()
        token = secrets.token_urlsafe(32)
        try:  # create private from birth — no world-readable race window
            fd = os.open(token_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            return token_path.read_text(encoding="utf-8").strip()
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(token)
        self._audit("pairing token created")
        return token

    def token_fingerprint(self) -> str:
        import hashlib
        digest = hashlib.sha256(self.ensure_token().encode()).hexdigest()
        return f"sha256:{digest[:12]}"

    # -- workspace confinement ----------------------------------------------
    def _confine(self, rel: str) -> Path:
        candidate = (self.root / rel).resolve()
        if candidate != self.root and self.root not in candidate.parents:
            raise CommanderError(f"path escapes workspace: {rel!r}")
        return candidate

    def _validate_argv_paths(self, argv: list[str]) -> None:
        """Every path-looking argv token must resolve inside the workspace.

        shell=False + cwd=root alone does not confine absolute/`../`
        path arguments to allowed executables (cat/ls/touch/…), so each
        token is checked here — at submit time and again at run time.
        """
        def check(value: str) -> None:
            if "/" in value or value in (".", "..") or value.startswith("~"):
                self._confine(value)

        path_opts = {"-C", "--git-dir", "--work-tree", "-f", "--output", "-o", "--file"}
        tokens = list(argv[1:])
        i = 0
        while i < len(tokens):
            tok = tokens[i]
            if tok in path_opts and i + 1 < len(tokens):
                check(tokens[i + 1])
                i += 2
                continue
            if tok.startswith("--") and "=" in tok:
                check(tok.split("=", 1)[1])
            elif tok.startswith("-") and tok != "-":
                # Attached short-option values: -C<path>, -n<path>, -f<path>…
                if len(tok) > 2 and tok[1].isalpha():
                    check(tok[2:])
            else:
                check(tok)
            i += 1

    # -- queue operations -----------------------------------------------------
    def submit(self, kind: str, payload: dict) -> int:
        if kind == "file-write":
            self._confine(payload["path"])  # validate now, fail fast
        elif kind == "file-read":
            self._confine(payload["path"])
        elif kind == "shell":
            verdict = classify_command(payload["cmd"])
            if verdict == "reject":
                raise CommanderError(f"command rejected (unsupported/malformed): {payload['cmd']!r}")
            self._validate_argv_paths(shlex.split(payload["cmd"]))
        else:
            raise CommanderError(f"unknown task kind {kind!r}")
        status = "queued"
        if kind == "shell" and classify_command(payload["cmd"]) == "approval":
            status = "awaiting_approval"
        now = time.time()
        with self._conn() as conn:
            cur = conn.execute(
                "INSERT INTO tasks(kind,payload,status,created_at,updated_at) VALUES(?,?,?,?,?)",
                (kind, json.dumps(payload), status, now, now))
            task_id = cur.lastrowid
        self._audit(f"submit #{task_id} {kind} status={status}")
        return task_id

    def get(self, task_id: int) -> dict:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        if row is None:
            raise CommanderError(f"unknown task {task_id}")
        return dict(row)

    def list(self, limit: int = 50) -> list[dict]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM tasks ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    def _set_status(self, task_id: int, status: str, result: str = "") -> None:
        with self._conn() as conn:
            conn.execute(
                "UPDATE tasks SET status=?, result=?, updated_at=? WHERE id=?",
                (status, result[:MAX_OUTPUT], time.time(), task_id))
        self._audit(f"task #{task_id} -> {status}")

    def approve(self, task_id: int) -> None:
        task = self.get(task_id)
        if task["status"] != "awaiting_approval":
            raise CommanderError(f"task #{task_id} is {task['status']}, not awaiting approval")
        self._set_status(task_id, "queued")

    def reject(self, task_id: int) -> None:
        task = self.get(task_id)
        if task["status"] not in ("awaiting_approval", "queued"):
            raise CommanderError(f"task #{task_id} is {task['status']}, cannot reject")
        self._set_status(task_id, "rejected")

    # -- execution ------------------------------------------------------------
    def run_next(self, timeout: int = DEFAULT_TIMEOUT) -> dict | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM tasks WHERE status='queued' ORDER BY id ASC LIMIT 1").fetchone()
        if row is None:
            return None
        task = dict(row)
        self._set_status(task["id"], "running")
        try:
            output = self._execute(task["kind"], json.loads(task["payload"]), timeout)
            self._set_status(task["id"], "done", output)
        except Exception as exc:  # noqa: BLE001 - record, never crash the queue
            self._set_status(task["id"], "failed", f"{type(exc).__name__}: {exc}")
        return self.get(task["id"])

    def _execute(self, kind: str, payload: dict, timeout: int) -> str:
        if kind == "file-write":
            path = self._confine(payload["path"])
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(payload["content"], encoding="utf-8")
            return f"wrote {len(payload['content'])} chars to {payload['path']}"
        if kind == "file-read":
            path = self._confine(payload["path"])
            return path.read_text(encoding="utf-8")[:MAX_OUTPUT]
        if kind == "shell":
            argv = shlex.split(payload["cmd"])
            self._validate_argv_paths(argv)  # defence in depth at run time
            proc = subprocess.run(
                argv, cwd=str(self.root), capture_output=True, text=True,
                timeout=timeout, shell=False)
            output = (proc.stdout or "") + (proc.stderr or "")
            if proc.returncode != 0:
                raise CommanderError(f"exit={proc.returncode}: {output[:500]}")
            return f"exit={proc.returncode}\n{output[:MAX_OUTPUT]}"
        raise CommanderError(f"unknown task kind {kind!r}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Local-First Remote Commander (P0 core)")
    ap.add_argument("--root", default=os.environ.get("LOCAL_COMMANDER_ROOT", "."))
    sub = ap.add_subparsers(dest="action", required=True)
    sub.add_parser("init")
    p = sub.add_parser("submit"); p.add_argument("kind"); p.add_argument("json_payload")
    sub.add_parser("list")
    p = sub.add_parser("approve"); p.add_argument("task_id", type=int)
    p = sub.add_parser("reject"); p.add_argument("task_id", type=int)
    sub.add_parser("run-next")
    sub.add_parser("status")
    args = ap.parse_args(argv)
    commander = Commander(Path(args.root))
    if args.action == "init":
        print(f"root={commander.root} token={commander.token_fingerprint()}")
    elif args.action == "submit":
        task_id = commander.submit(args.kind, json.loads(args.json_payload))
        print(f"submitted #{task_id} status={commander.get(task_id)['status']}")
    elif args.action == "list":
        for t in commander.list():
            print(f"#{t['id']} {t['kind']} {t['status']} {t['payload'][:80]}")
    elif args.action == "approve":
        commander.approve(args.task_id); print(f"#{args.task_id} queued")
    elif args.action == "reject":
        commander.reject(args.task_id); print(f"#{args.task_id} rejected")
    elif args.action == "run-next":
        task = commander.run_next()
        print(task if task is None else f"#{task['id']} {task['status']}: {task['result'][:200]}")
    elif args.action == "status":
        counts = {}
        for t in commander.list(1000):
            counts[t["status"]] = counts.get(t["status"], 0) + 1
        print(f"root={commander.root} token={commander.token_fingerprint()} tasks={counts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
