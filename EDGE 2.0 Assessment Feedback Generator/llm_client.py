"""LLM client — Cursor Pro (SDK) preferred; optional Groq / Gemini / OpenRouter fallback.

Cursor Pro: set LLM_PROVIDER=cursor and CURSOR_API_KEY (from cursor.com/dashboard/api).
Uses Agent.prompt with tools=[] (text-only JSON, no file edits).

Groq: GROQ_API_KEY (+ optional GROQ_API_KEY_2 sticky failover).
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from openai import OpenAI

# Presets for OpenAI-compatible providers (not used when provider=cursor)
PROVIDERS = {
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "model": "openai/gpt-oss-120b",
        "max_tokens": 4000,
        "json_mode": True,
        "key_env": "GROQ_API_KEY",
        "fallback_key_envs": ("GROQ_API_KEY_2", "GROQ_API_KEY_FALLBACK"),
    },
    "claude": {
        # Anthropic Messages via OpenAI-compatible Chat Completions endpoint
        "base_url": "https://api.anthropic.com/v1/",
        "model": "claude-sonnet-4-5",
        "max_tokens": 4000,
        "json_mode": False,
        "key_env": "ANTHROPIC_API_KEY",
        "fallback_key_envs": ("CLAUDE_API_KEY",),
        "default_headers": {"anthropic-version": "2023-06-01"},
    },
    "openrouter": {
        "base_url": "https://openrouter.ai/api/v1",
        "model": "anthropic/claude-sonnet-4",
        "max_tokens": 4500,
        "json_mode": True,
        "key_env": "OPENROUTER_API_KEY",
        "fallback_key_envs": ("OPENAI_API_KEY",),
    },
    "openai": {
        "base_url": None,
        "model": "gpt-4o-mini",
        "max_tokens": 4000,
        "json_mode": True,
        "key_env": "OPENAI_API_KEY",
        "fallback_key_envs": (),
    },
}

# Once a Groq/etc key fails, stick to the next one for the rest of the process.
_active_key_index: int = 0


def _provider_name() -> str:
    return os.environ.get("LLM_PROVIDER", "cursor").strip().lower() or "cursor"


def _sanitize_api_key(raw: str) -> str:
    """Strip whitespace / wrapping quotes that often sneak in from secrets.toml paste."""
    key = (raw or "").strip()
    if len(key) >= 2 and key[0] == key[-1] and key[0] in ("'", '"'):
        key = key[1:-1].strip()
    return key


def _cursor_key_looks_invalid(key: str) -> str | None:
    """Return a human reason if the key is clearly unusable; else None."""
    if not key:
        return "CURSOR_API_KEY is empty."
    lowered = key.lower()
    if "your_key" in lowered or key in ("crsr_", "crsr_…", "crsr_..."):
        return "CURSOR_API_KEY looks like a placeholder, not a real secret."
    # Dashboard table shows masked values like crsr_…c413 — those always 401.
    if "…" in key or "..." in key:
        return (
            "CURSOR_API_KEY looks masked/truncated. Copy the full secret once "
            "from the create-key dialog at https://cursor.com/dashboard/api "
            "(the table only shows a masked value)."
        )
    if not key.startswith("crsr_"):
        return (
            "CURSOR_API_KEY should start with 'crsr_'. Create a User API Key at "
            "https://cursor.com/dashboard/api"
        )
    if len(key) < 20:
        return "CURSOR_API_KEY is too short — paste the full secret, not the masked table value."
    return None


def _collect_keys(preset: dict) -> list[str]:
    keys: list[str] = []
    seen: set[str] = set()

    def add(raw: str) -> None:
        for part in re.split(r"[,;\s]+", _sanitize_api_key(raw)):
            part = part.strip()
            if part and part not in seen:
                seen.add(part)
                keys.append(part)

    add(os.environ.get(preset["key_env"], ""))
    for env_name in preset.get("fallback_key_envs") or ():
        add(os.environ.get(env_name, ""))
    bulk_name = preset["key_env"].replace("_API_KEY", "_API_KEYS")
    if bulk_name != preset["key_env"]:
        add(os.environ.get(bulk_name, ""))
    add(os.environ.get("OPENAI_API_KEY", ""))
    return keys


def _resolve_config() -> dict:
    name = _provider_name()
    if name == "cursor":
        key = _sanitize_api_key(os.environ.get("CURSOR_API_KEY", ""))
        bad = _cursor_key_looks_invalid(key)
        if bad:
            raise ValueError(
                f"{bad} Create a new User API Key at https://cursor.com/dashboard/api, "
                "copy the full secret from the create dialog (shown once), then paste it "
                "in the app LLM settings or Streamlit Secrets as CURSOR_API_KEY."
            )
        model = (
            os.environ.get("CURSOR_MODEL", "").strip()
            or os.environ.get("OPENAI_MODEL", "").strip()
            or "composer-2.5"
        )
        return {
            "name": "cursor",
            "api_key": key,
            "model": model,
            "max_tokens": int(os.environ.get("OPENAI_MAX_TOKENS", "4000") or 4000),
            "json_mode": False,
        }

    preset = PROVIDERS.get(name, PROVIDERS["groq"]).copy()
    if os.environ.get("OPENAI_BASE_URL", "").strip():
        preset["base_url"] = os.environ["OPENAI_BASE_URL"].strip()
    if os.environ.get("OPENAI_MODEL", "").strip():
        preset["model"] = os.environ["OPENAI_MODEL"].strip()
    if os.environ.get("OPENAI_MAX_TOKENS", "").strip():
        preset["max_tokens"] = int(os.environ["OPENAI_MAX_TOKENS"])

    keys = _collect_keys(preset)
    if not keys:
        raise ValueError(
            "No LLM API key found. Set Cursor / Claude / OpenRouter / Groq key "
            "in the UI (or ANTHROPIC_API_KEY / OPENROUTER_API_KEY / GROQ_API_KEY / CURSOR_API_KEY)."
        )
    preset["api_keys"] = keys
    preset["api_key"] = keys[0]
    preset["name"] = name
    return preset


def get_model() -> str:
    return _resolve_config()["model"]


def _extract_json_object(text: str) -> str:
    """Pull the outermost {...} block from model output."""
    text = (text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        return text[start : end + 1]
    return text


def _repair_json_text(raw: str) -> str:
    """Best-effort fixes for common LLM JSON issues."""
    s = raw
    # Trailing commas before } or ]
    s = re.sub(r",\s*([}\]])", r"\1", s)
    # Smart quotes → plain
    s = s.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'")
    # Python-ish literals
    s = re.sub(r"\bNone\b", "null", s)
    s = re.sub(r"\bTrue\b", "true", s)
    s = re.sub(r"\bFalse\b", "false", s)
    return s


def _parse_json(text: str) -> dict:
    candidates = []
    stripped = (text or "").strip()
    candidates.append(stripped)
    extracted = _extract_json_object(stripped)
    if extracted not in candidates:
        candidates.append(extracted)
    repaired = _repair_json_text(extracted)
    if repaired not in candidates:
        candidates.append(repaired)

    last_err: Exception | None = None
    for cand in candidates:
        try:
            obj = json.loads(cand)
            if isinstance(obj, dict):
                return obj
            raise json.JSONDecodeError("Expected a JSON object", cand, 0)
        except json.JSONDecodeError as exc:
            last_err = exc
            continue

    # Last resort: truncate to last complete-looking string/array close then re-parse
    blob = _repair_json_text(extracted)
    for cut in range(len(blob), max(len(blob) - 800, 0), -1):
        piece = blob[:cut].rstrip()
        if not piece.endswith("}"):
            # close open braces/brackets roughly
            opens = piece.count("{") - piece.count("}")
            bracks = piece.count("[") - piece.count("]")
            piece = piece.rstrip(",") + ("]" * max(bracks, 0)) + ("}" * max(opens, 0))
        try:
            obj = json.loads(piece)
            if isinstance(obj, dict):
                print("[LLM] recovered truncated JSON via repair", flush=True)
                return obj
        except json.JSONDecodeError as exc:
            last_err = exc
            continue

    assert last_err is not None
    raise last_err


def _is_retryable_key_error(exc: BaseException) -> bool:
    msg = str(exc).lower()
    markers = (
        "401",
        "403",
        "429",
        "authentication",
        "unauthorized",
        "invalid api key",
        "invalid_api_key",
        "expired",
        "permission",
        "rate limit",
        "rate_limit",
        "quota",
        "insufficient_quota",
        "billing",
        "deactivated",
        "forbidden",
    )
    return any(m in msg for m in markers)


# Shared async Cursor bridge (sync Agent.prompt is broken on native Windows).
_cursor_loop: asyncio.AbstractEventLoop | None = None
_cursor_client: Any = None
_cursor_work_dir: str | None = None


def _windows_bridge_command() -> list[str] | None:
    """Launch node.exe + bridge.js directly (avoids .cmd orphan issues on Windows)."""
    try:
        from cursor_sdk._vendor import resolve_bridge_path

        bin_dir = Path(resolve_bridge_path()).resolve().parent
        node = bin_dir / "node.exe"
        script = bin_dir.parent / "dist" / "bin" / "cursor-sdk-bridge.js"
        if node.is_file() and script.is_file():
            return [str(node), str(script)]
    except Exception:
        return None
    return None


def _ensure_cursor_client():
    """Start one AsyncClient bridge for the whole process (Windows-safe path)."""
    global _cursor_loop, _cursor_client, _cursor_work_dir
    import asyncio

    try:
        from cursor_sdk.asyncio import AsyncClient
    except ImportError as exc:
        raise RuntimeError(
            "cursor-sdk is not installed. Add cursor-sdk to requirements and redeploy, "
            "or switch provider to Claude, OpenRouter, or Groq."
        ) from exc

    if _cursor_client is not None:
        return _cursor_client

    cfg = _resolve_config()
    work_dir = tempfile.mkdtemp(prefix="io_feedback_cursor_")
    _cursor_work_dir = work_dir
    command = _windows_bridge_command()

    async def _launch():
        kwargs: dict[str, Any] = {"workspace": work_dir, "timeout": 60}
        if command:
            kwargs["command"] = command
            print("[LLM] cursor bridge: launching node.exe directly", flush=True)
        else:
            print("[LLM] cursor bridge: using default launcher", flush=True)
        return await AsyncClient.launch_bridge(**kwargs)

    _cursor_loop = asyncio.new_event_loop()
    asyncio.set_event_loop(_cursor_loop)
    _cursor_client = _cursor_loop.run_until_complete(_launch())
    print(
        f"[LLM] cursor bridge ready (model={cfg['model']}, Pro / CURSOR_API_KEY)",
        flush=True,
    )
    return _cursor_client


def close_cursor_runtime() -> None:
    """Shut down the shared Cursor bridge (call at end of batch)."""
    global _cursor_loop, _cursor_client, _cursor_work_dir
    if _cursor_loop is None:
        return
    try:
        if _cursor_client is not None:
            _cursor_loop.run_until_complete(_cursor_client.__aexit__(None, None, None))
    except Exception as exc:  # noqa: BLE001
        print(f"[LLM] cursor bridge close warning: {exc}", flush=True)
    finally:
        try:
            _cursor_loop.close()
        except Exception:
            pass
        _cursor_loop = None
        _cursor_client = None
        _cursor_work_dir = None


def _chat_json_cursor(system: str, user: str) -> dict:
    """Use Cursor Pro via async Agent SDK (required on Windows).

    Sync Agent.prompt uses selectors.select() on pipes → WinError 10038 on
    native Windows. AsyncClient.launch_bridge avoids that path.
    See: https://forum.cursor.com/t/170001
    """
    import asyncio

    try:
        from cursor_sdk import AgentOptions, LocalAgentOptions
        from cursor_sdk.asyncio import AsyncAgent
    except ImportError as exc:
        raise RuntimeError(
            "cursor-sdk is not installed. Add cursor-sdk to requirements and redeploy, "
            "or switch provider to Claude, OpenRouter, or Groq."
        ) from exc

    cfg = _resolve_config()
    client = _ensure_cursor_client()
    work_dir = _cursor_work_dir or tempfile.mkdtemp(prefix="io_feedback_cursor_")

    prompt = (
        f"{system}\n\n"
        "Respond with a single valid JSON object only. No markdown fences, "
        "no commentary, no tool use, no file edits.\n\n"
        f"INPUT:\n{user}"
    )
    print(
        f"[LLM] provider=cursor model={cfg['model']} (async / Pro)",
        flush=True,
    )
    options_kwargs: dict = {
        "api_key": cfg["api_key"],
        "model": cfg["model"],
        "local": LocalAgentOptions(cwd=str(work_dir)),
    }
    try:
        options = AgentOptions(**options_kwargs, tools=[])
    except TypeError:
        options = AgentOptions(**options_kwargs)

    async def _run(p: str):
        return await AsyncAgent.prompt(p, options, client=client)

    assert _cursor_loop is not None
    try:
        result = _cursor_loop.run_until_complete(_run(prompt))
    except Exception as exc:  # noqa: BLE001
        msg = str(exc).lower()
        if "invalid user api key" in msg or "unauthenticated" in msg or "authentication" in msg:
            raise RuntimeError(
                "Cursor rejected the API key (Invalid User API Key). "
                "Create a new User API Key at https://cursor.com/dashboard/api, "
                "copy the FULL secret from the create dialog (not the masked table value), "
                "and paste it into LLM settings or Streamlit Secrets as CURSOR_API_KEY. "
                "Or switch provider to Claude / OpenRouter / Groq."
            ) from exc
        raise
    text = getattr(result, "result", None) or ""
    status = getattr(result, "status", None)
    if status and str(status) not in ("finished", "FINISHED", "RunStatus.finished"):
        print(f"[LLM] cursor run status={status}", flush=True)
    if not text:
        raise RuntimeError(f"Cursor agent returned empty result (status={status})")
    try:
        return _parse_json(text)
    except json.JSONDecodeError as first_err:
        print(f"[LLM] JSON parse failed ({first_err}); retrying once…", flush=True)
        repair_prompt = (
            "Fix the following into ONE valid JSON object only. "
            "Keep the same keys/meaning. No markdown, no commentary.\n\n"
            f"{_extract_json_object(text)[:12000]}"
        )
        result2 = _cursor_loop.run_until_complete(_run(repair_prompt))
        text2 = getattr(result2, "result", None) or ""
        if not text2:
            raise first_err
        return _parse_json(text2)


def _chat_json_openai_compat(system: str, user: str, temperature: float) -> dict:
    global _active_key_index
    cfg = _resolve_config()
    keys = cfg.get("api_keys") or [cfg["api_key"]]
    if _active_key_index >= len(keys):
        _active_key_index = len(keys) - 1

    system_msg = system
    if not cfg.get("json_mode"):
        system_msg = system + "\n\nRespond with a single valid JSON object only. No markdown."

    kwargs = {
        "model": cfg["model"],
        "temperature": temperature,
        "max_tokens": cfg["max_tokens"],
        "messages": [
            {"role": "system", "content": system_msg},
            {"role": "user", "content": user},
        ],
    }
    if cfg.get("json_mode"):
        kwargs["response_format"] = {"type": "json_object"}

    last_err: BaseException | None = None
    idx = _active_key_index
    while idx < len(keys):
        key = keys[idx]
        label = f"key#{idx + 1}" if len(keys) > 1 else "key"
        print(
            f"[LLM] provider={cfg['name']} model={cfg['model']} {label}",
            flush=True,
        )
        client_kwargs: dict[str, Any] = {
            "api_key": key,
            "base_url": cfg.get("base_url") or None,
        }
        if cfg.get("default_headers"):
            client_kwargs["default_headers"] = cfg["default_headers"]
        client = OpenAI(**client_kwargs)
        try:
            resp = client.chat.completions.create(**kwargs)
            _active_key_index = idx
            return _parse_json(resp.choices[0].message.content or "{}")
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            if idx + 1 < len(keys) and _is_retryable_key_error(exc):
                print(
                    f"[LLM] {label} failed ({exc}); switching to key#{idx + 2} "
                    f"for the rest of this run...",
                    flush=True,
                )
                idx += 1
                _active_key_index = idx
                continue
            raise

    assert last_err is not None
    raise last_err


def reset_key_rotation() -> None:
    global _active_key_index
    _active_key_index = 0
    # Fresh Cursor bridge for each batch run
    close_cursor_runtime()


def chat_json(system: str, user: str, temperature: float = 0.3) -> dict:
    if _provider_name() == "cursor":
        return _chat_json_cursor(system, user)
    return _chat_json_openai_compat(system, user, temperature)
