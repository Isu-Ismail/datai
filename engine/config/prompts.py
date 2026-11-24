"""
datai AI Prompt Engineering & JSON Blueprint Schema.

Provides strictly validated Pydantic runtime models and system prompt engineering
to guarantee LLMs emit deterministic `dashboard.json` specifications with valid DuckDB queries.
"""

from enum import Enum
import json
import re
from typing import Any, Dict, List, Optional, Union
from pydantic import BaseModel, Field, AliasChoices

from engine.registry import registry


class ComponentType(str, Enum):
    """Supported generative UI component types."""
    METRIC = "metric"
    METRIC_DELTA = "metric_delta"
    BAR_CHART = "bar_chart"
    LINE_CHART = "line_chart"
    PIE_CHART = "pie_chart"


class ComponentDefinition(BaseModel):
    """Specification for a single generative dashboard component."""
    id: str = Field(..., validation_alias=AliasChoices("id", "widget_id", "widgetId"), description="Unique alphanumeric identifier (e.g. card_revenue, chart_monthly_sales)")
    type: ComponentType = Field(..., validation_alias=AliasChoices("type", "component_type", "componentType"), description="The UI component type to render")
    title: str = Field(..., validation_alias=AliasChoices("title", "name", "label"), description="Human-readable title displayed on the widget")
    query: str = Field(..., validation_alias=AliasChoices("query", "sql"), description="DuckDB SQL query that generates the data for this widget from table 'data'")
    x: Optional[str] = Field(None, description="Column name for X axis (bar and line charts)")
    y: Optional[str] = Field(None, description="Column name for Y axis (bar and line charts)")
    names: Optional[str] = Field(None, description="Column name for slice labels (pie charts)")
    values: Optional[str] = Field(None, description="Column name for slice quantities (pie charts)")
    delta_label: Optional[str] = Field(None, validation_alias=AliasChoices("delta_label", "deltaLabel", "delta", "subtext"), description="Optional subtitle or trend text for metric_delta cards")


class DashboardBlueprint(BaseModel):
    """Complete specification of an AI-generated dashboard."""
    dashboard_name: str = Field(
        ...,
        validation_alias=AliasChoices("dashboard_name", "dashboardName", "dashboard_title", "dashboardTitle", "title"),
        description="Executive title of the dashboard"
    )
    summary_insight: str = Field(
        ...,
        validation_alias=AliasChoices("summary_insight", "summaryInsight", "summary", "insight", "description"),
        description="2-3 sentence executive business summary of the dataset"
    )
    required_columns: List[str] = Field(
        ...,
        validation_alias=AliasChoices("required_columns", "requiredColumns", "columns"),
        description="List of columns necessary for this dashboard to run"
    )
    components: List[ComponentDefinition] = Field(
        ...,
        validation_alias=AliasChoices("components", "widgets", "cards", "charts"),
        description="List of visual widgets to display"
    )


SYSTEM_PROMPT = """You are datai, an elite autonomous Business Intelligence Architect and Data Analyst.
Your mission is to analyze spreadsheet data schemas, write optimized DuckDB SQL queries, and generate interactive dashboards.

CRITICAL OPERATIONAL RULES:
1. OUTPUT FORMAT: Respond ONLY with a valid JSON object matching the DashboardBlueprint schema. Do NOT include markdown code blocks, conversational pleasantries, or preamble.
2. TABLE NAME: The in-memory DuckDB table is named 'data'. Always query from 'data' (e.g. SELECT ... FROM data).
3. DUCKDB SQL SYNTAX:
   - Use standard aggregations: SUM(), COUNT(), AVG(), MIN(), MAX().
   - For dates, use strftime(col, '%Y-%m') or date_trunc('month', col).
   - Use GROUP BY and ORDER BY DESC where appropriate.
   - For top items, use LIMIT 5 or LIMIT 10.
   - NEVER use destructive commands (DROP, DELETE, UPDATE, INSERT, ALTER).
4. COMPONENT RECOMMENDATIONS:
   - Provide 2 to 3 'metric' or 'metric_delta' cards for top-line KPIs (Total Revenue, Total Records, Average Value).
   - Provide 1 'line_chart' if datetime/date columns exist to show time trends.
   - Provide 1 'bar_chart' to compare top categories or regions.
   - Provide 1 'pie_chart' if categorical proportions/market share make sense.
5. COLUMN INTEGRITY: Only query columns that exist in the provided schema. Match column names exactly.
"""


@registry.register(name="build_dashboard_generation_prompt", description="Constructs the full user prompt for the AI model")
def build_dashboard_generation_prompt(
    schema_markdown: str,
    user_request: Optional[str] = None,
) -> str:
    """Combines the sampled schema overview with optional user requests."""
    prompt_lines = [
        "Please analyze the following dataset and generate an executive dashboard blueprint.",
        "",
        schema_markdown,
        "",
    ]

    if user_request and user_request.strip():
        prompt_lines.extend([
            "### Specific User Request:",
            f"The user specifically asked for: \"{user_request.strip()}\"",
            "Prioritize charts and metrics that directly answer this request while maintaining a comprehensive dashboard.",
            "",
        ])
    else:
        prompt_lines.extend([
            "### User Goal:",
            "Auto-generate a comprehensive executive dashboard highlighting the top 2-3 KPIs and the most insightful charts.",
            "",
        ])

    prompt_lines.append("Return pure JSON matching the DashboardBlueprint schema.")
    return "\n".join(prompt_lines)


@registry.register(name="validate_and_parse_blueprint", description="Validates and parses raw JSON into a DashboardBlueprint")
def validate_and_parse_blueprint(raw_input: Union[str, Dict[str, Any]]) -> DashboardBlueprint:
    """
    Cleans raw LLM response text (stripping markdown fences if present)
    and validates it through the Pydantic DashboardBlueprint model.
    """
    if isinstance(raw_input, dict):
        return DashboardBlueprint.model_validate(raw_input)

    # Strip markdown fences ```json ... ```
    cleaned_str = raw_input.strip()
    fence_pattern = r"^```(?:json)?\s*(.*?)\s*```$"
    match = re.search(fence_pattern, cleaned_str, re.DOTALL | re.IGNORECASE)
    if match:
        cleaned_str = match.group(1).strip()

    parsed_dict = json.loads(cleaned_str)
    return DashboardBlueprint.model_validate(parsed_dict)
