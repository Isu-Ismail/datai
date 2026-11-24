/**
 * datai API Client.
 * Communicates with FastAPI in-memory DuckDB analytical backend.
 */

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
}

export interface ChartsResponse {
  has_data: boolean;
  is_empty_dashboard?: boolean;
  titles?: Record<string, string>;
  revenue_by_region?: Array<{ region: string; revenue: number }>;
  segment_mix?: Array<{ segment: string; count: number; revenue: number }>;
  monthly_trend?: Array<{ month_label: string; revenue: number }>;
  extra_charts?: ExtraChartData[];
}

export interface ChatResponse {
  insight: string;
  sql: string;
  latency: string;
  provider_used?: string;
  key_status?: 'valid' | 'invalid_or_missing' | 'heuristic';
  data: Array<Record<string, unknown>>;
}

export interface QuarantineRecord {
  _row_index: number;
  [key: string]: unknown;
}

export interface QuarantineResponse {
  count: number;
  columns: string[];
  records: QuarantineRecord[];
}

export interface SchemaResponse {
  table_name: string;
  schema: Record<string, string>;
  sample: Array<Record<string, unknown>>;
}

export interface QueryResponse {
  columns: string[];
  rows: Array<Record<string, unknown>>;
  row_count: number;
  displayed_count: number;
  latency_ms: number;
}

export interface ColumnValidationInfo {
  name: string;
  null_count: number;
  total_rows: number;
  null_percentage: number;
  is_required: boolean;
}

export interface ValidationColumnsResponse {
  columns: ColumnValidationInfo[];
  required_columns: string[];
  total_rows: number;
  clean_rows: number;
  quarantine_rows: number;
}

const BASE_URL = '/api';

export async function getDashboardSummary(): Promise<SummaryResponse> {
  const res = await fetch(`${BASE_URL}/dashboard/summary`);
  if (!res.ok) throw new Error('Failed to fetch dashboard summary');
  return res.json();
}

export async function getDashboardCharts(): Promise<ChartsResponse> {
  const res = await fetch(`${BASE_URL}/dashboard/charts`);
  if (!res.ok) throw new Error('Failed to fetch dashboard charts');
  return res.json();
}

