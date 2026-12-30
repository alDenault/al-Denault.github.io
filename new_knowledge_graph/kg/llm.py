"""OpenAI calls for the pipeline, cached on disk by request hash so reruns are free and resumable."""
import hashlib
import json
import time

from . import config

_client = None


def client():
    global _client
    if _client is None:
        from openai import OpenAI
        _client = OpenAI(timeout=90, max_retries=3, default_headers={"Accept-Encoding": "gzip, deflate"})
    return _client


def json_call(system: str, user: str, cache_ns: str, model: str | None = None) -> dict:
    model = model or config.MODEL
    key = hashlib.sha256(json.dumps([model, system, user]).encode()).hexdigest()[:24]
    path = config.CACHE_DIR / "llm" / cache_ns / f"{key}.json"
    if path.exists():
        return json.loads(path.read_text())
    path.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(4):
        try:
            resp = client().chat.completions.create(
                model=model, temperature=0, response_format={"type": "json_object"},
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
            out = json.loads(resp.choices[0].message.content or "{}")
            path.write_text(json.dumps(out, indent=1))
            return out
        except json.JSONDecodeError:
            if attempt == 3:
                return {}
        except Exception as e:                       # rate limits / network: back off and retry
            if attempt == 3:
                raise
            time.sleep(3 * (attempt + 1))
            print(f"    retrying after {type(e).__name__}")
    return {}
