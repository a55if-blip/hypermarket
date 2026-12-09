# Local-First Remote Commander — P0 core

A self-hosted local task executor for this Mac. No cloud subscription,
no metered remote-call allowance: queue, audit log, and pairing token
live under `<root>/.local-commander/` on this machine.

## What P0 does

- Persistent task queue (SQLite) with states
  `queued → running → done/failed`, `awaiting_approval`, `rejected`.
- File operations confined to the workspace root (resolved-path check;
  `../`, absolute escapes, and symlink escapes are rejected).
- Shell tasks executed **without a shell** (argv list via
  `subprocess(shell=False)`); pipelines/redirection/metacharacters and
  malformed commands are rejected outright.
- Dangerous commands (deploys, `git push`, `rm`, `sudo`, `ssh`, unknown
  executables, …) are queued as `awaiting_approval` and never run until
  a human approves them in the CLI.
- Pairing token: generated once, mode `0600`, only ever shown masked.
- Append-only audit log of every submission/transition.

## Usage

```bash
python3 local-commander/local_commander.py --root . init
python3 local-commander/local_commander.py --root . submit shell '{"cmd":"echo hello"}'
python3 local-commander/local_commander.py --root . list
python3 local-commander/local_commander.py --root . approve 3   # if awaiting approval
python3 local-commander/local_commander.py --root . run-next
python3 local-commander/local_commander.py --root . status
```

## Deferred (later phases, explicit)

- **P1 GUI/browser control** — needs the operator to grant macOS
  Accessibility permission to the controlling app in System Settings;
  an agent must not self-grant it. Not built here.
- **P4 remote dashboard** — no network listener in P0 (local CLI only).
- Production, financial, DNS, deploy, and external-message actions
  remain approval-gated by policy, not just by the danger list.

## Tests

`python3 local-commander/test_local_commander.py` — confinement,
no-shell execution, approval gating, token hygiene, queue persistence.
Wired into `scripts/verify.sh`.
