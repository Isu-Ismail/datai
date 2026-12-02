import { BASE_URL } from './client';

export interface AgentToolCallStep {
  tool: string;
  ok: boolean;
}

export interface AgentProviderOption {
  id: string;
  name: string;
  kind: 'builtin' | 'acp';
  has_key: boolean;
}

export interface AcpConnectorInfo {
  id: string;
  name: string;
  command: string;
  args: string[];
  custom?: boolean;
}

export interface ChatSessionSummary {
  id: string;
  user_id: number;
  title: string;
  provider: string;
  summary: string;
  total_input_tokens: number;
  total_output_tokens: number;
  message_count?: number;
  created_at: string;
  updated_at: string;
}

export interface ChatSessionMessage {
  id: number;
  session_id: string;
  role: 'user' | 'assistant';
  content: string;
  sql?: string | null;
  tool_calls?: AgentToolCallStep[];
  input_tokens: number;
  output_tokens: number;
  latency_ms: number;
  created_at: string;
}

export interface ChatAttachment {
  id: string;
  filename: string;
  kind: 'image' | 'document';
  mime_type: string;
  base64_data: string;
  size_bytes: number;
  extracted_text: string;
}

export interface ChatResponse {
  session_id?: string | null;
  insight: string;
  suggestions?: string[];
  sql: string;
  tool_calls?: AgentToolCallStep[];
  latency: string;
  latency_ms?: number;
  provider_used?: string;
  key_status?: 'valid' | 'invalid_or_missing' | 'heuristic';
  input_tokens?: number;
  output_tokens?: number;
  data: Array<Record<string, unknown>>;
}

export interface QueryResponse {
  columns: string[];
  rows: Array<Record<string, unknown>>;
  row_count: number;
  displayed_count: number;
  latency_ms: number;
}

export type ScratchpadBlockType = 'heading' | 'text' | 'table_sql';

export interface ScratchpadBlock {
  id: string;
  type: ScratchpadBlockType;
  title: string;
  content: string;
  sheet_name?: string;
  resolved_sql?: string;
  masked_sql?: string | null;
  warnings?: string[];
  columns?: string[];
  rows?: Record<string, unknown>[];
  total_rows?: number;
  error?: string;
}

export interface ScratchpadResponse {
  title: string;
  blocks: ScratchpadBlock[];
}

export async function uploadChatAttachment(file: File): Promise<ChatAttachment> {
  const formData = new FormData();
  formData.append('file', file);
  const res = await fetch(`${BASE_URL}/chat/attachments`, {
    method: 'POST',
    credentials: 'include',
    body: formData,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to upload attachment' }));
    throw new Error(err.detail || 'Failed to upload attachment');
  }
  const data = await res.json();
  return data.attachment;
}

export async function sendCopilotChat(
  message: string,
  provider: string = 'gemini',
  sessionId?: string | null,
  attachments?: ChatAttachment[]
): Promise<ChatResponse> {
  const res = await fetch(`${BASE_URL}/chat`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      message,
      provider,
      session_id: sessionId || null,
      attachments: attachments || [],
    }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to execute AI chat' }));
    throw new Error(err.detail || 'Failed to execute AI chat');
  }
  return res.json();
}

export type ChatStreamEvent =
  | { type: 'thought'; text: string }
  | { type: 'delta'; text: string }
  | { type: 'tool'; id: string; tool: string; status: string; ok?: boolean | null; detail?: string }
  | { type: 'done'; result: ChatResponse }
  | { type: 'error'; detail: string };

export async function sendCopilotChatStream(
  message: string,
  provider: string = 'gemini',
  sessionId?: string | null,
  attachments?: ChatAttachment[],
  onEvent?: (ev: ChatStreamEvent) => void,
  signal?: AbortSignal
): Promise<ChatResponse> {
  const res = await fetch(`${BASE_URL}/chat/stream`, {
    method: 'POST',
    credentials: 'include',
    signal,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      message,
      provider,
      session_id: sessionId || null,
      attachments: attachments || [],
    }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to execute AI chat' }));
    throw new Error(err.detail || 'Failed to execute AI chat');
  }
  if (!res.body) {
    throw new Error('Streaming response body unavailable');
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let finalResult: ChatResponse | null = null;

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let nlIdx = buffer.indexOf('\n');
    while (nlIdx !== -1) {
      const line = buffer.slice(0, nlIdx).trim();
      buffer = buffer.slice(nlIdx + 1);
      if (line) {
        const ev = JSON.parse(line) as ChatStreamEvent;
        if (ev.type === 'error') {
          throw new Error(ev.detail || 'AI stream error');
        }
        if (ev.type === 'done') {
          finalResult = ev.result;
        }
        onEvent?.(ev);
      }
      nlIdx = buffer.indexOf('\n');
    }
  }
  if (!finalResult) {
    throw new Error('Stream ended before final response');
  }
  return finalResult;
}

export async function listAgentProviders(): Promise<{
  providers: AgentProviderOption[];
  acp_agents?: AcpConnectorInfo[];
  active_profile: string;
  persistent_chat_enabled: boolean;
}> {
  const res = await fetch(`${BASE_URL}/agent/providers`, { credentials: 'include' });
  if (!res.ok) throw new Error('Failed to load agent providers');
  return res.json();
}

