"""
datai Multi-Profile Persistent Workspace Manager.

Each persistent profile lives in `profiles/<profile_id>/` with:
- `data.db`: Persistent DuckDB database file
- `profile.json`: Table metadata, commit history, join links, active dashboard ID
- `airlock.json`: Privacy Airlock rules & shared money_scale
- `assets/`: Extracted embedded image files + `assets_meta.json`
- `dashboards/`: One or more saved `*.json` dashboards
- `scratchpad.json`: Saved Scratchpad report blocks
"""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
from typing import Any, Dict, List, Optional
import duckdb

from engine.assets import AssetRecord
from engine.masker.profiler import ColumnMaskRule
from engine.masker.vault import MaskVault
from engine.sanitizer.validator import strip_audit_column
from engine.scratchpad import ScratchpadBlock, ScratchpadDocument


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_data_root() -> Path:
    env_data = os.environ.get("DATAI_DATA_DIR")
    root = Path(env_data) if env_data else Path(__file__).resolve().parent.parent / "data"
    root.mkdir(parents=True, exist_ok=True)
    return root


def get_profiles_root() -> Path:
    env_dir = os.environ.get("DATAI_PROFILES_DIR")
    root = Path(env_dir) if env_dir else get_data_root() / "profiles"
    root.mkdir(parents=True, exist_ok=True)
    return root


