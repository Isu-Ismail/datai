"""
datai Engine Configuration Package.
Provides AI prompts, system instructions, Pydantic schemas, and multi-provider AI client.
"""

from engine.config.prompts import (
    ComponentType,
    ComponentDefinition,
    DashboardBlueprint,
    SYSTEM_PROMPT,
    build_dashboard_generation_prompt,
    validate_and_parse_blueprint,
)
from engine.config.ai_client import (
    get_available_ai_providers,
    generate_dashboard_blueprint,
)

__all__ = [
    "ComponentType",
    "ComponentDefinition",
    "DashboardBlueprint",
    "SYSTEM_PROMPT",
    "build_dashboard_generation_prompt",
    "validate_and_parse_blueprint",
    "get_available_ai_providers",
    "generate_dashboard_blueprint",
]
