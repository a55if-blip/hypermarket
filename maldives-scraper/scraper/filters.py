"""Rule-based pre-filter. Runs before any AI call, so it is cheap.

Configured entirely from config.yaml — no hardcoded keywords.
"""
from __future__ import annotations


def is_relevant(text: str, cfg: dict) -> bool:
    t = (text or "").lower()
    for kw in cfg.get("blocked_keywords", []):
        if kw and kw.lower() in t:
            return False
    required = cfg.get("required_keywords", [])
    if not required:
        return True
    return any(kw.lower() in t for kw in required if kw)


def apply(items: list[dict], cfg: dict) -> list[dict]:
    if not cfg:
        return items
    out = []
    for it in items:
        blob = " ".join(str(it.get(k, "")) for k in ("name", "brand", "category"))
        if is_relevant(blob, cfg):
            out.append(it)
    return out
