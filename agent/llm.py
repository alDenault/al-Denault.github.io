"""The agent's only connection to OpenAI: plain completions and a tool-calling loop.

Every call is wrapped by the caller: if anything here raises, the app shows its template text or the
safe fallback instead (fail closed).
"""
import json

from . import config

_client = None


def client():
    global _client
    if _client is None:
        from openai import OpenAI          # imported lazily so mock mode needs no openai install
        # Ask for gzip only: some Python installs (e.g. conda base) ship an old brotli/zstd library that crashes
        # when the HTTP client unpacks a brotli- or zstd-compressed reply ("process() takes no keyword arguments").
        _client = OpenAI(timeout=30, max_retries=1, default_headers={"Accept-Encoding": "gzip, deflate"})
    return _client


def complete(system: str, user: str, json_mode: bool = False, temperature: float | None = None) -> str:
    kwargs = {"response_format": {"type": "json_object"}} if json_mode else {}
    resp = client().chat.completions.create(
        model=config.MODEL,
        temperature=config.TEMPERATURE if temperature is None else temperature,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        **kwargs)
    return resp.choices[0].message.content or ""


def run_tools(messages: list, tool_specs: list, call_tool, max_steps: int = config.MAX_TOOL_STEPS):
    """Tool-calling loop. `call_tool(name, args) -> dict` runs one tool.

    Returns (final_text, trace) where trace is a list of {"tool", "args", "result"} for every call made.
    The trace is what the grounding check compares the final text against.
    """
    trace = []
    for _ in range(max_steps):
        resp = client().chat.completions.create(model=config.MODEL, temperature=config.TEMPERATURE,
                                                messages=messages, tools=tool_specs, tool_choice="auto")
        msg = resp.choices[0].message
        if not msg.tool_calls:
            return (msg.content or "").strip(), trace
        messages.append({"role": "assistant", "content": msg.content or "",
                         "tool_calls": [{"id": tc.id, "type": "function",
                                         "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
                                        for tc in msg.tool_calls]})
        for tc in msg.tool_calls:
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {}
            try:
                result = call_tool(tc.function.name, args)
            except Exception as e:                      # a broken tool must not crash the chat
                result = {"error": f"{type(e).__name__}: {str(e)[:200]}"}
            trace.append({"tool": tc.function.name, "args": args, "result": result})
            messages.append({"role": "tool", "tool_call_id": tc.id, "content": json.dumps(result, default=str)[:12000]})
    # Out of steps: ask for a final answer without tools.
    resp = client().chat.completions.create(model=config.MODEL, temperature=config.TEMPERATURE, messages=messages + [
        {"role": "system", "content": "Stop calling tools. Answer now using only the tool results above."}])
    return (resp.choices[0].message.content or "").strip(), trace
