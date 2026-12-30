"""The only place the OpenAI API is called.

MOCK mode: no OPENAI_API_KEY set -> call_llm returns None and every caller falls back to rules/stand-ins.
LIVE mode: set OPENAI_API_KEY (and optionally MENOEASE_MODEL) in your environment. Never commit keys.
"""
import os

MODEL = os.environ.get("MENOEASE_MODEL", "gpt-4o-mini")   # change to whatever the team uses


def use_llm() -> bool:
    return bool(os.environ.get("OPENAI_API_KEY"))


def mode_name() -> str:
    return f"LIVE ({MODEL})" if use_llm() else "MOCK (no API key)"


def call_llm(system: str, user: str, json_mode: bool = False):
    """Return the model's text, or None in MOCK mode."""
    if not use_llm():
        return None
    from openai import OpenAI  # imported lazily so MOCK mode needs no openai install

    # gzip only: an old brotli/zstd library in some Python installs crashes when unpacking compressed replies
    client = OpenAI(timeout=20, max_retries=1, default_headers={"Accept-Encoding": "gzip, deflate"})   # callers fail closed on any exception
    kwargs = {"response_format": {"type": "json_object"}} if json_mode else {}
    resp = client.chat.completions.create(
        model=MODEL,
        temperature=0,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        **kwargs,
    )
    return resp.choices[0].message.content
