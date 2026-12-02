"""
External ACP (Agent Client Protocol) Host Client (`engine/agent/acp_client.py`).
Spawns configured server-side ACP CLIs (e.g. `gemini --experimental-acp`, `claude-code-acp`)
in a sandboxed working directory with `fs`/`terminal` denied and DatAI's `/mcp` server injected.
"""

import asyncio
import inspect
import json
import os
import shutil
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional

from engine.profiles import get_data_root, get_profiles_root


@contextmanager
def _acp_db_ctx() -> Iterator[sqlite3.Connection]:
    db_path = get_data_root() / "app.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=10.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS acp_connectors (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                command TEXT NOT NULL,
                args_json TEXT NOT NULL DEFAULT '[]'
            )
            """
        )
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def register_acp_connector(connector_id: str, name: str, command: str, args: List[str]) -> Dict[str, Any]:
    clean_id = "".join(c if c.isalnum() or c in "-_" else "_" for c in connector_id.strip().lower()).strip("_")
    if not clean_id:
        raise ValueError("Connector ID is required.")
    if not command.strip():
        raise ValueError("Command is required.")
    with _acp_db_ctx() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO acp_connectors (id, name, command, args_json) VALUES (?, ?, ?, ?)",
            (clean_id, name.strip() or clean_id, command.strip(), json.dumps(args)),
        )
    return {"id": f"acp:{clean_id}", "name": name.strip() or clean_id, "command": command.strip(), "args": args, "custom": True}


def delete_acp_connector(connector_id: str) -> bool:
    clean = connector_id.removeprefix("acp:")
    with _acp_db_ctx() as conn:
        res = conn.execute("DELETE FROM acp_connectors WHERE id = ?", (clean,))
        return (res.rowcount or 0) > 0


def list_available_acp_agents() -> List[Dict[str, Any]]:
    """Detects installed, env-configured, or DB-saved ACP-compatible CLI agents on the server."""
    if os.getenv("DATAI_ACP_ENABLED", "true").strip().lower() not in ("1", "true", "yes", "on"):
        return []

    agents: List[Dict[str, Any]] = []

    with _acp_db_ctx() as conn:
        rows = conn.execute("SELECT * FROM acp_connectors ORDER BY name ASC").fetchall()
        for r in rows:
            try:
                args = json.loads(r["args_json"] or "[]")
            except Exception:
                args = []
            agents.append({
                "id": f"acp:{r['id']}",
                "name": r["name"],
                "command": r["command"],
                "args": args,
                "custom": True,
            })

    custom_raw = os.getenv("DATAI_ACP_AGENTS_JSON", "").strip()
    if custom_raw:
        try:
            parsed = json.loads(custom_raw)
            if isinstance(parsed, list):
                for item in parsed:
                    if isinstance(item, dict) and item.get("id") and item.get("command"):
                        aid = f"acp:{item['id']}"
                        if not any(a["id"] == aid for a in agents):
                            agents.append({
                                "id": aid,
                                "name": str(item.get("name") or item["id"]),
                                "command": str(item["command"]),
                                "args": list(item.get("args") or []),
                            })
        except Exception:
            pass

    auto_specs = [
        ("acp:gemini", "Gemini ACP (Server CLI)", "gemini", ["--acp"]),
        ("acp:claude", "Claude ACP (Server CLI)", "claude-code-acp", []),
        ("acp:agy", "Antigravity ACP (Server CLI)", "agy", ["acp"]),
        ("acp:opencode", "OpenCode ACP (Server CLI)", "opencode", ["acp"]),
    ]
    for aid, name, cmd, args in auto_specs:
        if not any(a["id"] == aid for a in agents) and shutil.which(cmd):
            agents.append({"id": aid, "name": name, "command": cmd, "args": args})

    return agents


def _get_acp_agent_spec(provider_id: str) -> Optional[Dict[str, Any]]:
    for a in list_available_acp_agents():
        if a["id"] == provider_id:
            return a
    return None


async def run_acp_prompt(
    *,
    provider_id: str,
    prompt_text: str,
    profile_id: str,
    mcp_url: str,
    mcp_bearer_token: str,
    image_attachments: Optional[List[Dict[str, str]]] = None,
    timeout_seconds: float = 90.0,
    on_event: Optional[Callable[[Dict[str, Any]], Any]] = None,
) -> Dict[str, Any]:
    """Runs one prompt turn against a sandboxed external ACP CLI over stdio JSON-RPC 2.0."""
    spec = _get_acp_agent_spec(provider_id)
    if not spec:
        raise ValueError(f"ACP agent '{provider_id}' is not available on this server.")

    if profile_id and profile_id != "memory":
        work_dir = get_profiles_root() / profile_id / "agent_tmp"
    else:
        work_dir = Path.cwd() / "data" / "agent_tmp"
    work_dir.mkdir(parents=True, exist_ok=True)

    t0 = time.perf_counter()
    proc = await asyncio.create_subprocess_exec(
        spec["command"],
        *spec.get("args", []),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=str(work_dir),
    )

    next_id = 1
    chunks: List[str] = []
    tool_calls: List[Dict[str, Any]] = []

    async def emit_event(ev: Dict[str, Any]) -> None:
        if on_event is None:
            return
        try:
            res = on_event(ev)
            if inspect.isawaitable(res):
                await res
        except Exception:
            pass

    async def send_msg(obj: Dict[str, Any]) -> None:
        assert proc.stdin is not None
        line = (json.dumps(obj) + "\n").encode("utf-8")
        proc.stdin.write(line)
        await proc.stdin.drain()

    async def read_until_response(target_id: int) -> Dict[str, Any]:
        assert proc.stdout is not None
        while True:
            raw = await asyncio.wait_for(proc.stdout.readline(), timeout=timeout_seconds)
            if not raw:
                raise RuntimeError("ACP agent process closed stdout unexpectedly.")
            line = raw.decode("utf-8", errors="replace").strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except Exception:
                continue

            # Handle server->client permission requests: deny fs/terminal access
            if "method" in msg and "id" in msg and msg.get("id") != target_id:
                req_id = msg["id"]
                await send_msg({
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"outcome": {"outcome": "cancelled"}},
                })
                continue

            # Collect streamed session/update notifications
            if msg.get("method") == "session/update":
                upd = (msg.get("params") or {}).get("update") or {}
                u_type = upd.get("sessionUpdate")
                if u_type == "agent_thought_chunk":
                    c = upd.get("content") or {}
                    if c.get("type") == "text" and c.get("text"):
                        await emit_event({"type": "thought", "text": str(c["text"])})
                elif u_type == "agent_message_chunk":
                    c = upd.get("content") or {}
                    if c.get("type") == "text" and c.get("text"):
                        txt = str(c["text"])
                        chunks.append(txt)
                        await emit_event({"type": "delta", "text": txt})
                elif u_type in ("tool_call", "tool_call_update"):
                    title = str(upd.get("title") or upd.get("toolCallId") or "mcp_tool")
                    call_id = str(upd.get("toolCallId") or title)
                    status = str(upd.get("status") or "running")
                    raw_in = upd.get("rawInput")
                    detail = ""
                    if isinstance(raw_in, dict) and raw_in:
                        first_val = next(iter(raw_in.values()))
                        detail = str(first_val)[:120]
                    elif isinstance(raw_in, str) and raw_in:
                        detail = raw_in[:120]
                    await emit_event({
                        "type": "tool",
                        "id": call_id,
                        "tool": title,
                        "status": status,
                        "ok": (status == "completed") if status in ("completed", "failed") else None,
                        "detail": detail,
                    })
                    if status in ("completed", "failed"):
                        tool_calls.append({"tool": title, "ok": status == "completed"})
                continue

            if msg.get("id") == target_id:
                if "error" in msg:
                    raise RuntimeError(str(msg["error"]))
                return msg.get("result") or {}

    try:
        # 1. initialize (deny host fs & terminal capabilities)
        init_id = next_id
        next_id += 1
        await send_msg({
            "jsonrpc": "2.0",
            "id": init_id,
            "method": "initialize",
            "params": {
                "protocolVersion": 1,
                "clientCapabilities": {
                    "fs": {"readTextFile": False, "writeTextFile": False},
                    "terminal": False,
                },
                "clientInfo": {"name": "datai", "version": "1.4.0"},
            },
        })
        await read_until_response(init_id)

        # 2. session/new with DatAI /mcp injected
        sess_req_id = next_id
        next_id += 1
        await send_msg({
            "jsonrpc": "2.0",
            "id": sess_req_id,
            "method": "session/new",
            "params": {
                "cwd": str(work_dir),
                "mcpServers": [
                    {
                        "name": "datai",
                        "type": "http",
                        "url": mcp_url,
                        "headers": [{"name": "Authorization", "value": f"Bearer {mcp_bearer_token}"}],
                    }
                ],
            },
        })
        sess_res = await read_until_response(sess_req_id)
        acp_session_id = str(sess_res.get("sessionId") or "")

        # 3. session/prompt
        prompt_id = next_id
        next_id += 1
        prompt_blocks: List[Dict[str, Any]] = [{"type": "text", "text": prompt_text}]
        for img in image_attachments or []:
            if img.get("base64_data") and img.get("mime_type"):
                prompt_blocks.append({
                    "type": "image",
                    "data": img["base64_data"],
                    "mimeType": img["mime_type"],
                })
        await send_msg({
            "jsonrpc": "2.0",
            "id": prompt_id,
            "method": "session/prompt",
            "params": {
                "sessionId": acp_session_id,
                "prompt": prompt_blocks,
            },
        })
        prompt_res = await read_until_response(prompt_id)

        elapsed_ms = max(4, int((time.perf_counter() - t0) * 1000))
        insight_text = "".join(chunks).strip() or "ACP agent completed."
        usage = prompt_res.get("usage") or prompt_res.get("tokenUsage") or {}
        in_tok = int(usage.get("inputTokens") or usage.get("input_tokens") or usage.get("promptTokens") or 0)
        out_tok = int(usage.get("outputTokens") or usage.get("output_tokens") or usage.get("candidatesTokens") or 0)
        if in_tok == 0:
            in_tok = max(1, len(prompt_text) // 4)
        if out_tok == 0:
            out_tok = max(1, len(insight_text) // 4)

        return {
            "insight": insight_text,
            "sql": "",
            "tool_calls": tool_calls,
            "acp_session_id": acp_session_id,
            "latency": f"{elapsed_ms} ms",
            "latency_ms": elapsed_ms,
            "provider_used": spec["name"],
            "key_status": "valid",
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "data": [],
        }
    finally:
        if proc.returncode is None:
            proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), timeout=2.0)
            except Exception:
                proc.kill()