export async function addAcpConnector(params: {
  id: string;
  name: string;
  command: string;
  args: string[];
}): Promise<{ connector: AcpConnectorInfo; acp_agents: AcpConnectorInfo[] }> {
  const res = await fetch(`${BASE_URL}/agent/acp`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to add ACP connector' }));
    throw new Error(err.detail || 'Failed to add ACP connector');
  }
  return res.json();
}

export async function deleteAcpConnector(connectorId: string): Promise<{ acp_agents: AcpConnectorInfo[] }> {
  const res = await fetch(`${BASE_URL}/agent/acp/${encodeURIComponent(connectorId)}`, {
    method: 'DELETE',
    credentials: 'include',
  });
  if (!res.ok) throw new Error('Failed to delete ACP connector');
  return res.json();
}

export async function listChatSessions(): Promise<{
  persistent: boolean;
  sessions: ChatSessionSummary[];
}> {
  const res = await fetch(`${BASE_URL}/chat/sessions`, { credentials: 'include' });
  if (!res.ok) throw new Error('Failed to load chat sessions');
  return res.json();
}

export async function getChatSession(sessionId: string): Promise<{
  session: ChatSessionSummary & { messages: ChatSessionMessage[] };
}> {
  const res = await fetch(`${BASE_URL}/chat/sessions/${encodeURIComponent(sessionId)}`, {
    credentials: 'include',
  });
  if (!res.ok) throw new Error('Failed to load chat session');
  return res.json();
}

export async function deleteChatSession(sessionId: string): Promise<void> {
  const res = await fetch(`${BASE_URL}/chat/sessions/${encodeURIComponent(sessionId)}`, {
    method: 'DELETE',
    credentials: 'include',
  });
  if (!res.ok) throw new Error('Failed to delete chat session');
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

export async function getScratchpad(): Promise<ScratchpadResponse> {
  const res = await fetch(`${BASE_URL}/scratchpad`);
  if (!res.ok) throw new Error('Failed to load Scratchpad');
  return res.json();
}

export async function saveScratchpad(params: {
  title: string;
  blocks: Array<{ id?: string; type: ScratchpadBlockType; title: string; content: string; sheet_name?: string }>;
}): Promise<ScratchpadResponse> {
  const res = await fetch(`${BASE_URL}/scratchpad`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  if (!res.ok) throw new Error('Failed to save Scratchpad');
  return res.json();
}

export async function clearScratchpad(): Promise<ScratchpadResponse> {
  const res = await fetch(`${BASE_URL}/scratchpad`, { method: 'DELETE' });
  if (!res.ok) throw new Error('Failed to clear Scratchpad');
  return res.json();
}

export async function exportScratchpad(params: {
  layout: 'same_sheet' | 'separate_sheets';
  include_assets: boolean;
  image_mode?: 'link' | 'embed' | 'placeholder';
}): Promise<{ blob: Blob; filename: string }> {
  const res = await fetch(`${BASE_URL}/scratchpad/export`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Scratchpad export failed' }));
    throw new Error(err.detail || 'Scratchpad export failed');
  }
  const cd = res.headers.get('Content-Disposition') || '';
  const match = cd.match(/filename=([^;]+)/i);
  const filename = match ? match[1].trim() : 'datai_scratchpad_report.xlsx';
  const blob = await res.blob();
  return { blob, filename };
}

export interface ScratchpadSummary {
  id: string;
  title: string;
  blocks_count: number;
  is_active: boolean;
}

export interface ScratchpadNamedResponse extends ScratchpadResponse {
  active_scratchpad_id: string;
  scratchpads: ScratchpadSummary[];
}

export async function listScratchpads(): Promise<{
  active_scratchpad_id: string;
  scratchpads: ScratchpadSummary[];
}> {
  const res = await fetch(`${BASE_URL}/scratchpads`, { credentials: 'include' });
  if (!res.ok) throw new Error('Failed to list Scratchpads');
  return res.json();
}

export async function saveNamedScratchpad(params: {
  name: string;
  title?: string;
  blocks?: Array<{ id?: string; type: ScratchpadBlockType; title: string; content: string; sheet_name?: string }>;
}): Promise<ScratchpadNamedResponse> {
  const res = await fetch(`${BASE_URL}/scratchpads`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  if (!res.ok) throw new Error('Failed to save named Scratchpad');
  return res.json();
}

export async function activateScratchpad(spId: string): Promise<ScratchpadNamedResponse> {
  const res = await fetch(`${BASE_URL}/scratchpads/${encodeURIComponent(spId)}/activate`, {
    method: 'POST',
    credentials: 'include',
  });
  if (!res.ok) throw new Error('Failed to switch Scratchpad');
  return res.json();
}

export async function deleteScratchpad(spId: string): Promise<ScratchpadNamedResponse> {
  const res = await fetch(`${BASE_URL}/scratchpads/${encodeURIComponent(spId)}`, {
    method: 'DELETE',
    credentials: 'include',
  });
  if (!res.ok) throw new Error('Failed to delete Scratchpad');
  return res.json();
}
