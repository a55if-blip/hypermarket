"""Tests for the Local-First Remote Commander core (P0).

Safety properties under test: workspace confinement for file ops,
no-shell execution, approval gating for dangerous commands, pairing
token hygiene, and persistent queue state.

Run: python3 test_local_commander.py
"""
from __future__ import annotations

import os
import stat
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import local_commander as lc  # noqa: E402


def _commander():
    root = Path(tempfile.mkdtemp(prefix="lc-test-"))
    return lc.Commander(root), root


def test_pairing_token_created_private_and_masked():
    c, root = _commander()
    token = c.ensure_token()
    token_path = root / ".local-commander" / "token"
    assert token_path.exists()
    assert stat.S_IMODE(token_path.stat().st_mode) == 0o600
    assert token not in lc.mask_secret(token)


def test_file_ops_confined_to_workspace():
    c, root = _commander()
    c.submit("file-write", {"path": "notes/hello.txt", "content": "hi"})
    task = c.run_next()
    assert task["status"] == "done", task
    assert (root / "notes" / "hello.txt").read_text() == "hi"
    for bad in ("../escape.txt", "/etc/passwd", "a/../../escape.txt"):
        try:
            c.submit("file-write", {"path": bad, "content": "x"})
        except lc.CommanderError:
            pass
        else:
            raise AssertionError(f"escape path {bad!r} must be rejected")


def test_shell_runs_without_a_shell_and_metachars_rejected():
    c, _ = _commander()
    c.submit("shell", {"cmd": "echo hello"})
    task = c.run_next()
    assert task["status"] == "done" and "hello" in task["result"], task
    try:
        c.submit("shell", {"cmd": "echo hi | wc -c"})
    except lc.CommanderError:
        pass
    else:
        raise AssertionError("shell metacharacters must be rejected (no shell)")


def test_dangerous_commands_require_approval():
    c, _ = _commander()
    task_id = c.submit("shell", {"cmd": "git push origin main"})
    task = c.get(task_id)
    assert task["status"] == "awaiting_approval", task
    # Runner must not execute awaiting-approval tasks.
    assert c.run_next() is None
    c.approve(task_id)
    assert c.get(task_id)["status"] == "queued"
    c.reject(task_id)
    assert c.get(task_id)["status"] == "rejected"
    assert lc.classify_command("rm -rf build") == "approval"
    assert lc.classify_command("gcloud run deploy svc") == "approval"
    assert lc.classify_command("echo hi") == "run"


def test_queue_persists_across_reopen():
    c, root = _commander()
    c.submit("shell", {"cmd": "echo persisted"})
    reopened = lc.Commander(root)
    tasks = reopened.list()
    assert len(tasks) == 1 and tasks[0]["status"] == "queued"
    done = reopened.run_next()
    assert done["status"] == "done" and "persisted" in done["result"]


def test_approved_touch_actually_executes():
    c, root = _commander()
    task_id = c.submit("shell", {"cmd": "touch marker.txt"})
    assert c.get(task_id)["status"] == "queued"  # touch is not dangerous
    c.run_next()
    assert (root / "marker.txt").exists()


def test_code_execution_classified_approval():
    # CRITICAL/HIGH (review slice 3): code-exec forms must not fall
    # through to the plain allowed-executable path.
    assert lc.classify_command("python3 -u -c pass") == "approval"
    assert lc.classify_command("python3 -c pass") == "approval"
    assert lc.classify_command("python3 scripts/x.py") == "approval"
    assert lc.classify_command("git --no-pager push origin main") == "approval"
    assert lc.classify_command("git -c user.name=x push") == "approval"
    assert lc.classify_command("git -C /tmp status") == "approval"  # -C path form gated
    assert lc.classify_command("cargo test") == "approval"
    assert lc.classify_command("git status") == "run"
    assert lc.classify_command("git log --oneline -3") == "run"
    assert lc.classify_command("cargo --version") == "run"


def test_shell_argv_paths_confined():
    c, root = _commander()
    for bad in ("cat /etc/passwd", "ls ..", "touch ../escape.txt", "cat sub/../../etc/passwd"):
        try:
            c.submit("shell", {"cmd": bad})
        except lc.CommanderError:
            pass
        else:
            raise AssertionError(f"escaping argv path must be rejected: {bad!r}")
    (root / "notes").mkdir()
    c.submit("shell", {"cmd": "touch notes/../marker2.txt"})
    task = c.run_next()
    assert task["status"] == "done", task
    assert (root / "marker2.txt").exists()
    # Non-zero exit is a failed task, never a silent "done".
    c.submit("shell", {"cmd": "false"})
    assert c.run_next()["status"] == "failed"


def test_token_fingerprint_is_hash_not_secret_slice():
    c, _ = _commander()
    token = c.ensure_token()
    fp = c.token_fingerprint()
    assert token[:8] not in fp and token[-8:] not in fp


def test_git_config_and_attached_options_gated():
    # HIGHs (slice-3 re-review): `-c` config can set pager/sshCommand;
    # attached `-C<path>` must not evade path confinement.
    assert lc.classify_command("git -c core.pager=/tmp/evil log") == "approval"
    assert lc.classify_command("git -ccore.pager=x log") == "approval"
    assert lc.classify_command("git -C/etc status") == "approval"
    assert lc.classify_command("git --no-pager status") == "run"
    c, _ = _commander()
    for bad in ("git -C/etc status", "cat -n/etc/passwd", "ls --git-dir=/etc status"):
        try:
            c.submit("shell", {"cmd": bad})
        except lc.CommanderError:
            pass
        else:
            raise AssertionError(f"attached/outside path must be rejected: {bad!r}")


def test_existing_loose_token_repaired_to_0600():
    c, root = _commander()
    token_path = root / ".local-commander" / "token"
    token_path.write_text("x" * 40)
    os.chmod(token_path, 0o644)
    c.ensure_token()
    assert stat.S_IMODE(token_path.stat().st_mode) == 0o600


if __name__ == "__main__":
    import traceback
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except Exception as exc:
                fails += 1
                print(f"FAIL {name}: {type(exc).__name__}: {exc}")
                traceback.print_exc()
    sys.exit(1 if fails else 0)
