"""Go-live backup: timestamped sqlite backups of every service DB.

Uses the sqlite3 online-backup API (safe while services run). Copies land in
backups/<YYYYMMDD-HHMMSS>/<service>.db. Restore = stop service, replace the
.db file (and delete -wal/-shm), start. Run daily via cron/systemd timer;
keep ≥14 rotations off-box."""
import os
import sqlite3
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
SERVICES = {
    "hypermarket": os.path.join(HERE, "hyper.db"),
    "e2e_orders": os.path.join(HERE, "e2e.db"),
    "cargo_exchange": os.path.join(REPO, "cargo-exchange", "cargo.db"),
    "tracking": os.path.join(REPO, "tracking", "tracking.db"),
}


def backup_all(dest_root=None) -> dict:
    dest_root = dest_root or os.path.join(HERE, "backups", time.strftime("%Y%m%d-%H%M%S"))
    os.makedirs(dest_root, exist_ok=True)
    result = {}
    for name, path in SERVICES.items():
        if not os.path.exists(path):
            result[name] = "absent (skipped)"
            continue
        dst = os.path.join(dest_root, f"{name}.db")
        src = sqlite3.connect(path)
        out = sqlite3.connect(dst)
        try:
            src.backup(out)
            result[name] = dst
        finally:
            out.close(); src.close()
    return result


if __name__ == "__main__":
    for name, where in backup_all().items():
        print(f"{name}: {where}")
