"""The tool layer of the harness.

Two responsibilities:
  1. SCHEMAS: the JSON the model sees (OpenAI function-calling format).
  2. DISPATCH: turn a model tool_call into a real side effect, safely.

Every tool is sandboxed to a single workspace dir — the agent cannot read or
write outside it. A registry pattern keeps adding a tool to one place: define
the schema + the impl, and the loop picks it up.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path


def _safe_path(workspace: Path, rel: str) -> Path:
    """Resolve `rel` inside `workspace`, refusing escapes (.. , absolute)."""
    target = (workspace / rel).resolve()
    if workspace.resolve() not in target.parents and target != workspace.resolve():
        raise ValueError(f"path '{rel}' escapes the workspace sandbox")
    return target


# --- tool implementations -------------------------------------------------

_READ_CAP = 20000

def _read_file(workspace: Path, path: str) -> str:
    p = _safe_path(workspace, path)
    if not p.exists():
        return f"ERROR: {path} does not exist"
    text = p.read_text(encoding="utf-8", errors="replace")
    if len(text) > _READ_CAP:
        # Tell the model the truth: it is NOT seeing the whole file. A real
        # harness must surface truncation so the agent runs code over the full
        # file instead of silently reasoning on a partial read.
        return (text[:_READ_CAP] +
                f"\n[... truncated: file is {len(text)} chars; showing first {_READ_CAP}. "
                f"Process the whole file by running code, not by reading it here.]")
    return text


def _write_file(workspace: Path, path: str, content: str) -> str:
    p = _safe_path(workspace, path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return f"wrote {len(content)} bytes to {path}"


def _list_dir(workspace: Path, path: str = ".") -> str:
    p = _safe_path(workspace, path)
    if not p.exists():
        return f"ERROR: {path} does not exist"
    entries = sorted(os.listdir(p))
    return "\n".join(entries) if entries else "(empty)"


def _run_bash(workspace: Path, command: str) -> str:
    """Run a shell command with the workspace as cwd. Capped output + timeout."""
    try:
        proc = subprocess.run(
            command, shell=True, cwd=str(workspace),
            capture_output=True, text=True, timeout=30,
        )
    except subprocess.TimeoutExpired:
        return "ERROR: command timed out after 30s"
    out = (proc.stdout or "") + (proc.stderr or "")
    return f"exit={proc.returncode}\n{out[:8000]}"


# name -> (impl, schema). One place to register everything.
REGISTRY: dict[str, dict] = {
    "read_file": {
        "impl": _read_file,
        "schema": {
            "type": "function",
            "function": {
                "name": "read_file",
                "description": "Read a UTF-8 text file inside the workspace.",
                "parameters": {
                    "type": "object",
                    "properties": {"path": {"type": "string", "description": "path relative to workspace root"}},
                    "required": ["path"],
                },
            },
        },
    },
    "write_file": {
        "impl": _write_file,
        "schema": {
            "type": "function",
            "function": {
                "name": "write_file",
                "description": "Create or overwrite a text file inside the workspace.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "path relative to workspace root"},
                        "content": {"type": "string", "description": "full file contents"},
                    },
                    "required": ["path", "content"],
                },
            },
        },
    },
    "list_dir": {
        "impl": _list_dir,
        "schema": {
            "type": "function",
            "function": {
                "name": "list_dir",
                "description": "List entries in a workspace directory.",
                "parameters": {
                    "type": "object",
                    "properties": {"path": {"type": "string", "description": "dir relative to workspace (default '.')"}},
                },
            },
        },
    },
    "run_bash": {
        "impl": _run_bash,
        "schema": {
            "type": "function",
            "function": {
                "name": "run_bash",
                "description": "Run a shell command with the workspace as the working dir. Use this to run code and tests.",
                "parameters": {
                    "type": "object",
                    "properties": {"command": {"type": "string"}},
                    "required": ["command"],
                },
            },
        },
    },
}


def tool_schemas(allowed: list[str] | None = None) -> list[dict]:
    """Schemas the model is allowed to see. `allowed=None` exposes everything;
    pass a subset to ablate a tool out of the harness (e.g. drop `run_bash`)."""
    if allowed is None:
        return [t["schema"] for t in REGISTRY.values()]
    return [REGISTRY[n]["schema"] for n in allowed if n in REGISTRY]


def execute(name: str, args: dict, workspace: Path, allowed: list[str] | None = None) -> str:
    """Dispatch a single tool call. Errors become tool output, not crashes —
    the agent must be able to see and recover from its own mistakes."""
    if allowed is not None and name not in allowed:
        # The model tried a disabled tool. Tell it plainly so it can adapt
        # within the loop rather than silently crashing the run.
        return f"ERROR: tool '{name}' is disabled in this configuration"
    tool = REGISTRY.get(name)
    if tool is None:
        return f"ERROR: unknown tool '{name}'"
    try:
        return tool["impl"](workspace, **args)
    except TypeError as e:
        return f"ERROR: bad arguments for {name}: {e}"
    except Exception as e:  # noqa: BLE001 - surface to model, never crash the loop
        return f"ERROR: {name} failed: {e}"
