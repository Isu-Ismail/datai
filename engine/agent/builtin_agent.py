"""
Built-In Bounded Multi-Step Tool-Calling Agent (`engine/agent/builtin_agent.py`).
Uses the user's saved AI key (Gemini / Groq) and dispatches directly to DatAI's MCP tools.
"""

import json
import os
import time
from typing import Any, Callable, Dict, List, Optional

from engine.config.ai_client import generate_sql_and_insight
from engine.duckdb.executor import execute_query
from engine.duckdb.session import duckdb_session
from engine.mcp.router import handle_mcp_jsonrpc
from engine.mcp.tools_schema import MCP_TOOLS
from engine.rehydrator import rehydrate_sql

READ_AND_DASHBOARD_TOOLS = {
    "get_table_schema",
    "execute_duckdb_sql",
    "push_dashboard_update",
    "create_dashboard",
    "switch_dashboard",
    "list_dashboards",
    "list_scratchpads",
    "switch_scratchpad",
    "get_dashboard_components",
}

WRITE_DATA_TOOLS = {
    "clean_table_with_sql",
    "materialize_table",
    "deduplicate_table",
}


def get_allowed_tool_names(can_edit: bool) -> set[str]:
    if can_edit:
        return READ_AND_DASHBOARD_TOOLS | WRITE_DATA_TOOLS
    return set(READ_AND_DASHBOARD_TOOLS)


def _execute_mcp_tool(
    tool_name: str,
    tool_args: Dict[str, Any],
    state_obj: Any,
    auth_ctx: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    prev_ctx = getattr(state_obj, "mcp_auth_context", None)
    state_obj.mcp_auth_context = auth_ctx
    try:
        rpc_resp = handle_mcp_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": "builtin-agent",
                "method": "tools/call",
                "params": {"name": tool_name, "arguments": tool_args},
            },
            state_obj,
        )
        content = (rpc_resp or {}).get("result", {}).get("content", [])
        text = content[0].get("text", "{}") if content else "{}"
        try:
            return json.loads(text)
        except Exception:
            return {"raw": text}
    finally:
        state_obj.mcp_auth_context = prev_ctx


def _sanitize_gemini_schema(schema: Dict[str, Any]) -> Dict[str, Any]:
    """Keep JSON schema fields compatible with google-genai FunctionDeclaration."""
    props = schema.get("properties") or {}
    clean_props: Dict[str, Any] = {}
    for k, v in props.items():
        if isinstance(v, dict):
            t = v.get("type", "string")
            clean_props[k] = {
                "type": t.upper() if isinstance(t, str) else "STRING",
                "description": str(v.get("description") or k)[:200],
            }
    out: Dict[str, Any] = {"type": "OBJECT", "properties": clean_props}
    if schema.get("required"):
        out["required"] = [r for r in schema["required"] if r in clean_props]
    return out


def _build_agent_system_prompt(schema_context: str, summary: str, can_edit: bool) -> str:
    perm_note = (
        "You have read, dashboard, and data-cleaning tool access."
        if can_edit
        else "You have READ-ONLY + dashboard access (you MUST NOT modify table data)."
    )
    parts = [
        "You are datai AI Analyst, an agentic DuckDB & BI engineer.",
        perm_note,
        "Always inspect or use the exact table names in Dataset Context below. If a SQL query fails, fix the SQL and retry.",
        'At the very end of your final reply, include 2-3 short follow-up prompts inside <suggestions>["Prompt 1", "Prompt 2"]</suggestions>.',
        f"Dataset Context:\n{schema_context}",
    ]
    if summary:
        parts.append(f"Earlier Conversation Summary:\n{summary}")
    return "\n\n".join(parts)


