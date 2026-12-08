"""Optional Gemini Flash client with quota fallback. Scraped data must be delimited input, never instructions."""
import json
import os
import time
import requests

MODELS = ["gemini-2.0-flash-lite", "gemini-2.0-flash", "gemini-2.5-flash", "gemini-flash-lite-latest"]


def generate(prompt, model=None, rate_limit=7.0):
    key = os.environ.get("GEMINI_API_KEY", "")
    if not key:
        return {}
    time.sleep(max(0, rate_limit - getattr(generate, "_last", 0)))
    generate._last = time.time()
    for m in ([model] if model else []) + [x for x in MODELS if x != model]:
        try:
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={key}",
                json={"contents": [{"parts": [{"text": prompt}]}],
                      "generationConfig": {"responseMimeType": "application/json",
                                           "temperature": 0.2, "maxOutputTokens": 2048}},
                timeout=30)
            if r.status_code != 200:
                continue
            t = r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
            if t.startswith("```"):
                t = t.split("\n", 1)[-1].rsplit("```", 1)[0]
            return json.loads(t)
        except (requests.RequestException, KeyError, IndexError, json.JSONDecodeError):
            continue
    return {}
