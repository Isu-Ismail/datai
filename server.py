"""
datai In-Memory Analytical Backend Service (FastAPI Entrypoint).
All domain routes live under `routes/` and shared state under `engine/`.
"""

import asyncio
import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from engine.ai_keys_store import ai_keys_store
from engine.auth_db import auth_db, is_auth_enabled
from engine.server_auth import is_login_required, _get_current_user
from engine.workspace_context import workspace_registry
from engine.duckdb.session import duckdb_session
from engine.mcp_hub import ws_manager, handle_mcp_jsonrpc, MCP_TOOLS
from engine.server_state import (
    ROOT_DIR,
    TableEntry,
    state,
    _sync_dataframe,
    _activate_profile_internal,
    record_table_commit,
    _persist_active_profile,
    _sync_airlock_views,
    _set_primary_table,
    _get_table_entry,
    _detect_relationships,
    _sanitize_custom_table_name,
)
from routes import (
    upload_routes,
    dashboard_routes,
    dashboard_config_routes,
    chat_routes,
    tables_routes,
    tables_versioning_routes,
    visual_editor_routes,
    airlock_scratchpad_routes,
    auth_profiles_routes,
    tokens_routes,
    mcp_routes,
)
from routes.auth_profiles_routes import (
    list_dashboards_endpoint,
    activate_profile_endpoint,
    activate_dashboard_endpoint,
)
from routes.tables_versioning_routes import (
    get_table_history,
    checkout_table_version,
)

logger = logging.getLogger("datai-server")

app = FastAPI(
    title="datai Autonomous BI API",
    description="In-memory analytical API powered by DuckDB, Pydantic, and Gemini/Groq/MCP",
    version="1.4.0",
)


async def _daily_activity_cleanup_loop() -> None:
    """Daily cron job: trims MCP activity logs older than the latest 500 entries per user."""
    while True:
        try:
            await asyncio.sleep(86400)
            deleted = auth_db.cleanup_old_activity(keep_per_user=500)
            if deleted > 0:
                logger.info("Daily activity cleanup removed %d old activity rows.", deleted)
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.warning("Daily activity cleanup failed: %s", exc)


@app.on_event("startup")
async def on_startup() -> None:
    ws_manager.set_event_loop(asyncio.get_running_loop())
    auth_db.init_schema()
    ai_keys_store.init_schema()
    asyncio.create_task(_daily_activity_cleanup_loop())


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


_PUBLIC_API_PATHS = {
    "/api/health",
    "/api/auth/status",
    "/api/auth/login",
    "/api/auth/logout",
}


@app.middleware("http")
async def require_login_middleware(request: Request, call_next):
    """Enforce session authentication across /api/* and bind isolated per-user workspace context."""
    path = request.url.path
    if request.method == "OPTIONS" or not path.startswith("/api/"):
        return await call_next(request)

    current_user = _get_current_user(request)
    if path not in _PUBLIC_API_PATHS and is_login_required() and not current_user:
        return JSONResponse(
            status_code=401,
            content={"detail": "Authentication required. Please log in."},
        )

    user_key = f"user:{current_user['id']}" if current_user else "anon"
    tokens = workspace_registry.bind_context(user_key)
    try:
        return await call_next(request)
    finally:
        workspace_registry.reset_context(tokens)

for _r in (
    upload_routes.router,
    dashboard_routes.router,
    dashboard_config_routes.router,
    chat_routes.router,
    tables_routes.router,
    tables_versioning_routes.router,
    visual_editor_routes.router,
    airlock_scratchpad_routes.router,
    auth_profiles_routes.router,
    tokens_routes.router,
    mcp_routes.router,
):
    app.include_router(_r)


# --- Static Frontend SPA Serving ---
_STATIC_DIR = ROOT_DIR / "static"
DIST_DIR = _STATIC_DIR if (_STATIC_DIR / "index.html").exists() else (ROOT_DIR / "app-react" / "dist")
if (DIST_DIR / "assets").exists():
    app.mount("/assets", StaticFiles(directory=str(DIST_DIR / "assets")), name="assets")


@app.get("/{full_path:path}")
def serve_spa(full_path: str):
    if full_path.startswith("api/") or full_path == "api":
        return JSONResponse(status_code=404, content={"detail": "Not found"})
    target = DIST_DIR / full_path
    if full_path and target.is_file():
        return FileResponse(str(target))
    index_file = DIST_DIR / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file))
    return JSONResponse(status_code=404, content={"detail": "Frontend build not found"})
