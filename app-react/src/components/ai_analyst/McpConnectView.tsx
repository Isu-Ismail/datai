import React, { useState } from 'react';
import { Check, Copy, Plug, Radio, Terminal } from 'lucide-react';
import type { McpActivityItem, McpStatusResponse } from '../../services/api';

interface McpConnectViewProps {
  wsConnected: boolean;
  mcpStatus: McpStatusResponse | null;
  mcpActivities: McpActivityItem[];
}

export const McpConnectView: React.FC<McpConnectViewProps> = ({
  wsConnected,
  mcpStatus,
  mcpActivities,
}) => {
  const [copiedConfig, setCopiedConfig] = useState(false);
  const sseUrl = mcpStatus?.sse_url || 'http://127.0.0.1:8000/mcp/sse';
  const httpUrl = mcpStatus?.http_url || 'http://127.0.0.1:8000/mcp';
  const activityItems = mcpActivities.length > 0 ? mcpActivities : mcpStatus?.activity_log || [];

  return (
    <div className="flex-1 min-h-0 overflow-y-auto p-4 space-y-4 scrollbar-thin scrollbar-thumb-slate-200">
      <div className="bg-blue-50/70 border border-blue-200 text-slate-900 rounded-xl p-3.5 shadow-2xs flex flex-col gap-2">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Plug className="w-4 h-4 text-blue-600" />
            <span className="text-xs font-bold">MCP Server & Live Sync</span>
          </div>
          <span className="inline-flex items-center gap-1.5 text-[10px] font-semibold px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200">
            <span className={`w-1.5 h-1.5 rounded-full ${wsConnected ? 'bg-emerald-500 animate-pulse' : 'bg-amber-500'}`} />
            {wsConnected ? 'WebSocket Live' : 'Connecting WS...'}
          </span>
        </div>
        <p className="text-[11px] text-slate-600 leading-relaxed">
          Connect your local <strong className="text-slate-900">Gemini</strong>,{' '}
          <strong className="text-slate-900">Antigravity</strong>, or{' '}
          <strong className="text-slate-900">Claude</strong> agent directly to DuckDB. Updates pushed via MCP render live on the dashboard.
        </p>
      </div>

      <div className="bg-slate-50 border border-slate-200 rounded-xl p-3 space-y-2">
        <div className="text-[11px] font-bold text-slate-700 uppercase tracking-wider">
          Connection Endpoints
        </div>
        <div className="space-y-1.5">
          <div className="bg-white border border-slate-200 rounded-lg px-2.5 py-1.5 flex items-center justify-between gap-2">
            <div className="min-w-0">
              <span className="text-[10px] font-semibold text-blue-600 block">SSE Transport</span>
              <code className="text-[11px] font-mono text-slate-800 truncate block">{sseUrl}</code>
            </div>
            <button
              onClick={() => navigator.clipboard.writeText(sseUrl)}
              className="text-slate-400 hover:text-slate-700 p-1 cursor-pointer"
              title="Copy SSE URL"
            >
              <Copy className="w-3.5 h-3.5" />
            </button>
          </div>
          <div className="bg-white border border-slate-200 rounded-lg px-2.5 py-1.5 flex items-center justify-between gap-2">
            <div className="min-w-0">
              <span className="text-[10px] font-semibold text-indigo-600 block">Streamable HTTP</span>
              <code className="text-[11px] font-mono text-slate-800 truncate block">{httpUrl}</code>
            </div>
            <button
              onClick={() => navigator.clipboard.writeText(httpUrl)}
              className="text-slate-400 hover:text-slate-700 p-1 cursor-pointer"
              title="Copy HTTP URL"
            >
              <Copy className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </div>

      <div className="bg-slate-50 rounded-xl overflow-hidden border border-slate-200 shadow-2xs">
        <div className="flex items-center justify-between px-3 py-1.5 bg-white border-b border-slate-200">
          <span className="text-[10px] font-mono text-slate-700 font-semibold">mcp_config.json</span>
          <button
            onClick={() => {
              const cfg = JSON.stringify({ mcpServers: { datai: { url: sseUrl } } }, null, 2);
              navigator.clipboard.writeText(cfg);
              setCopiedConfig(true);
              setTimeout(() => setCopiedConfig(false), 1800);
            }}
            className="flex items-center gap-1 text-[10px] text-slate-500 hover:text-slate-900 cursor-pointer"
          >
            {copiedConfig ? <Check className="w-3 h-3 text-emerald-600" /> : <Copy className="w-3 h-3" />}
            <span>{copiedConfig ? 'Copied' : 'Copy Config'}</span>
          </button>
        </div>
        <pre className="p-3 text-[11px] font-mono text-slate-800 overflow-x-auto leading-relaxed">
{`{
  "mcpServers": {
    "datai": {
      "url": "${sseUrl}"
    }
  }
}`}
        </pre>
      </div>

      <div className="bg-slate-50 border border-slate-200 rounded-xl p-3 space-y-2">
        <div className="text-[11px] font-bold text-slate-700 uppercase tracking-wider flex items-center gap-1.5">
          <Terminal className="w-3.5 h-3.5 text-slate-500" />
          <span>Available MCP Tools</span>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {(mcpStatus?.tools || ['get_table_schema', 'execute_duckdb_sql', 'push_dashboard_update']).map((t) => (
            <span
              key={t}
              className="bg-white border border-slate-200 text-slate-700 text-[10px] font-mono font-semibold px-2 py-1 rounded-md shadow-2xs"
            >
              {t}
            </span>
          ))}
        </div>
      </div>

      <div className="space-y-2">
        <div className="text-[11px] font-bold text-slate-700 uppercase tracking-wider flex items-center gap-1.5">
          <Radio className="w-3.5 h-3.5 text-emerald-600" />
          <span>Live Agent Activity</span>
        </div>
        {activityItems.length === 0 ? (
          <div className="bg-slate-50 border border-dashed border-slate-200 rounded-xl p-4 text-center text-xs text-slate-400">
            Waiting for external MCP tool calls...
          </div>
        ) : (
          <div className="space-y-1.5">
            {activityItems.map((act) => (
              <div
                key={act.id}
                className="bg-white border border-slate-200 rounded-lg p-2.5 text-[11px] shadow-2xs"
              >
                <div className="flex items-center justify-between mb-1">
                  <span className="font-mono font-bold text-blue-600">{act.tool}</span>
                  <span className="text-[10px] text-slate-400 font-mono">
                    {act.timestamp} · {act.latency_ms}ms
                  </span>
                </div>
                <p className="text-slate-600 truncate" title={act.detail}>
                  {act.detail}
                </p>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
