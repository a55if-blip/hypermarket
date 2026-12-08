"""Exception taxonomy, severity, SLA and escalation.

Escalation follows the demand-planning protocol: Level 1 planner ->
Level 2 manager (24h) -> Level 3 director (48h) -> Level 4 VP (72h).
Severity sets the clock, not the other way round.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

# type -> (default severity, description)
EXCEPTION_TYPES: dict[str, tuple[str, str]] = {
    "STOCKOUT_RISK":     ("S1", "Projected stockout before next replenishment"),
    "FERRY_CANCELLED":   ("S1", "Scheduled sailing cancelled"),
    "LOST":              ("S1", "No custody scan within expected window"),
    "PHANTOM_INVENTORY": ("S1", "System on-hand disagrees with physical count"),
    "DELAY":             ("S2", "Behind scheduled arrival"),
    "WEATHER_HOLD":      ("S2", "Held for sea state / weather"),
    "DAMAGE":            ("S2", "Cargo damage reported at handoff"),
    "CUSTOMS_HOLD":      ("S2", "Held at customs / port clearance"),
    "VENDOR_LATE":       ("S2", "Vendor lead time exceeded commitment"),
    "ADDRESS_FAILURE":   ("S3", "Cannot deliver to stated address"),
    "REFUSED":           ("S3", "Recipient refused the parcel"),
    "EXCESS_INVENTORY":  ("S3", "Weeks of supply above threshold"),
}
VALID_TYPES = set(EXCEPTION_TYPES)

# severity -> (ack hours, resolve hours, level raised at)
SEVERITY_SLA: dict[str, dict] = {
    "S1": {"ack_hours": 4,  "resolve_hours": 24, "level": 2},
    "S2": {"ack_hours": 8,  "resolve_hours": 48, "level": 1},
    "S3": {"ack_hours": 24, "resolve_hours": 96, "level": 1},
    "S4": {"ack_hours": 48, "resolve_hours": 168, "level": 1},
}
VALID_SEVERITIES = set(SEVERITY_SLA)

# level -> (name, hours to respond once escalated)
ESCALATION_CHAIN: dict[int, dict] = {
    1: {"role": "Demand Planner",     "respond_hours": 0},
    2: {"role": "Planning Manager",   "respond_hours": 24},
    3: {"role": "Director, Supply Chain Planning", "respond_hours": 48},
    4: {"role": "VP Supply Chain",    "respond_hours": 72},
}
MAX_LEVEL = 4

# (severity, is_a_item) -> level. A-Item stockouts jump a level.
def raise_level(severity: str, is_a_item: bool) -> int:
    lvl = SEVERITY_SLA[severity]["level"]
    if is_a_item and severity == "S1":
        lvl = min(lvl + 1, MAX_LEVEL)
    return lvl

# --- automatic escalation triggers --------------------------------------- #
# Ported from the demand-planning escalation table. Each returns a severity
# when the condition holds, so callers can raise without re-deriving it.

def trigger_stockout_risk(days_to_stockout: int, is_a_item: bool) -> str | None:
    """A-item projected to stock out within 7 days -> alert within 4 hours."""
    if is_a_item and days_to_stockout <= 7:
        return "S1"
    return None


def trigger_lead_time_increase(old_days: int, new_days: int) -> str | None:
    """Vendor confirms lead time up >25% -> recalculate all open POs in 1 day."""
    if old_days <= 0:
        return None
    return "S2" if (new_days - old_days) / old_days > 0.25 else None


def trigger_excess(weeks_of_supply: float) -> str | None:
    """>26 weeks supply on an A/B item -> markdown recommendation in 1 week."""
    return "S3" if weeks_of_supply > 26 else None


def trigger_phantom(system_on_hand: float, physical_count: float) -> str | None:
    """System says stock, count says otherwise -> any stockout here is suspect."""
    if physical_count < system_on_hand * 0.5:
        return "S1"
    return None


def trigger_no_custody_scan(hours_since_last: int, expected_window_hours: int) -> str | None:
    """No scan inside the expected window -> parcel possibly lost."""
    return "S1" if hours_since_last > expected_window_hours else None


def ack_due(raised_at: datetime, severity: str) -> datetime:
    return raised_at + timedelta(hours=SEVERITY_SLA[severity]["ack_hours"])


def resolve_due(raised_at: datetime, severity: str) -> datetime:
    return raised_at + timedelta(hours=SEVERITY_SLA[severity]["resolve_hours"])


def is_breached(due_at: datetime, now: datetime | None = None) -> bool:
    return (now or datetime.now(timezone.utc)) > due_at
