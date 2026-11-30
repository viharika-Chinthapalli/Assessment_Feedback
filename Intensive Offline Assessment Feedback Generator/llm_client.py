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
    "gemini": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "model": "gemini-2.0-flash",
        "max_tokens": 4000,
        "json_mode": False,
        "key_env": "GEMINI_API_KEY",
        "fallback_key_envs": ("GEMINI_API_KEY_2",),
    },
    "openrouter": {
        "base_url": "https://openrouter.ai/api/v1",
        "model": "openai/gpt-4o-mini",
        "max_tokens": 4500,
        "json_mode": True,
        "key_env": "OPENAI_API_KEY",
        "fallback_key_envs": (),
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


def _collect_keys(preset: dict) -> list[str]:
    keys: list[str] = []
    seen: set[str] = set()

    def add(raw: str) -> None:
        for part in re.split(r"[,;\s]+", (raw or "").strip()):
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
        key = os.environ.get("CURSOR_API_KEY", "").strip()
        if not key:
            raise ValueError(
                "CURSOR_API_KEY is required when LLM_PROVIDER=cursor. "
                "Create one at https://cursor.com/dashboard/api"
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
            "No LLM API key found. Prefer LLM_PROVIDER=cursor + CURSOR_API_KEY, "
            "or set GROQ_API_KEY / GEMINI_API_KEY."
        )
    preset["api_keys"] = keys
    preset["api_key"] = keys[0]
    preset["name"] = name
    return preset


def get_model() -> str:
    return _resolve_config()["model"]


def _parse_json(text: str) -> dict:
    text = (text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            return json.loads(match.group(0))
        raise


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

    from cursor_sdk.asyncio import AsyncClient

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

    from cursor_sdk import AgentOptions, LocalAgentOptions
    from cursor_sdk.asyncio import AsyncAgent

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

    async def _run():
        return await AsyncAgent.prompt(prompt, options, client=client)

    assert _cursor_loop is not None
    result = _cursor_loop.run_until_complete(_run())
    text = getattr(result, "result", None) or ""
    status = getattr(result, "status", None)
    if status and str(status) not in ("finished", "FINISHED", "RunStatus.finished"):
        print(f"[LLM] cursor run status={status}", flush=True)
    if not text:
        raise RuntimeError(f"Cursor agent returned empty result (status={status})")
    return _parse_json(text)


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
        client = OpenAI(api_key=key, base_url=cfg.get("base_url") or None)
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
