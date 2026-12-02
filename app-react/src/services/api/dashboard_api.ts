import { BASE_URL } from './client';

export interface MetricCardData {
  id: string;
  title: string;
  value: number | string;
  delta: string | null;
  subtext: string;
  is_quarantine: boolean;
  unit?: string;
  icon?: string;
}

export interface DashboardInsights {
  summary?: string;
  key_findings?: string[];
  quality_notes?: string;
  anomalies?: string[];
  provider?: string;
}

export interface SummaryResponse {
  has_data: boolean;
  file_name?: string;
  title?: string;
  total_rows?: number;
  clean_rows?: number;
  quarantine_rows?: number;
  table_count?: number;
  total_rows_all?: number;
  clean_rows_all?: number;
  quarantine_rows_all?: number;
  pass_rate?: number;
  metrics?: MetricCardData[];
  is_empty_dashboard?: boolean;
  insights?: DashboardInsights;
}

export interface ExtraChartData {
  id: string;
  title: string;
  type: string;
  data: Array<Record<string, unknown>>;
  columns?: string[];
  col_span?: number;
  items?: Array<Record<string, unknown>>;
  highlight_nulls?: boolean;
  filter_column?: string;
}

export interface ChartsResponse {
  has_data: boolean;
  is_empty_dashboard?: boolean;
  titles?: Record<string, string>;
  filter_columns?: Record<string, string>;
  revenue_by_region?: Array<{ region: string; revenue: number }>;
  segment_mix?: Array<{ segment: string; count: number; revenue: number }>;
  monthly_trend?: Array<{ month_label: string; revenue: number }>;
  extra_charts?: ExtraChartData[];
}

export interface DashboardFilterDef {
  column: string;
  label: string;
  options: string[];
}

export interface DashboardFiltersResponse {
  has_data: boolean;
  filters: DashboardFilterDef[];
}

export type ActiveFilters = Record<string, string>;

export interface NamedDashboardItem {
  id: string;
  title: string;
  is_active: boolean;
}

export interface McpActivityItem {
  id: string;
  tool: string;
  detail: string;
  latency_ms: number;
  status: string;
  timestamp: string;
}

export interface McpStatusResponse {
  status: string;
  ws_connections: number;
  sse_url: string;
  http_url: string;
  tools: string[];
  activity_log: McpActivityItem[];
}

export type MaskStrategy = 'none' | 'entity' | 'pattern_id' | 'email' | 'phone' | 'date_shift' | 'money';
export type AiPermission = 'read_only' | 'read_write' | 'full';

export interface AirlockColumnRule {
  column: string;
  strategy: MaskStrategy;
  domain: string;
  detected_type: string;
  sample_before: string;
  sample_masked: string;
}

export interface AirlockStatusResponse {
  enabled: boolean;
  ai_permission: AiPermission;
  money_scale: number;
  tables: Record<string, AirlockColumnRule[]>;
  masked_token_count: number;
}

function buildFilterQuery(filters?: ActiveFilters): string {
  if (!filters) return '';
  const cleaned: ActiveFilters = {};
  for (const [k, v] of Object.entries(filters)) {
    if (v && v.trim() !== '') cleaned[k] = v;
  }
  if (Object.keys(cleaned).length === 0) return '';
  return `?filters=${encodeURIComponent(JSON.stringify(cleaned))}`;
}

export async function getDashboardSummary(filters?: ActiveFilters): Promise<SummaryResponse> {
  const res = await fetch(`${BASE_URL}/dashboard/summary${buildFilterQuery(filters)}`);
  if (!res.ok) throw new Error('Failed to fetch dashboard summary');
  return res.json();
}

export async function getDashboardCharts(filters?: ActiveFilters): Promise<ChartsResponse> {
  const res = await fetch(`${BASE_URL}/dashboard/charts${buildFilterQuery(filters)}`);
  if (!res.ok) throw new Error('Failed to fetch dashboard charts');
  return res.json();
}

export async function getDashboardFilters(): Promise<DashboardFiltersResponse> {
  const res = await fetch(`${BASE_URL}/dashboard/filters`);
  if (!res.ok) throw new Error('Failed to fetch dashboard filters');
  return res.json();
}

export async function importDashboardConfig(
  config: Record<string, unknown>
): Promise<{ message: string; config: unknown }> {
  const res = await fetch(`${BASE_URL}/dashboard/import`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ config }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to import dashboard JSON' }));
    throw new Error(err.detail || 'Failed to import dashboard JSON');
  }
  return res.json();
}

export async function generateAiDashboard(): Promise<{ message: string; config: Record<string, unknown> }> {
  const res = await fetch(`${BASE_URL}/dashboard/generate-ai`, { method: 'POST' });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to generate AI dashboard' }));
    throw new Error(err.detail || 'Failed to generate AI dashboard');
  }
  return res.json();
}

