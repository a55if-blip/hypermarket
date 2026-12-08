"""Title normalisation for the Mal.Div seller/price aggregator.

Marketplace titles are noisy: sellers append contact details, delivery
boasts and phone numbers. Before we can answer "who else sells this, and at
what price", we have to strip that noise and derive a stable product signature.

Design rule: when we cannot determine a field, we say so. We never guess a
price and we never invent a seller.
"""

from __future__ import annotations

import re

# Contact / marketing noise that never identifies a product.
NOISE_PATTERNS = [
    r"\bfree\s+delivery\b",
    r"\bfree\s+deliver\b",
    r"\bdelivery\s+available\b",
    r"\bcash\s+on\s+delivery\b",
    r"\bcod\b",
    r"\bviber\b",
    r"\bwhatsapp\b",
    r"\bcall\s+(us\s+)?(now|today)?\b",
    r"\bcontact\s+us\b",
    r"\binstallment(s)?\s+available\b",
    r"\bbrand\s+new\b",
    r"\bbrandnew\b",
    r"\boriginal\b",
    r"\bgenuine\b",
    r"\bin\s+stock\b",
    r"\bavailable\b",
    r"\bhot\s+deal\b",
    r"\bbest\s+price\b",
]

# Tokens that describe marketing, not the model.
STOPWORDS = {
    "the", "and", "with", "for", "from", "smart", "premium", "ultra", "pro",
    "max", "plus", "new", "latest", "series", "edition", "inch", "inches",
    "inch.", "led", "lcd", "oled", "qled", "uhd", "fhd", "hd", "4k", "8k",
    "bluetooth", "wireless", "wifi", "wi-fi", "audio", "sound", "speaker",
    "speakers", "tv", "television", "phone", "mobile", "laptop", "camera",
    "gimbal", "tripod", "case", "cover", "charger", "cable", "adapter",
    "black", "white", "brown", "leather", "silver", "grey", "gray", "blue",
    "red", "gold", "green", "pink",
}

ROMAN = {"ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x"}

# Product words that identify an Apple product rather than being a brand.
BRAND_ALIASES = {
    "macbook": "apple", "iphone": "apple", "ipad": "apple", "imac": "apple",
    "airpods": "apple", "mac": "apple", "macmini": "apple",
}

# Brands we recognise; anything else falls back to the first alpha token.
KNOWN_BRANDS = {
    "apple", "samsung", "sony", "lg", "tcl", "hisense", "panasonic", "philips",
    "jbl", "bose", "marshall", "anker", "eufy", "dji", "gopro", "canon",
    "nikon", "fujifilm", "fuji", "olympus", "garmin", "fitbit", "huawei",
    "xiaomi", "redmi", "oneplus", "oppo", "vivo", "realme", "nokia",
    "motorola", "lenovo", "hp", "dell", "asus", "acer", "msi", "razer",
    "logitech", "corsair", "sandisk", "kingston", "seagate", "wd", "toshiba",
    "beats", "sennheiser", "audio-technica", "shure", "rode", "elgato",
    "dyson", "philips", "braun", "tefal", "ninja", "instant", "bosch",
    "makita", "dewalt", "black+decker", "stanley", "hikvision", "dahua",
    "tp-link", "netgear", "ubiquiti", "amazon", "echo", "kindle", "google",
    "nest", "ring", "arlo", "insta360", "dji", "autel", "husqvarna",
}


def _is_noise_segment(seg: str) -> bool:
    """True when a pipe-separated segment is contact/marketing noise, not product."""
    if re.search(r"\d[\d\s\-]{5,}\d", seg):
        return True
    low = seg.lower()
    return any(k in low for k in (
        "free delivery", "viber", "whatsapp", "call ", "contact",
        "available", "installment", "best price", "cod",
    ))


