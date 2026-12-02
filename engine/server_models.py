"""Pydantic request schemas for DatAI REST APIs."""

from typing import Any, Dict, List, Optional
from pydantic import BaseModel
from engine.masker.profiler import MaskStrategy

class ConfirmUploadRequest(BaseModel):
    staging_id: str
    strategy: str = "cleaned"
    selected_tables: Optional[List[str]] = None
    mode: str = "replace"


class DeduplicateRequest(BaseModel):
    key_columns: List[str] = []
    strategy: str = "most_complete"


class ExportBundleRequest(BaseModel):
    tables: List[str]
    scope: str = "clean"   # "clean" | "all" | "raw"
    format: str = "xlsx"   # "xlsx" | "separate"
    embed_images: bool = False


class AirlockToggleRequest(BaseModel):
    enabled: bool


class AirlockRuleRequest(BaseModel):
    table_name: str
    column: str
    strategy: MaskStrategy
    domain: Optional[str] = None


class AirlockRehydrateRequest(BaseModel):
    sql: str


class AirlockMoneyScaleRequest(BaseModel):
    scale: float


class SecurityPermissionRequest(BaseModel):
    permission: str  # "read_only" | "read_write" | "full"


class RelationshipRequest(BaseModel):
    from_table: str
    from_col: str
    to_table: str
    to_col: str


class ScratchpadBlockInput(BaseModel):
    id: Optional[str] = None
    type: str = "text"
    title: str = ""
    content: str = ""
    sheet_name: str = ""


class ScratchpadSaveRequest(BaseModel):
    title: str = "datai Report"
    blocks: List[ScratchpadBlockInput] = []


class ScratchpadExportRequest(BaseModel):
    layout: str = "same_sheet"  # "same_sheet" | "separate_sheets"
    include_assets: bool = True
    image_mode: Optional[str] = None  # "link" | "embed" | "placeholder"


class ProfileCreateRequest(BaseModel):
    name: str


class DashboardSaveNamedRequest(BaseModel):
    name: str
    config: Optional[Dict[str, Any]] = None


class VisualRowAddRequest(BaseModel):
    values: Dict[str, Any]


class VisualRowPatchRequest(BaseModel):
    updated_fields: Dict[str, Any]


class LoginRequest(BaseModel):
    username: str
    password: str


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str


class AdminCreateUserRequest(BaseModel):
    username: str
    password: str
    role: str = "user"
    profile_limit: int = 5


class AdminUpdateUserRequest(BaseModel):
    role: Optional[str] = None
    profile_limit: Optional[int] = None
    is_active: Optional[bool] = None


class CreateTokenRequest(BaseModel):
    label: str = "MCP Token"
    scopes: str = "read_only"
    allowed_profile_id: Optional[str] = None
    expires_days: int = 90
    target_user_id: Optional[int] = None
    profile_permissions: Optional[Dict[str, str]] = None


class AiKeyCreateRequest(BaseModel):
    provider: str = "gemini"
    api_key: str
    label: str = ""
    model_name: Optional[str] = None
    is_default: bool = True


class JoinProfileRequest(BaseModel):
    invite_code: str


class AssignProfileUserRequest(BaseModel):
    profile_id: str
    user_id: int
    role: str = "editor"


class InviteConfigRequest(BaseModel):
    invite_role: str = "editor"


class UpdateMemberRoleRequest(BaseModel):
    role: str = "editor"


class ChatRequest(BaseModel):
    message: str
    provider: Optional[str] = "gemini"
    session_id: Optional[str] = None
    attachments: List[Dict[str, Any]] = []


class CreateChatSessionRequest(BaseModel):
    title: str = "New Chat"
    provider: str = "gemini"


class AcpConnectorRequest(BaseModel):
    id: str
    name: str
    command: str
    args: List[str] = []


class RepairRecord(BaseModel):
    row_index: int
    updated_fields: Dict[str, Any]


class RepairBatchRequest(BaseModel):
    repairs: List[RepairRecord]


class QueryRequest(BaseModel):
    sql: str


class ValidationColumnsUpdateRequest(BaseModel):
    required_columns: List[str]


class DashboardImportRequest(BaseModel):
    config: Dict[str, Any]


class PinWidgetRequest(BaseModel):
    sql: str
    title: Optional[str] = "AI Insight"
    insight: Optional[str] = None
    chart_type: Optional[str] = None


class RenameTableRequest(BaseModel):
    new_name: str


class ScratchpadSaveNamedRequest(BaseModel):
    name: str
    title: Optional[str] = None
    blocks: Optional[List[ScratchpadBlockInput]] = None


# --- Helper Methods ---

