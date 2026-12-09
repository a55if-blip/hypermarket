"""Permits & inspections required at loading/unloading, by cargo nature.

Encoded from official public sources (fetched 2026-12-09):
- Maldives Customs restricted-items table (permitting authority per category)
- MFDA standards on health.gov.mv (transport/handling/storage of food; good import practice)
- MIRA GST Lookup (public TIN validation; filings stay in MIRAconnect — never touched here)

Rule: a cargo's compliance list is *derived* from its goods_class + handling flags,
shown before booking approval, so the broker knows exactly which authority must be
presented at the jetty/port/customs point. This module never looks up a person:
taxi/heavy-vehicle/inspection capacity is engaged through public office/company
channels recorded in data/registry_sources.json.
"""
from __future__ import annotations

# goods_class -> (authority, what, when)
_BY_CLASS = {
    "perishable": [
        ("MFDA (Maldives Food and Drug Authority)", "Commercial food/medicine: prior permit; transport, handling & storage must meet MFDA Standard (health.gov.mv, 2022)", "before_loading"),
        ("Port Health", "Live fish / frozen meat: port-health clearance", "at_port"),
        ("MFDA border food control", "Border food-control presentation at import (role channel: border.foodcontrol@health.gov.mv)", "at_unload"),
    ],
    "hazardous": [
        ("MNDF / Ministry of Defense and National Security", "Chemicals, acids, poisons, toxics: prior permit", "before_loading"),
        ("Maldives Customs", "Restricted-item declaration; prohibited items refused (Import Prohibition Act 4/1975 classes)", "at_port"),
    ],
    "vehicle": [
        ("Ministry of Transport", "Vehicle import/registration permit", "before_loading"),
        ("Maldives Customs", "Import declaration", "at_port"),
    ],
    "other": [
        ("Maldives Customs", "Import declaration where applicable (commercial importers need an Economic Development permit)", "at_port"),
    ],
}

_FLAG_RULES = [
    ("reefer", ("MFDA (Maldives Food and Drug Authority)", "Cold-chain integrity per MFDA transport/handling/storage standard; temperature log presented at handover", "at_handover")),
    ("is_import", ("Maldives Customs", "Customs declaration lodged before discharge", "at_port")),
    ("gst_counterparty", ("MIRA (GST Lookup)", "Validate counterparty TIN/GST status at mira.gov.mv/Pages/View/gstlookup — status only; returns stay confidential in MIRAconnect", "before_agreement")),
    ("radio_equipment", ("CAM (Communications Authority)", "Radio/telecom equipment >100 mW: CAM inspection/approval", "before_loading")),
    ("plants_or_live_animals", ("Ministry of Fisheries & Agriculture", "Phytosanitary/sanitary certificate + inspection/approval", "before_loading")),
    ("heavy_lift", ("Port / jetty operator (MPL where applicable)", "Crane/dock plan agreed with port or vessel (e.g. FATHOLHU crane) before loading", "before_loading")),
]


def required_permits(goods_class: str, handling: dict | None = None) -> list[dict]:
    handling = handling or {}
    out = []
    seen = set()
    for authority, what, when in _BY_CLASS.get(goods_class, _BY_CLASS["other"]):
        key = (authority, when)
        if key not in seen:
            seen.add(key)
            out.append({"authority": authority, "requirement": what, "when": when})
    for flag, rule in _FLAG_RULES:
        if handling.get(flag):
            authority, what, when = rule
            if (authority, when) not in seen:
                seen.add((authority, when))
                out.append({"authority": authority, "requirement": what, "when": when})
    # deterministic order: before_loading -> before_agreement -> at_port -> at_handover -> at_unload
    rank = {"before_loading": 0, "before_agreement": 1, "at_port": 2, "at_handover": 3, "at_unload": 4}
    return sorted(out, key=lambda r: rank.get(r["when"], 9))


def gst_lookup_hint() -> dict:
    return {
        "service": "MIRA GST Lookup (public, by TIN)",
        "url": "https://www.mira.gov.mv/Pages/View/gstlookup",
        "note": "Validates registration status for a TIN the counterparty presents. GST returns/filings are confidential (MIRAconnect login) and are never accessed by this system.",
    }
