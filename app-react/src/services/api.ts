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

export interface ExactSheetCell {
  col: string;
  value: unknown;
  is_bold: boolean;
  bg_color: string | null;
  col_span: number;
  row_span: number;
  is_merged_child: boolean;
}

export interface ExactSheetRow {
  row_number: number;
  role: string;
  cells: ExactSheetCell[];
}

export interface CleanedTablePreview {
  table_name: string;
  title: string;
  row_count: number;
  columns: string[];
  unit: string;
  preview: Array<Record<string, unknown>>;
}

export interface SheetInspectionResponse {
  staging_id: string;
  mode: 'replace' | 'append';
  filename: string;
  sheets: string[];
  active_sheet: string;
  is_messy_or_matrix: boolean;
  total_rows: number;
  total_cols: number;
  exact_grid: {
    col_letters: string[];
    rows: ExactSheetRow[];
  };
  cleaned_tables: CleanedTablePreview[];
}

export async function inspectSpreadsheet(
  file: File,
  mode: 'replace' | 'append' = 'replace',
  sheetName?: string
): Promise<SheetInspectionResponse> {
  const formData = new FormData();
  formData.append('file', file);
  formData.append('mode', mode);
  if (sheetName) formData.append('sheet_name', sheetName);

  const res = await fetch(`${BASE_URL}/upload/inspect`, {
    method: 'POST',
    body: formData,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to inspect file' }));
    throw new Error(err.detail || 'Failed to inspect file');
  }
  return res.json();
}

export async function getStagedSheet(
  stagingId: string,
  sheetName: string
): Promise<SheetInspectionResponse> {
  const res = await fetch(
    `${BASE_URL}/upload/staged/${encodeURIComponent(stagingId)}?sheet_name=${encodeURIComponent(sheetName)}`
  );
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to load sheet tab' }));
    throw new Error(err.detail || 'Failed to load sheet tab');
  }
  return res.json();
}

export async function confirmStagedUpload(params: {
  staging_id: string;
  strategy: 'cleaned' | 'raw' | 'all_sheets';
  selected_tables?: string[];
  mode?: 'replace' | 'append';
}): Promise<SummaryResponse> {
  const res = await fetch(`${BASE_URL}/upload/confirm`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to confirm upload' }));
    throw new Error(err.detail || 'Failed to confirm upload');
  }
  return res.json();
}

export async function cancelStagedUpload(stagingId: string): Promise<void> {
  await fetch(`${BASE_URL}/upload/staged/${encodeURIComponent(stagingId)}`, {
    method: 'DELETE',
  }).catch(() => {});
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
  head_commit_id?: string;
  commits_count?: number;
}

export interface TableRelationship {
  id: string;
  from_table: string;
  from_col: string;
  to_table: string;
  to_col: string;
  match_pct: number;
  source: 'auto' | 'manual';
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

export interface TableVersionCommit {
  commit_id: string;
  timestamp: string;
  author: string;
  summary: string;
  op_type: string;
  row_count: number;
  clean_rows: number;
  quarantine_rows: number;
  is_active: boolean;
}

export interface TableHistoryResponse {
  table_name: string;
  head_commit_id: string;
  commits_count: number;
  versions: TableVersionCommit[];
}

export async function getTableHistory(tableName: string): Promise<TableHistoryResponse> {
  const res = await fetch(`${BASE_URL}/tables/${encodeURIComponent(tableName)}/history`);
  if (!res.ok) throw new Error('Failed to fetch table history');
  return res.json();
}

export async function checkoutTableVersion(
  tableName: string,
  commitId: string
): Promise<{ message: string; table_name: string; head_commit_id: string }> {
  const res = await fetch(
    `${BASE_URL}/tables/${encodeURIComponent(tableName)}/checkout/${encodeURIComponent(commitId)}`,
    { method: 'POST' }
  );
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Checkout failed' }));
    throw new Error(err.detail || 'Checkout failed');
  }
  return res.json();
}

export async function deduplicateTable(
  tableName: string,
  keyColumns: string[],
  strategy: 'exact' | 'most_complete' | 'coalesce_merge' | 'quarantine_conflicts'
): Promise<{ message: string; table_name: string }> {
  const res = await fetch(`${BASE_URL}/tables/${encodeURIComponent(tableName)}/deduplicate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ key_columns: keyColumns, strategy }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Deduplication failed' }));
    throw new Error(err.detail || 'Deduplication failed');
  }
  return res.json();
}

export async function exportTablesBundle(params: {
  tables: string[];
  scope: 'clean' | 'all' | 'raw';
  format: 'xlsx' | 'separate';
}): Promise<{ blob: Blob; filename: string }> {
  const res = await fetch(`${BASE_URL}/tables/export-bundle`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Export failed' }));
    throw new Error(err.detail || 'Export failed');
  }
  const cd = res.headers.get('Content-Disposition') || '';
  const match = cd.match(/filename=([^;]+)/i);
  const filename = match ? match[1].trim() : params.format === 'xlsx' ? 'datai_export.xlsx' : 'datai_export.csv';
  const blob = await res.blob();
  return { blob, filename };
}

export type MaskStrategy = 'none' | 'entity' | 'pattern_id' | 'email' | 'phone' | 'date_shift';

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
  tables: Record<string, AirlockColumnRule[]>;
  masked_token_count: number;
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

export async function createRelationship(params: {
  from_table: string;
  from_col: string;
  to_table: string;
  to_col: string;
}): Promise<{ relationships: TableRelationship[] }> {
  const res = await fetch(`${BASE_URL}/relationships`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to create link' }));
    throw new Error(err.detail || 'Failed to create link');
  }
  return res.json();
}

export async function updateRelationship(
  relId: string,
  params: {
    from_table: string;
    from_col: string;
    to_table: string;
    to_col: string;
  }
): Promise<{ relationships: TableRelationship[] }> {
  const res = await fetch(`${BASE_URL}/relationships/${encodeURIComponent(relId)}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to update link' }));
    throw new Error(err.detail || 'Failed to update link');
  }
  return res.json();
}

export async function deleteRelationship(relId: string): Promise<{ relationships: TableRelationship[] }> {
  const res = await fetch(`${BASE_URL}/relationships/${encodeURIComponent(relId)}`, {
    method: 'DELETE',
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to delete link' }));
    throw new Error(err.detail || 'Failed to delete link');
  }
  return res.json();
}