def strip_noise(title: str) -> str:
    """Remove contact details, phone numbers and marketing filler."""
    t = title or ""
    for pat in NOISE_PATTERNS:
        t = re.sub(pat, " ", t, flags=re.IGNORECASE)
    # Maldives phone numbers only. A greedy digit-run pattern would eat a
    # model number sitting next to a phone ("Acton III 3 - 7771234" -> "Acton III").
    t = re.sub(r"\+?960[\s\-]?\d{7}", " ", t)
    t = re.sub(r"\b[79]\d{6}\b", " ", t)      # mobile
    t = re.sub(r"\b3\d{6}\b", " ", t)         # landline
    t = re.sub(r"\b\d{8,}\b", " ", t)          # long run
    # Pipe-separated segments: drop only the ones that are contact blobs.
    # "MARSHALL | EMBERTON-II" must keep the model; "| FREE DELIVERY | 7776828"
    # must not survive.
    if "|" in t:
        parts = [seg.strip() for seg in t.split("|")]
        keep = [seg for seg in parts if seg and not _is_noise_segment(seg)]
        t = " ".join(keep)
    t = re.sub(r"[^\w\s\-\.]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def tokenize(title: str) -> list[str]:
    # Split on whitespace AND hyphens so 'EMBERton-II' yields 'emberton','ii'
    # rather than one token that fails isalpha() and silently drops the model.
    return [w.lower() for w in re.split(r"[\s\-]+", strip_noise(title)) if w]


def extract_brand(title: str) -> str | None:
    toks = tokenize(title)
    for tok in toks[:4]:
        clean = tok.strip("-.")
        if clean in BRAND_ALIASES:
            return BRAND_ALIASES[clean]
        if clean in KNOWN_BRANDS:
            return clean
    # Fallback: first alpha token of 3+ chars.
    for tok in toks[:2]:
        clean = tok.strip("-.")
        if clean.isalpha() and len(clean) >= 3 and clean not in STOPWORDS:
            return clean
    return None


def model_tokens(title: str) -> list[str]:
    """Tokens that look like model identifiers: contain a digit, or are roman numerals."""
    out = []
    for tok in tokenize(title):
        clean = tok.strip("-.")
        if not clean:
            continue
        if any(ch.isdigit() for ch in clean):
            out.append(clean)
        elif clean in ROMAN:
            out.append(clean)
    return out


def signature(title: str) -> tuple[str, str]:
    """Return (brand, signature). Signature is stable across marketing noise.

    Signature = brand + sorted model tokens (digits / roman) + up to two
    significant product-name tokens.

    The name tokens matter: without them 'Marshall Acton III 3' and
    'Marshall Woburn III 3' both collapse to 'marshall::3|iii|4' and we would
    falsely tell a buyer that two different speakers are the same product at
    different prices. A false split is harmless; a false merge is a lie.

      'TCL QLED FHD-HDR10 ... SMART GOOGLE'  -> ('tcl', 'tcl::hdr10|dolby|multiple')
      'Marshall Acton III 3 ... Viber 7685535' -> ('marshall', 'marshall::3|iii|acton')
      'Marshall Woburn III 3 ...'              -> ('marshall', 'marshall::3|iii|woburn')
    """
    brand = extract_brand(title) or "unknown"
    toks = [t.strip("-.") for t in tokenize(title)]

    models = sorted({t for t in toks if t and (any(c.isdigit() for c in t) or t in ROMAN)})
    seen, names = set(), []
    for t in toks:  # first-occurrence order: model names usually lead the title
        if (t.isalpha() and len(t) >= 4 and t not in STOPWORDS
                and t != brand and t not in seen):
            seen.add(t)
            names.append(t)
        if len(names) == 2:
            break

    parts = models + names
    sig = f"{brand}::" + ("|".join(parts) if parts else "unknown")
    return brand, sig


def canonical_name(title: str) -> str:
    """A cleaned display name (noise removed, original casing of first tokens kept)."""
    cleaned = strip_noise(title)
    return cleaned[:80].strip() or (title or "")[:80]


def price_status(price: float | None) -> str:
    """Explicit state for price. Never fabricate a number."""
    if price is None:
        return "not_listed"
    if price <= 0:
        return "not_listed"
    return "listed"


def seller_status(name: str | None) -> str:
    """Explicit state for seller identity."""
    if not name or name.strip().lower() in {"not stated", "unknown", "n/a", ""}:
        return "not_stated"
    return "known"
