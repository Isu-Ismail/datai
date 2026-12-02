import type { AgentToolCallStep, McpActivityItem } from '../../services/api';

export interface LiveToolStep {
  id: string;
  tool: string;
  status: string;
  ok?: boolean | null;
  detail?: string;
}

export interface LiveStreamState {
  thought: string;
  tools: LiveToolStep[];
  text: string;
}

export interface Message {
  id: string;
  sender: 'user' | 'assistant';
  text?: string;
  attachments?: string[];
  thinking?: string;
  insight?: string;
  suggestions?: string[];
  sql?: string;
  tool_calls?: AgentToolCallStep[];
  latency?: string;
  latency_ms?: number;
  provider_used?: string;
  key_status?: 'valid' | 'invalid_or_missing' | 'heuristic';
  input_tokens?: number;
  output_tokens?: number;
}

export interface AiAnalystPanelProps {
  isOpen: boolean;
  onToggleOpen: () => void;
  onPinWidget?: (sql: string, title: string, insight?: string) => Promise<void> | void;
  wsConnected?: boolean;
  mcpActivities?: McpActivityItem[];
}

export const STARTER_PROMPTS = [
  { label: 'Summary', prompt: 'Summarize the loaded dataset and key metrics' },
  { label: 'Top Volume', prompt: 'Which categories drive the highest volume?' },
  { label: 'Quality Audit', prompt: 'What are the primary causes for quarantined rows?' },
  { label: 'Top 5', prompt: 'Show top 5 records by highest values' },
];

export function formatDuration(latencyMs?: number, fallback?: string): string {
  let ms = latencyMs;
  if (ms === undefined && fallback) {
    const m = /(\d+)/.exec(fallback);
    if (m) ms = Number(m[1]);
  }
  if (ms === undefined || Number.isNaN(ms)) return fallback || '1s';
  if (ms < 1000) return `${ms}ms`;
  const totalSec = Math.round(ms / 1000);
  if (totalSec < 60) return `${totalSec}s`;
  const mins = Math.floor(totalSec / 60);
  const secs = totalSec % 60;
  return secs > 0 ? `${mins}m ${secs}s` : `${mins}m`;
}