export async function clearDashboardConfig(): Promise<{ message: string }> {
  const res = await fetch(`${BASE_URL}/dashboard/clear`, { method: 'POST' });
  if (!res.ok) throw new Error('Failed to clear dashboard config');
  return res.json();
}

export async function pinWidgetToDashboard(params: {
  sql: string;
  title?: string;
  insight?: string;
  chart_type?: string;
}): Promise<{ message: string; type: string; widget: unknown; config: Record<string, unknown> }> {
  const res = await fetch(`${BASE_URL}/dashboard/pin`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to pin widget' }));
    throw new Error(err.detail || 'Failed to pin widget');
  }
  return res.json();
}

export async function getDashboardConfig(): Promise<Record<string, unknown>> {
  const res = await fetch(`${BASE_URL}/dashboard/config`);
  if (!res.ok) throw new Error('Failed to fetch dashboard config');
  return res.json();
}

export async function updateDashboardTitle(title: string): Promise<{ message: string; title: string }> {
  const res = await fetch(`${BASE_URL}/dashboard/title`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title }),
  });
  if (!res.ok) throw new Error('Failed to update dashboard title');
  return res.json();
}

export async function listDashboards(): Promise<{
  active_dashboard_id: string;
  dashboards: NamedDashboardItem[];
}> {
  const res = await fetch(`${BASE_URL}/dashboards`, { credentials: 'include' });
  if (!res.ok) throw new Error('Failed to list dashboards');
  return res.json();
}

export async function saveNamedDashboard(name: string): Promise<{
  active_dashboard_id: string;
  dashboards: NamedDashboardItem[];
}> {
  const res = await fetch(`${BASE_URL}/dashboards`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name }),
  });
  if (!res.ok) throw new Error('Failed to save dashboard');
  return res.json();
}

export async function activateDashboard(dashId: string): Promise<{
  active_dashboard_id: string;
  dashboards: NamedDashboardItem[];
}> {
  const res = await fetch(`${BASE_URL}/dashboards/${encodeURIComponent(dashId)}/activate`, {
    method: 'POST',
    credentials: 'include',
  });
  if (!res.ok) throw new Error('Failed to switch dashboard');
  return res.json();
}

export async function deleteNamedDashboard(dashId: string): Promise<{
  active_dashboard_id: string;
  dashboards: NamedDashboardItem[];
}> {
  const res = await fetch(`${BASE_URL}/dashboards/${encodeURIComponent(dashId)}`, {
    method: 'DELETE',
    credentials: 'include',
  });
  if (!res.ok) throw new Error('Failed to delete dashboard');
  return res.json();
}

export async function getMcpStatus(): Promise<McpStatusResponse> {
  const res = await fetch(`${BASE_URL}/mcp/status`);
  if (!res.ok) throw new Error('Failed to fetch MCP status');
  return res.json();
}

export async function getAirlockStatus(): Promise<AirlockStatusResponse> {
  const res = await fetch(`${BASE_URL}/airlock/status`);
  if (!res.ok) throw new Error('Failed to fetch Airlock status');
  return res.json();
}

export async function toggleAirlock(enabled: boolean): Promise<AirlockStatusResponse> {
  const res = await fetch(`${BASE_URL}/airlock/toggle`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ enabled }),
  });
  if (!res.ok) throw new Error('Failed to toggle Airlock');
  return res.json();
}

export async function updateAirlockRule(params: {
  table_name: string;
  column: string;
  strategy: MaskStrategy;
  domain?: string;
}): Promise<AirlockStatusResponse> {
  const res = await fetch(`${BASE_URL}/airlock/rules`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to update rule' }));
    throw new Error(err.detail || 'Failed to update rule');
  }
  return res.json();
}

export async function updateAirlockMoneyScale(scale: number): Promise<AirlockStatusResponse> {
  const res = await fetch(`${BASE_URL}/airlock/money-scale`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ scale }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to update money scale' }));
    throw new Error(err.detail || 'Failed to update money scale');
  }
  return res.json();
}

export async function rehydrateAirlockSql(sql: string): Promise<{
  rehydrated_sql: string;
  replacements_count: number;
  warnings: string[];
}> {
  const res = await fetch(`${BASE_URL}/airlock/rehydrate-sql`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ sql }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to rehydrate SQL' }));
    throw new Error(err.detail || 'Failed to rehydrate SQL');
  }
  return res.json();
}

export function getAirlockBundleUrl(): string {
  return `${BASE_URL}/airlock/export-bundle`;
}

export async function updateSecurityPermission(permission: AiPermission): Promise<AirlockStatusResponse> {
  const res = await fetch(`${BASE_URL}/security/permission`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ permission }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to update AI permission' }));
    throw new Error(err.detail || 'Failed to update AI permission');
  }
  return res.json();
}