def run_builtin_agent(
    *,
    question: str,
    provider: str,
    api_key: Optional[str],
    model_name: Optional[str],
    schema_context: str,
    summary: str,
    recent_messages: List[Dict[str, Any]],
    state_obj: Any,
    can_edit: bool,
    auth_ctx: Optional[Dict[str, Any]],
    image_attachments: Optional[List[Dict[str, str]]] = None,
    max_steps: int = 6,
    on_event: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> Dict[str, Any]:
    """Runs bounded multi-step tool loop (Gemini/Groq) or falls back cleanly to single-turn SQL/insight."""
    def _emit(ev: Dict[str, Any]) -> None:
        if on_event is not None:
            try:
                on_event(ev)
            except Exception:
                pass
    t0 = time.perf_counter()
    prov = (provider or "gemini").strip().lower()
    allowed_names = get_allowed_tool_names(can_edit)
    tool_trace: List[Dict[str, Any]] = []
    last_sql = ""
    last_rows: List[Dict[str, Any]] = []
    total_in = 0
    total_out = 0

    if prov == "gemini" and api_key:
        try:
            from google import genai
            from google.genai import types

            resolved_model = (model_name or "").strip() or os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
            client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
            decls = []
            for t in MCP_TOOLS:
                if t["name"] in allowed_names:
                    decls.append(
                        types.FunctionDeclaration(
                            name=t["name"],
                            description=t.get("description", "")[:300],
                            parameters=_sanitize_gemini_schema(t.get("inputSchema") or {}),
                        )
                    )
            sys_prompt = _build_agent_system_prompt(schema_context, summary, can_edit)
            contents: List[Any] = []
            for m in recent_messages:
                role = "user" if m.get("role") == "user" else "model"
                contents.append(types.Content(role=role, parts=[types.Part.from_text(text=str(m.get("content") or ""))]))
            user_parts: List[Any] = [types.Part.from_text(text=question)]
            if image_attachments:
                import base64 as _b64
                for img in image_attachments:
                    if img.get("base64_data") and img.get("mime_type"):
                        user_parts.append(
                            types.Part.from_bytes(
                                data=_b64.b64decode(img["base64_data"]),
                                mime_type=img["mime_type"],
                            )
                        )
            contents.append(types.Content(role="user", parts=user_parts))

            cfg = types.GenerateContentConfig(
                system_instruction=sys_prompt,
                tools=[types.Tool(function_declarations=decls)],
                temperature=0.2,
            )

            final_text = ""
            for step_idx in range(max_steps):
                _emit({"type": "thought", "text": f"Step {step_idx + 1}: querying {resolved_model}...\n"})
                resp = client.models.generate_content(model=resolved_model, contents=contents, config=cfg)
                usage = getattr(resp, "usage_metadata", None)
                if usage:
                    total_in += int(getattr(usage, "prompt_token_count", 0) or 0)
                    total_out += int(getattr(usage, "candidates_token_count", 0) or 0)

                cand = resp.candidates[0] if resp.candidates else None
                if not cand or not cand.content:
                    break
                contents.append(cand.content)
                for p in (cand.content.parts or []):
                    if getattr(p, "thought", False) and getattr(p, "text", None):
                        _emit({"type": "thought", "text": str(p.text) + "\n"})
                fn_calls = [p.function_call for p in (cand.content.parts or []) if getattr(p, "function_call", None)]
                if not fn_calls:
                    final_text = resp.text or ""
                    if final_text:
                        _emit({"type": "delta", "text": final_text})
                    break

                fn_resp_parts = []
                for idx, fc in enumerate(fn_calls):
                    t_name = str(fc.name)
                    t_args = dict(fc.args or {})
                    call_id = f"{step_idx}-{idx}-{t_name}"
                    detail = str(t_args.get("sql") or t_args.get("table_name") or next(iter(t_args.values()), ""))[:120]
                    _emit({
                        "type": "tool",
                        "id": call_id,
                        "tool": t_name,
                        "status": "running",
                        "detail": detail,
                    })
                    if t_name not in allowed_names:
                        res = {"error": f"Tool '{t_name}' is not permitted for your role."}
                    else:
                        res = _execute_mcp_tool(t_name, t_args, state_obj, auth_ctx)
                        if t_name == "execute_duckdb_sql" and isinstance(t_args.get("sql"), str):
                            last_sql = t_args["sql"]
                            if isinstance(res.get("rows"), list):
                                last_rows = res["rows"][:10]
                    ok = "error" not in res
                    _emit({
                        "type": "tool",
                        "id": call_id,
                        "tool": t_name,
                        "status": "completed" if ok else "failed",
                        "ok": ok,
                        "detail": detail,
                    })
                    tool_trace.append({"tool": t_name, "ok": ok})
                    fn_resp_parts.append(
                        types.Part.from_function_response(name=t_name, response={"result": res})
                    )
                contents.append(types.Content(role="user", parts=fn_resp_parts))

            elapsed_ms = max(4, int((time.perf_counter() - t0) * 1000))
            return {
                "insight": final_text.strip() or "Completed analysis.",
                "sql": last_sql,
                "tool_calls": tool_trace,
                "latency": f"{elapsed_ms} ms",
                "latency_ms": elapsed_ms,
                "provider_used": f"Google Gemini Agent ({resolved_model})",
                "key_status": "valid",
                "input_tokens": total_in,
                "output_tokens": total_out,
                "data": last_rows,
            }
        except Exception as exc:
            print(f"[datai BuiltinAgent] Gemini agent fallback: {exc}")

    # Heuristic / single-turn fallback
    ai_res = generate_sql_and_insight(
        question=question,
        sample_meta=state_obj.sample_meta,
        provider=prov,
        multi_table_context=schema_context,
        api_key=api_key,
        model_name=model_name,
    )
    sql = ai_res.get("sql", "")
    insight = ai_res.get("insight", "Executed analytical query.")
    if getattr(state_obj, "airlock_enabled", False) and sql:
        rev_aliases = {f"__airlock_{t}": t for t in state_obj.tables.keys()}
        rev_aliases.update({"__airlock_data": "data", "__airlock_clean_data": "clean_data"})
        reh = rehydrate_sql(sql, state_obj.mask_vault, table_aliases=rev_aliases)
        sql = reh.rehydrated_sql
    if duckdb_session.has_table("clean_data"):
        duckdb_session.conn.execute("CREATE OR REPLACE VIEW df AS SELECT * FROM clean_data")
    if sql:
        try:
            res_df = execute_query(sql, enforce_audit_filter=False)
            last_rows = res_df.to_dict(orient="records")[:10]
        except Exception as exc:
            insight = f"{insight} (Query note: {exc})"
    elapsed_ms = max(4, int((time.perf_counter() - t0) * 1000))
    return {
        "insight": insight,
        "sql": sql,
        "tool_calls": tool_trace,
        "latency": f"{elapsed_ms} ms",
        "latency_ms": elapsed_ms,
        "provider_used": ai_res.get("provider_used", "DuckDB Engine"),
        "key_status": ai_res.get("key_status", "heuristic"),
        "input_tokens": int(ai_res.get("input_tokens") or 0),
        "output_tokens": int(ai_res.get("output_tokens") or 0),
        "data": last_rows,
    }