def sanitize_profile_id(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", name.strip().lower()).strip("_")
    if not slug or slug == "memory":
        raise ValueError("Profile name must contain letters/numbers and cannot be 'memory'.")
    return slug[:48]


def _sanitize_dash_id(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", name.strip().lower()).strip("_")
    return (slug or "default")[:48]


class ProfileManager:
    """Manages persistent `profiles/<profile_id>/` directories and `:memory:` switching."""

    def _profile_dir(self, profile_id: str) -> Path:
        return get_profiles_root() / profile_id

    def list_profiles(self, active_profile_id: str = "memory") -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = [
            {
                "id": "memory",
                "name": "In-Memory (Temporary)",
                "is_memory": True,
                "is_active": active_profile_id == "memory",
                "tables_count": 0,
                "dashboards_count": 0,
                "updated_at": None,
            }
        ]
        root = get_profiles_root()
        persistent: List[Dict[str, Any]] = []
        for p_dir in root.iterdir():
            if not p_dir.is_dir():
                continue
            meta_file = p_dir / "profile.json"
            if not meta_file.exists():
                continue
            try:
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
            except Exception:
                meta = {}
            dash_dir = p_dir / "dashboards"
            dash_count = len(list(dash_dir.glob("*.json"))) if dash_dir.exists() else 0
            persistent.append({
                "id": p_dir.name,
                "name": meta.get("name") or p_dir.name,
                "is_memory": False,
                "is_active": active_profile_id == p_dir.name,
                "tables_count": len(meta.get("tables", {})),
                "dashboards_count": dash_count,
                "updated_at": meta.get("updated_at"),
            })
        persistent.sort(key=lambda x: x.get("updated_at") or "", reverse=True)
        return items + persistent

    def create_profile(self, name: str) -> Dict[str, Any]:
        profile_id = sanitize_profile_id(name)
        p_dir = self._profile_dir(profile_id)
        if p_dir.exists():
            raise ValueError(f"Profile '{profile_id}' already exists.")
        (p_dir / "assets").mkdir(parents=True, exist_ok=True)
        (p_dir / "dashboards").mkdir(parents=True, exist_ok=True)
        (p_dir / "sources").mkdir(parents=True, exist_ok=True)

        # Initialize empty DuckDB file
        conn = duckdb.connect(str(p_dir / "data.db"))
        conn.close()

        meta = {
            "id": profile_id,
            "name": name.strip(),
            "primary_table": None,
            "active_dashboard_id": "default",
            "tables": {},
            "custom_relationships": [],
            "dismissed_relationships": [],
            "updated_at": _now_iso(),
        }
        (p_dir / "profile.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        return {"id": profile_id, "name": name.strip(), "is_memory": False}

    def delete_profile(self, profile_id: str) -> None:
        if profile_id == "memory":
            raise ValueError("Cannot delete the built-in In-Memory profile.")
        p_dir = self._profile_dir(profile_id)
        if not p_dir.exists():
            raise ValueError(f"Profile '{profile_id}' not found.")
        shutil.rmtree(p_dir)

    def save_source_file(self, profile_id: str, filename: str, file_bytes: bytes) -> Optional[Path]:
        """Persists an uploaded Excel/CSV source file inside `profiles/<profile_id>/sources/`."""
        if not profile_id or profile_id == "memory" or not file_bytes:
            return None
        p_dir = self._profile_dir(profile_id)
        if not p_dir.exists():
            return None
        sources_dir = p_dir / "sources"
        sources_dir.mkdir(parents=True, exist_ok=True)
        safe_name = Path(filename).name
        safe_name = re.sub(r'[<>:"/\\|?*]', "_", safe_name) or "uploaded_source.xlsx"
        target = sources_dir / safe_name
        target.write_bytes(file_bytes)
        return target

    def save_active_profile(self, state_obj: Any) -> None:
        profile_id = getattr(state_obj, "active_profile_id", "memory")
        if not profile_id or profile_id == "memory":
            return
        p_dir = self._profile_dir(profile_id)
        if not p_dir.exists():
            return

        existing_name = profile_id
        meta_path = p_dir / "profile.json"
        if meta_path.exists():
            try:
                existing_name = json.loads(meta_path.read_text(encoding="utf-8")).get("name") or profile_id
            except Exception:
                pass

        tables_meta: Dict[str, Any] = {}
        for t_name, entry in (getattr(state_obj, "tables", {}) or {}).items():
            tables_meta[t_name] = {
                "file_name": entry.file_name,
                "raw_table_name": entry.raw_table_name,
                "required_columns": entry.required_columns,
                "initial_required_columns": entry.initial_required_columns,
                "created_at": entry.created_at,
                "head_commit_id": entry.head_commit_id,
                "commits": entry.commits,
            }

        active_dash_id = getattr(state_obj, "active_dashboard_id", "default") or "default"
        active_sp_id = getattr(state_obj, "active_scratchpad_id", "default") or "default"
        meta = {
            "id": profile_id,
            "name": existing_name,
            "primary_table": state_obj.primary_table,
            "active_dashboard_id": active_dash_id,
            "active_scratchpad_id": active_sp_id,
            "tables": tables_meta,
            "custom_relationships": list(getattr(state_obj, "custom_relationships", []) or []),
            "dismissed_relationships": [list(x) for x in (getattr(state_obj, "dismissed_relationships", set()) or set())],
            "updated_at": _now_iso(),
        }
        meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")

        # Save Airlock config
        vault: MaskVault = state_obj.mask_vault
        airlock_payload = {
            "enabled": bool(state_obj.airlock_enabled),
            "ai_permission": getattr(state_obj, "ai_permission", "read_only"),
            "money_scale": vault.money_scale,
            "date_shifts": dict(vault.date_shifts),
            "table_rules": {
                tbl: {col: rule.to_dict() for col, rule in cols.items()}
                for tbl, cols in vault.table_rules.items()
            },
        }
        (p_dir / "airlock.json").write_text(json.dumps(airlock_payload, indent=2), encoding="utf-8")

        # Save Assets
        assets_dir = p_dir / "assets"
        assets_dir.mkdir(parents=True, exist_ok=True)
        assets_meta = []
        for fname, rec in state_obj.asset_store.assets.items():
            (assets_dir / fname).write_bytes(rec.data)
            assets_meta.append({
                "filename": rec.filename,
                "table_name": rec.table_name,
                "sheet_name": rec.sheet_name,
                "cell": rec.cell,
                "row_1": rec.row_1,
                "col_1": rec.col_1,
                "ext": rec.ext,
                "media_type": rec.media_type,
            })
        (assets_dir / "assets_meta.json").write_text(json.dumps(assets_meta, indent=2), encoding="utf-8")

        # Save Active Dashboard (skip writing placeholder when cleared to empty state)
        if state_obj.custom_dashboard is not None and active_dash_id != "__empty__":
            dash_dir = p_dir / "dashboards"
            dash_dir.mkdir(parents=True, exist_ok=True)
            (dash_dir / f"{active_dash_id}.json").write_text(
                json.dumps(state_obj.custom_dashboard, indent=2),
                encoding="utf-8",
            )

        # Save Scratchpad (active + named copy)
        sp_payload = state_obj.scratchpad_doc.to_dict()
        (p_dir / "scratchpad.json").write_text(
            json.dumps(sp_payload, indent=2),
            encoding="utf-8",
        )
        sp_id = getattr(state_obj, "active_scratchpad_id", "default") or "default"
        sp_dir = p_dir / "scratchpads"
        sp_dir.mkdir(parents=True, exist_ok=True)
        (sp_dir / f"{sp_id}.json").write_text(json.dumps(sp_payload, indent=2), encoding="utf-8")

    def load_profile_into_state(self, profile_id: str, state_obj: Any, duckdb_session: Any, table_entry_cls: Any) -> Dict[str, Any]:
        # Persist current persistent profile before switching
        if getattr(state_obj, "active_profile_id", "memory") != "memory":
            self.save_active_profile(state_obj)

        # Reset runtime state
        state_obj.tables = {}
        state_obj.primary_table = None
        state_obj.active_df = None
        state_obj.raw_df = None
        state_obj.file_name = None
        state_obj.required_columns = None
        state_obj.sample_meta = None
        state_obj.blueprint = None
        state_obj.custom_dashboard = None
        state_obj.custom_relationships = []
        state_obj.dismissed_relationships = set()
        state_obj.asset_store.clear()
        state_obj.mask_vault = MaskVault()
        state_obj.airlock_enabled = False
        state_obj.ai_permission = "read_only"
        state_obj.scratchpad_doc = ScratchpadDocument()
        state_obj.active_dashboard_id = "default"
        state_obj.active_scratchpad_id = "default"
        if hasattr(state_obj, "memory_dashboards"):
            state_obj.memory_dashboards = {}
        if hasattr(state_obj, "memory_scratchpads"):
            state_obj.memory_scratchpads = {}

        if profile_id == "memory":
            state_obj.active_profile_id = "memory"
            duckdb_session.switch_database(":memory:")
            return {"id": "memory", "name": "In-Memory (Temporary)", "is_memory": True, "tables_count": 0}

        p_dir = self._profile_dir(profile_id)
        if not p_dir.exists() or not (p_dir / "profile.json").exists():
            raise ValueError(f"Profile '{profile_id}' not found.")

        state_obj.active_profile_id = profile_id
        duckdb_session.switch_database(str(p_dir / "data.db"))

        meta = json.loads((p_dir / "profile.json").read_text(encoding="utf-8"))
        state_obj.custom_relationships = list(meta.get("custom_relationships", []))
        state_obj.dismissed_relationships = {tuple(x) for x in meta.get("dismissed_relationships", [])}
        state_obj.active_dashboard_id = meta.get("active_dashboard_id") or "default"

        # Restore tables from data.db
        for t_name, t_meta in (meta.get("tables") or {}).items():
            if not duckdb_session.has_table(t_name):
                continue
            active_df = duckdb_session.conn.execute(f'SELECT * FROM "{t_name}"').df()
            raw_t = t_meta.get("raw_table_name") or f"raw_{t_name}"
            if duckdb_session.has_table(raw_t):
                raw_df = duckdb_session.conn.execute(f'SELECT * FROM "{raw_t}"').df()
            else:
                raw_df = strip_audit_column(active_df).copy()
            entry = table_entry_cls(
                table_name=t_name,
                file_name=t_meta.get("file_name", t_name),
                raw_df=raw_df,
                active_df=active_df,
                required_columns=t_meta.get("required_columns") or [],
            )
            entry.initial_required_columns = t_meta.get("initial_required_columns") or list(entry.required_columns)
            entry.created_at = t_meta.get("created_at") or entry.created_at
            entry.head_commit_id = t_meta.get("head_commit_id") or "v0"
            entry.commits = list(t_meta.get("commits") or [])
            state_obj.tables[t_name] = entry

        # Restore Assets
        assets_meta_path = p_dir / "assets" / "assets_meta.json"
        if assets_meta_path.exists():
            for am in json.loads(assets_meta_path.read_text(encoding="utf-8")):
                img_path = p_dir / "assets" / am["filename"]
                if img_path.exists():
                    state_obj.asset_store.assets[am["filename"]] = AssetRecord(
                        filename=am["filename"],
                        table_name=am["table_name"],
                        sheet_name=am.get("sheet_name", "Sheet1"),
                        cell=am["cell"],
                        row_1=int(am["row_1"]),
                        col_1=int(am["col_1"]),
                        ext=am["ext"],
                        media_type=am["media_type"],
                        data=img_path.read_bytes(),
                    )

        # Restore Airlock
        airlock_path = p_dir / "airlock.json"
        if airlock_path.exists():
            ap = json.loads(airlock_path.read_text(encoding="utf-8"))
            state_obj.airlock_enabled = bool(ap.get("enabled", False))
            perm = str(ap.get("ai_permission") or "read_only")
            state_obj.ai_permission = perm if perm in ("read_only", "read_write", "full") else "read_only"
            try:
                state_obj.mask_vault.set_money_scale(float(ap.get("money_scale", 1.0)))
            except ValueError:
                pass
            state_obj.mask_vault.date_shifts = dict(ap.get("date_shifts", {}))
            for tbl, cols in (ap.get("table_rules") or {}).items():
                state_obj.mask_vault.table_rules[tbl] = {
                    col: ColumnMaskRule(**rule_dict) for col, rule_dict in cols.items()
                }

        # Restore Active Dashboard & Scratchpad IDs from profile meta.json
        state_obj.active_dashboard_id = meta.get("active_dashboard_id") or "default"
        state_obj.active_scratchpad_id = meta.get("active_scratchpad_id") or "default"

        if state_obj.active_dashboard_id == "__empty__":
            state_obj.custom_dashboard = {"title": "datai Dashboard", "is_empty": True, "metrics": [], "charts": []}
        else:
            dash_path = p_dir / "dashboards" / f"{state_obj.active_dashboard_id}.json"
            if dash_path.exists():
                state_obj.custom_dashboard = json.loads(dash_path.read_text(encoding="utf-8"))

        # Restore Scratchpad
        sp_named_path = p_dir / "scratchpads" / f"{state_obj.active_scratchpad_id}.json"
        sp_path = sp_named_path if sp_named_path.exists() else (p_dir / "scratchpad.json")
        if sp_path.exists():
            sp = json.loads(sp_path.read_text(encoding="utf-8"))
            blocks = [ScratchpadBlock(**b) for b in sp.get("blocks", [])]
            state_obj.scratchpad_doc = ScratchpadDocument(title=sp.get("title", "datai Report"), blocks=blocks)

        return {
            "id": profile_id,
            "name": meta.get("name") or profile_id,
            "is_memory": False,
            "tables_count": len(state_obj.tables),
            "primary_table": meta.get("primary_table"),
        }

    def list_dashboards(
        self,
        profile_id: str,
        active_dash_id: str,
        current_dashboard: Optional[Dict[str, Any]],
        memory_dashboards: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> List[Dict[str, Any]]:
        if profile_id == "memory":
            mem = dict(memory_dashboards or {})
            if active_dash_id not in mem:
                mem[active_dash_id] = current_dashboard or {"title": "datai Dashboard"}
            return [
                {
                    "id": d_id,
                    "title": (cfg or {}).get("title") or d_id,
                    "is_active": d_id == active_dash_id,
                }
                for d_id, cfg in mem.items()
            ]
        dash_dir = self._profile_dir(profile_id) / "dashboards"
        if not dash_dir.exists():
            return []
        out: List[Dict[str, Any]] = []
        for f in sorted(dash_dir.glob("*.json")):
            if f.stem == "__empty__":
                continue
            try:
                cfg = json.loads(f.read_text(encoding="utf-8"))
                title = cfg.get("title") or f.stem
            except Exception:
                title = f.stem
            out.append({
                "id": f.stem,
                "title": title,
                "is_active": f.stem == active_dash_id,
            })
        return out

    def save_named_dashboard(
        self,
        profile_id: str,
        name: str,
        config: Dict[str, Any],
        memory_dashboards: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> str:
        dash_id = _sanitize_dash_id(name)
        if profile_id == "memory":
            if memory_dashboards is not None:
                memory_dashboards[dash_id] = config
        else:
            dash_dir = self._profile_dir(profile_id) / "dashboards"
            dash_dir.mkdir(parents=True, exist_ok=True)
            (dash_dir / f"{dash_id}.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
        return dash_id

    def load_named_dashboard(
        self,
        profile_id: str,
        dash_id: str,
        memory_dashboards: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        clean_id = _sanitize_dash_id(dash_id)
        if profile_id == "memory":
            mem = memory_dashboards or {}
            if clean_id in mem:
                return mem[clean_id]
            if dash_id in mem:
                return mem[dash_id]
            raise ValueError(f"Dashboard '{dash_id}' not found in In-Memory session.")
        dash_path = self._profile_dir(profile_id) / "dashboards" / f"{clean_id}.json"
        if not dash_path.exists():
            raise ValueError(f"Dashboard '{dash_id}' not found in profile '{profile_id}'.")
        return json.loads(dash_path.read_text(encoding="utf-8"))

    def delete_named_dashboard(
        self,
        profile_id: str,
        dash_id: str,
        memory_dashboards: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> None:
        clean_id = _sanitize_dash_id(dash_id)
        if profile_id == "memory":
            if memory_dashboards is not None:
                memory_dashboards.pop(clean_id, None)
                memory_dashboards.pop(dash_id, None)
            return
        dash_path = self._profile_dir(profile_id) / "dashboards" / f"{clean_id}.json"
        if dash_path.exists():
            dash_path.unlink()
