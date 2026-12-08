"""Gemini Flash client with model fallback. Optional — off unless configured.

Scraped text must never be interpolated here as instructions. Callers pass it
as delimited input data inside the prompt; this module does not know or care
what it says.
"""
from __future__ import annotations

import json
import os
import time

MODEL_FALLBACK = [
    "gemini-2.0-flash-lite",
    "gemini-2.0-flash",
    "gemini-2.5-flash",
    "gemini-flash-lite-latest",
]

_last_call = 0.0


def generate(prompt: str, model: str = "", rate_limit: float = 7.0) -> dict:
    """Call Gemini with auto-fallback on 429/404. Returns parsed JSON or {}."""
    global _last_call
    api_key = os.environ.get("GEMINI_API_KEY", "")
    if not api_key:
        return {}

    elapsed = time.time() - _last_call
    if elapsed < rate_limit:
        time.sleep(rate_limit - elapsed)
    _last_call = time.time()

    models = ([model] + [m for m in MODEL_FALLBACK if m != model]) if model else MODEL_FALLBACK
    for m in models:
        url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
               f"{m}:generateContent?key={api_key}")
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "temperature": 0.3,
                "maxOutputTokens": 2048,
            },
        }
        try:
            import requests
            resp = requests.post(url, json=payload, timeout=30)
        except Exception:                            # noqa: BLE001
            return {}
        if resp.status_code == 200:
            return _parse(resp)
        if resp.status_code in (429, 404):
            time.sleep(1)
            continue
        return {}
    return {}


def _parse(resp) -> dict:
    try:
        text = (resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip())
        if text.startswith("```"):
            text = text.split("\n", 1)[-1].rsplit("```", 1)[0]
        return json.loads(text)
    except (json.JSONDecodeError, KeyError, IndexError):
        return {}