export async function uploadSpreadsheet(
  file: File,
  headerOffset: number = 0,
  mode: 'replace' | 'append' = 'replace'
): Promise<SummaryResponse> {
  const formData = new FormData();
  formData.append('file', file);
  formData.append('header_offset', headerOffset.toString());
  formData.append('mode', mode);

  const res = await fetch(`${BASE_URL}/upload`, {
    method: 'POST',
    body: formData,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Upload failed' }));
    throw new Error(err.detail || 'Upload failed');
  }
  return res.json();
}

export async function loadDemoDataset(): Promise<SummaryResponse> {
  const res = await fetch(`${BASE_URL}/demo`, { method: 'POST' });
  if (!res.ok) throw new Error('Failed to load demo dataset');
  return res.json();
}

export async function sendCopilotChat(message: string, provider: string = 'gemini'): Promise<ChatResponse> {
  const res = await fetch(`${BASE_URL}/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message, provider }),
  });
  if (!res.ok) throw new Error('Failed to execute AI chat');
  return res.json();
}

export async function getQuarantinedRecords(): Promise<QuarantineResponse> {
  const res = await fetch(`${BASE_URL}/quarantine`);
  if (!res.ok) throw new Error('Failed to fetch quarantined records');
  return res.json();
}

export async function repairQuarantineRecords(
  repairs: Array<{ row_index: number; updated_fields: Record<string, unknown> }>
): Promise<{ message: string; total_rows: number; clean_rows: number; quarantine_rows: number }> {
  const res = await fetch(`${BASE_URL}/quarantine/repair`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ repairs }),
  });
  if (!res.ok) throw new Error('Failed to repair records');
  return res.json();
}

export async function getSchemaExplorer(): Promise<SchemaResponse> {
  const res = await fetch(`${BASE_URL}/schema`);
  if (!res.ok) throw new Error('Failed to fetch schema');
  return res.json();
}

export async function resetSession(): Promise<{ message: string }> {
  const res = await fetch(`${BASE_URL}/reset`, { method: 'POST' });
  if (!res.ok) throw new Error('Failed to reset session');
  return res.json();
}

export function getExportUrl(): string {
  return `${BASE_URL}/export`;
}

export async function runSqlQuery(sql: string): Promise<QueryResponse> {
  const res = await fetch(`${BASE_URL}/query`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ sql }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Query execution failed' }));
    throw new Error(err.detail || 'Query execution failed');
  }
  return res.json();
}

export async function getValidationColumns(): Promise<ValidationColumnsResponse> {
  const res = await fetch(`${BASE_URL}/validation/columns`);
  if (!res.ok) throw new Error('Failed to fetch validation columns');
  return res.json();
}

export async function updateValidationColumns(
  required_columns: string[]
): Promise<SummaryResponse> {
  const res = await fetch(`${BASE_URL}/validation/columns`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ required_columns }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to update validation columns' }));
    throw new Error(err.detail || 'Failed to update validation columns');
  }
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

export async function getMcpStatus(): Promise<McpStatusResponse> {
  const res = await fetch(`${BASE_URL}/mcp/status`);
  if (!res.ok) throw new Error('Failed to fetch MCP status');
  return res.json();
}

// --- Multi-Table Data Hub APIs ---

export interface TableSummary {
  table_name: string;
  file_name: string;
  total_rows: number;
  clean_rows: number;
  quarantine_rows: number;
  columns_count: number;
  is_primary: boolean;
}

export interface TableRelationship {
  from_table: string;
  from_col: string;
  to_table: string;
  to_col: string;
}

export interface TablesListResponse {
  tables: TableSummary[];
  primary_table: string | null;
  relationships: TableRelationship[];
  total_rows: number;
  total_quarantine_rows: number;
}

export interface TableColumnInfo {
  name: string;
  dtype?: string;
  null_count: number;
  total_rows: number;
  null_percentage: number;
  is_required: boolean;
}

export interface TableSchemaDetail {
  table_name: string;
  file_name: string;
  columns: TableColumnInfo[];
  required_columns: string[];
  total_rows: number;
  clean_rows: number;
  quarantine_rows: number;
}

export interface TableQuarantineResponse {
  table_name: string;
  columns?: string[];
  records: Array<{ _row_index: number; [key: string]: unknown }>;
  count: number;
}

export interface TablePreviewResponse {
  table_name: string;
  columns: string[];
  rows: Array<Record<string, unknown>>;
  total_clean: number;
}

export async function listLoadedTables(): Promise<TablesListResponse> {
  const res = await fetch(`${BASE_URL}/tables`);
  if (!res.ok) throw new Error('Failed to fetch loaded tables');
  return res.json();
}

export async function setPrimaryTable(tableName: string): Promise<{ message: string; primary_table: string }> {
  const res = await fetch(`${BASE_URL}/tables/${encodeURIComponent(tableName)}/primary`, { method: 'POST' });
  if (!res.ok) throw new Error('Failed to switch primary table');
  return res.json();
}

export async function deleteTable(tableName: string): Promise<{ message: string; remaining_tables: string[] }> {
  const res = await fetch(`${BASE_URL}/tables/${encodeURIComponent(tableName)}`, { method: 'DELETE' });
  if (!res.ok) throw new Error('Failed to delete table');
  return res.json();
}

export async function renameTable(
  tableName: string,
  newName: string
): Promise<{ message: string; old_name: string; new_name: string }> {
  const res = await fetch(`${BASE_URL}/tables/${encodeURIComponent(tableName)}/rename`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ new_name: newName }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to rename table' }));
    throw new Error(err.detail || 'Failed to rename table');
  }
  return res.json();
}

export async function getTableSchema(tableName: string): Promise<TableSchemaDetail> {
  const res = await fetch(`${BASE_URL}/tables/${encodeURIComponent(tableName)}/schema`);
  if (!res.ok) throw new Error('Failed to fetch table schema');
  return res.json();
}

export async function updateTableValidation(
  tableName: string,
  requiredColumns: string[]
): Promise<{ message: string; clean_rows: number; quarantine_rows: number }> {
  const res = await fetch(`${BASE_URL}/tables/${encodeURIComponent(tableName)}/validation`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ required_columns: requiredColumns }),
  });
  if (!res.ok) throw new Error('Failed to update validation rules');
  return res.json();
}

export async function getTableQuarantine(tableName: string): Promise<TableQuarantineResponse> {
  const res = await fetch(`${BASE_URL}/tables/${encodeURIComponent(tableName)}/quarantine`);
  if (!res.ok) throw new Error('Failed to fetch table quarantine rows');
  return res.json();
}

export async function repairTableQuarantine(
  tableName: string,
  repairs: Array<{ row_index: number; updated_fields: Record<string, unknown> }>
): Promise<{ message: string; total_rows: number; clean_rows: number; quarantine_rows: number }> {
  const res = await fetch(`${BASE_URL}/tables/${encodeURIComponent(tableName)}/quarantine/repair`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ repairs }),
  });
  if (!res.ok) throw new Error('Failed to repair table records');
  return res.json();
}

export async function getTablePreview(tableName: string): Promise<TablePreviewResponse> {
  const res = await fetch(`${BASE_URL}/tables/${encodeURIComponent(tableName)}/preview`);
  if (!res.ok) throw new Error('Failed to fetch table preview');
  return res.json();
}

export function getTableExportUrl(tableName: string): string {
  return `${BASE_URL}/tables/${encodeURIComponent(tableName)}/export`;
}

export async function exportFullSchemaJson(): Promise<Record<string, unknown>> {
  const res = await fetch(`${BASE_URL}/schema/export`);
  if (!res.ok) throw new Error('Failed to export schema JSON');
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
