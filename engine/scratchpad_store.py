"""Per-profile & in-memory named Scratchpad JSON storage helpers."""

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional


def sanitize_scratchpad_id(name: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9_-]+", "_", (name or "").strip().lower()).strip("_")
    return clean[:48] or "default"


def _scratchpads_dir(profile_dir: Path) -> Path:
    return profile_dir / "scratchpads"


def list_scratchpads(
    profile_id: str,
    profile_dir: Optional[Path],
    active_id: str,
    current_doc_dict: Dict[str, Any],
    memory_scratchpads: Optional[Dict[str, Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    if profile_id == "memory":
        mem = dict(memory_scratchpads or {})
        if active_id not in mem:
            mem[active_id] = current_doc_dict
        return [
            {
                "id": sp_id,
                "title": (cfg or {}).get("title") or sp_id,
                "blocks_count": len((cfg or {}).get("blocks") or []),
                "is_active": sp_id == active_id,
            }
            for sp_id, cfg in mem.items()
        ]

    if profile_dir is None:
        return []
    sp_dir = _scratchpads_dir(profile_dir)
    if not sp_dir.exists():
        return [
            {
                "id": active_id or "default",
                "title": current_doc_dict.get("title") or "datai Report",
                "blocks_count": len(current_doc_dict.get("blocks") or []),
                "is_active": True,
            }
        ]
    out: List[Dict[str, Any]] = []
    for f in sorted(sp_dir.glob("*.json")):
        try:
            cfg = json.loads(f.read_text(encoding="utf-8"))
            title = cfg.get("title") or f.stem
            count = len(cfg.get("blocks") or [])
        except Exception:
            title = f.stem
            count = 0
        out.append(
            {
                "id": f.stem,
                "title": title,
                "blocks_count": count,
                "is_active": f.stem == active_id,
            }
        )
    return out


def save_named_scratchpad(
    profile_id: str,
    profile_dir: Optional[Path],
    name: str,
    doc_dict: Dict[str, Any],
    memory_scratchpads: Optional[Dict[str, Dict[str, Any]]] = None,
) -> str:
    sp_id = sanitize_scratchpad_id(name)
    if profile_id == "memory":
        if memory_scratchpads is not None:
            memory_scratchpads[sp_id] = doc_dict
        return sp_id
    if profile_dir is None:
        raise ValueError(f"Profile '{profile_id}' directory not found.")
    sp_dir = _scratchpads_dir(profile_dir)
    sp_dir.mkdir(parents=True, exist_ok=True)
    (sp_dir / f"{sp_id}.json").write_text(json.dumps(doc_dict, indent=2), encoding="utf-8")
    return sp_id


def load_named_scratchpad(
    profile_id: str,
    profile_dir: Optional[Path],
    sp_id: str,
    memory_scratchpads: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    clean_id = sanitize_scratchpad_id(sp_id)
    if profile_id == "memory":
        mem = memory_scratchpads or {}
        if clean_id in mem:
            return mem[clean_id]
        if sp_id in mem:
            return mem[sp_id]
        raise ValueError(f"Scratchpad '{sp_id}' not found in In-Memory session.")
    if profile_dir is None:
        raise ValueError(f"Profile '{profile_id}' directory not found.")
    sp_path = _scratchpads_dir(profile_dir) / f"{clean_id}.json"
    if not sp_path.exists():
        raise ValueError(f"Scratchpad '{sp_id}' not found in profile '{profile_id}'.")
    return json.loads(sp_path.read_text(encoding="utf-8"))


def delete_named_scratchpad(
    profile_id: str,
    profile_dir: Optional[Path],
    sp_id: str,
    memory_scratchpads: Optional[Dict[str, Dict[str, Any]]] = None,
) -> None:
    clean_id = sanitize_scratchpad_id(sp_id)
    if profile_id == "memory":
        if memory_scratchpads is not None:
            memory_scratchpads.pop(clean_id, None)
            memory_scratchpads.pop(sp_id, None)
        return
    if profile_dir is None:
        return
    sp_path = _scratchpads_dir(profile_dir) / f"{clean_id}.json"
    if sp_path.exists():
        sp_path.unlink()
