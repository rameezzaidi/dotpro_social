"""Optional LLM provider. Free tiers pehle: GROQ_API_KEY ya GEMINI_API_KEY. Koi key na ho to built-in templates chalte hain."""
import json
import os
import urllib.request

UA = "ProNet/1.0"


def _post(url, payload, headers):
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={"content-type": "application/json", "User-Agent": UA, **headers})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode())


def _groq(system, prompt, max_tokens):
    data = _post("https://api.groq.com/openai/v1/chat/completions", {
        "model": os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile"), "max_tokens": max_tokens, "temperature": 0.6,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
    }, {"Authorization": "Bearer " + os.environ["GROQ_API_KEY"]})
    return data["choices"][0]["message"]["content"]


def _gemini(system, prompt, max_tokens):
    model = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
    data = _post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"maxOutputTokens": max_tokens, "temperature": 0.6},
    }, {"x-goog-api-key": os.environ["GEMINI_API_KEY"]})
    return "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])


def _anthropic(system, prompt, max_tokens):
    data = _post("https://api.anthropic.com/v1/messages", {
        "model": os.environ.get("AI_MODEL", "claude-sonnet-5-5"), "max_tokens": max_tokens, "system": system,
        "messages": [{"role": "user", "content": prompt}],
    }, {"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01"})
    return "".join(b.get("text", "") for b in data.get("content", []))


PROVIDERS = [("GROQ_API_KEY", _groq), ("GEMINI_API_KEY", _gemini), ("ANTHROPIC_API_KEY", _anthropic)]


def api_enabled():
    return any(os.environ.get(k) for k, _f in PROVIDERS)


def complete(system, prompt, max_tokens=900):
    for key, fn in PROVIDERS:
        if not os.environ.get(key):
            continue
        try:
            out = (fn(system, prompt, max_tokens) or "").strip()
            if out:
                return out
        except Exception:
            continue  # agla provider ya built-in fallback
    return None
