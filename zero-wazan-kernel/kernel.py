"""Zero Wazan / Zero Daraja Kernel for Mal.Div (ibay-com-mv).

Symbolic & structural architecture:
- Core Kernel (~38.2%) / Adaptive Aero Mesh (~61.8%) Golden Ratio split.
- 99-Feature Topology: 33 Defined (Vessel/Data) + 33 Undefined (Stateless Flow)
  + 11 Coherence (Entangled Bridges) + 22 Silent Void = 99.
- Lock-free ring buffer for low-latency public/authorized stream ingestion.
- Unified Maldives aggregator: local shops (aggregator.db), taxes (GST/duty),
  and sea-ferry/logistics routing (logistics-network), with zero fabricated prices.
"""

from __future__ import annotations

import math
import sqlite3
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

PHI = (1.0 + math.sqrt(5.0)) / 2.0
CORE_RATIO = round(1.0 / (PHI ** 2), 4)   # ~0.3820 (38.2%)
MESH_RATIO = round(1.0 / PHI, 4)          # ~0.6180 (61.8%)

DEFINED_COUNT = 33
UNDEFINED_COUNT = 33
COHERENCE_COUNT = 11
SILENT_VOID_COUNT = 22
TOTAL_FEATURES = DEFINED_COUNT + UNDEFINED_COUNT + COHERENCE_COUNT + SILENT_VOID_COUNT


@dataclass(frozen=True)
class TopologyAudit:
    defined: int = DEFINED_COUNT
    undefined: int = UNDEFINED_COUNT
    coherence: int = COHERENCE_COUNT
    silent_void: int = SILENT_VOID_COUNT
    total: int = TOTAL_FEATURES
    core_ratio: float = CORE_RATIO
    mesh_ratio: float = MESH_RATIO
    zero_locks: bool = True

    def is_valid(self) -> bool:
        return (
            self.defined + self.undefined + self.coherence + self.silent_void == 99
            and self.total == 99
            and abs((self.core_ratio + self.mesh_ratio) - 1.0) < 0.01
            and self.zero_locks
        )


@dataclass
class StreamEvent:
    """Stateless event scored by Intensity (I) and Variation (V)."""
    event_id: str
    chapter: str  # EARTH | FIRE | WIND | AIR
    source: str
    payload: Dict[str, Any]
    intensity: float   # 0.0 .. 1.0
    variation: float   # 0.0 .. 1.0
    validity: str = "Reporting"  # Reporting | Expectation | Law
    observed_at: float = field(default_factory=time.time)

    @property
    def resonance_score(self) -> float:
        """Golden-ratio weighted score: 0.618*I + 0.382*V."""
        i = max(0.0, min(1.0, self.intensity))
        v = max(0.0, min(1.0, self.variation))
        return round(MESH_RATIO * i + CORE_RATIO * v, 4)


class ZeroWazanRingBuffer:
    """Single-producer / multi-reader bounded ring buffer (zero mutex locks)."""

    def __init__(self, capacity: int = 256) -> None:
        if capacity < 1:
            raise ValueError("capacity must be >= 1")
        self.capacity = capacity
        self._buf: deque[StreamEvent] = deque(maxlen=capacity)
        self._seq = 0

    def push(self, event: StreamEvent) -> int:
        self._buf.append(event)
        self._seq += 1
        return self._seq

    def snapshot(self, limit: int = 50) -> List[StreamEvent]:
        items = list(self._buf)
        items.sort(key=lambda e: e.resonance_score, reverse=True)
        return items[:limit]

    @property
    def sequence(self) -> int:
        return self._seq


def open_vqram_readonly(db_path: Path) -> sqlite3.Connection:
    """Open SQLite in read-only mode for zero-copy OS page-cache reads."""
    if not db_path.exists():
        raise FileNotFoundError(f"Database not found: {db_path}")
    uri = f"file:{db_path.resolve()}?mode=ro&immutable=1"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def calculate_landed_quote(
    price_mvr: Optional[float],
    price_status: str,
    gst_rate: float = 0.08,
    duty_rate: float = 0.0,
    ferry_freight_mvr: float = 0.0,
) -> Dict[str, Any]:
    """Compute honest Maldives landed cost (item + tax/duty + sea-ferry freight).

    Never fabricates a price when price_status != 'listed' or price_mvr is None.
    """
    if price_status != "listed" or price_mvr is None:
        return {
            "price_status": "not_listed",
            "base_mvr": None,
            "gst_mvr": None,
            "duty_mvr": None,
            "ferry_freight_mvr": round(ferry_freight_mvr, 2),
            "landed_total_mvr": None,
            "note": "Price not listed by seller; freight shown separately.",
        }

    base = float(price_mvr)
    duty = round(base * max(0.0, duty_rate), 2)
    gst = round((base + duty) * max(0.0, gst_rate), 2)
    freight = round(max(0.0, ferry_freight_mvr), 2)
    total = round(base + duty + gst + freight, 2)

    return {
        "price_status": "listed",
        "base_mvr": round(base, 2),
        "gst_mvr": gst,
        "duty_mvr": duty,
        "ferry_freight_mvr": freight,
        "landed_total_mvr": total,
        "note": "Calculated from listed offer + configured tax/freight rates.",
    }


def query_aggregator_offers(
    db_path: Path,
    search: str = "",
    limit: int = 20,
) -> Tuple[Dict[str, int], List[Dict[str, Any]]]:
    """Read-only query of aggregator.db counts and matching offers."""
    conn = open_vqram_readonly(db_path)
    try:
        stats = {
            "sellers": conn.execute("SELECT COUNT(*) FROM sellers").fetchone()[0],
            "products": conn.execute("SELECT COUNT(*) FROM products").fetchone()[0],
            "offers": conn.execute("SELECT COUNT(*) FROM offers").fetchone()[0],
            "listed": conn.execute(
                "SELECT COUNT(*) FROM offers WHERE price_status='listed'"
            ).fetchone()[0],
            "not_listed": conn.execute(
                "SELECT COUNT(*) FROM offers WHERE price_status='not_listed'"
            ).fetchone()[0],
        }
        sql = """
            SELECT o.id, o.title_raw, o.price_mvr, o.price_status, o.condition,
                   o.island, o.source, o.url, o.observed_at,
                   s.name AS seller_name, s.status AS seller_status
            FROM offers o
            JOIN sellers s ON s.id = o.seller_id
            WHERE (? = '' OR lower(o.title_raw) LIKE ?)
            ORDER BY o.observed_at DESC
            LIMIT ?
        """
        pattern = f"%{search.lower().strip()}%"
        rows = conn.execute(sql, (search.strip(), pattern, limit)).fetchall()
        offers = [dict(r) for r in rows]
        return stats, offers
    finally:
        conn.close()
