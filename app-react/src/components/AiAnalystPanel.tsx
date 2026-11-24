import React, { useState, useRef, useEffect } from 'react';
import {
  Sparkles,
  Bot,
  Pin,
  ArrowRight,
  ArrowUp,
  Check,
  ChevronDown,
  PanelRightClose,
  PanelRightOpen,
  Copy,
  Trash2,
  KeyRound,
  Plug,
  Terminal,
  Radio,
} from 'lucide-react';
import { sendCopilotChat, getMcpStatus } from '../services/api';
import type { McpActivityItem, McpStatusResponse } from '../services/api';

interface Message {
  id: string;
  sender: 'user' | 'assistant';
  text?: string;
  insight?: string;
  sql?: string;
  latency?: string;
  provider_used?: string;
  key_status?: 'valid' | 'invalid_or_missing' | 'heuristic';
}

interface AiAnalystPanelProps {
  isOpen: boolean;
  onToggleOpen: () => void;
  onPinWidget?: (sql: string, title: string, insight?: string) => Promise<void> | void;
  wsConnected?: boolean;
  mcpActivities?: McpActivityItem[];
}

const STARTER_PROMPTS = [
  'Which categories drive the highest volume?',
  'Summarize average metrics across clean data',
  'What are the primary causes for quarantined rows?',
  'Show top 5 records by highest values',
];

export const AiAnalystPanel: React.FC<AiAnalystPanelProps> = ({
  isOpen,
  onToggleOpen,
  onPinWidget,
  wsConnected = false,
  mcpActivities = [],
}) => {
  const [provider, setProvider] = useState<'gemini' | 'heuristic' | 'mcp'>('gemini');
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [pinnedId, setPinnedId] = useState<string | null>(null);
  const [copiedSqlId, setCopiedSqlId] = useState<string | null>(null);
  const [mcpStatus, setMcpStatus] = useState<McpStatusResponse | null>(null);
  const [copiedConfig, setCopiedConfig] = useState(false);

  // Default messages cleared: starts with empty conversation
  const [messages, setMessages] = useState<Message[]>([]);
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (provider === 'mcp') {
      getMcpStatus()
        .then(setMcpStatus)
        .catch(() => {});
    }
  }, [provider]);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages, loading]);

  const handleSend = async (queryText?: string) => {
    const textToSend = (queryText || input).trim();
    if (!textToSend || loading) return;

    const userMsg: Message = {
      id: `u-${Date.now()}`,
      sender: 'user',
      text: textToSend,
    };

    setMessages((prev) => [...prev, userMsg]);
    setInput('');
    setLoading(true);

    try {
      const resp = await sendCopilotChat(textToSend, provider);
      const botMsg: Message = {
        id: `b-${Date.now()}`,
        sender: 'assistant',
        insight: resp.insight,
        sql: resp.sql,
        latency: resp.latency || '8 ms',
        provider_used: resp.provider_used || 'Gemini 2.5',
        key_status: resp.key_status,
      };
      setMessages((prev) => [...prev, botMsg]);
    } catch (err: unknown) {
      const botMsg: Message = {
        id: `b-${Date.now()}`,
        sender: 'assistant',
        insight: `Error querying DuckDB: ${err instanceof Error ? err.message : 'Unknown error'}`,
        sql: 'SELECT * FROM clean_data LIMIT 10;',
        latency: '0 ms',
        key_status: 'invalid_or_missing',
      };
      setMessages((prev) => [...prev, botMsg]);
    } finally {
      setLoading(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  const handleCopySql = (id: string, sqlText: string) => {
    navigator.clipboard.writeText(sqlText);
    setCopiedSqlId(id);
    setTimeout(() => setCopiedSqlId(null), 2000);
  };

  const handlePin = async (id: string, sqlText: string, insight?: string) => {
    setPinnedId(id);
    if (onPinWidget) {
      let title = 'AI Insight';
      if (insight) {
        const firstSentence = insight.split('.')[0].replace(/^(The query|This query|It)\s+/i, '');
        title = firstSentence.length > 35 ? firstSentence.slice(0, 35) + '...' : firstSentence;
      }
      await onPinWidget(sqlText, title, insight);
    }
  };

  const handleClearChat = () => {
    setMessages([]);
  };

  // If collapsed, display sleek vertical dock rail (VS Code style)
  if (!isOpen) {
    return (
      <div className="bg-white border border-[#E2E8F0] rounded-2xl p-2 shadow-2xs flex flex-col items-center justify-between h-full w-12 transition-all">
        <button
          onClick={onToggleOpen}
          title="Open AI Analyst Panel"
          className="w-8 h-8 rounded-xl bg-blue-50 border border-blue-100 flex items-center justify-center text-blue-600 hover:bg-blue-100 transition-colors cursor-pointer shadow-2xs"
        >
          <PanelRightOpen className="w-4 h-4" />
        </button>

        <div className="flex-1 flex items-center justify-center py-6">
          <span
            onClick={onToggleOpen}
            className="text-[11px] font-bold text-slate-400 hover:text-blue-600 cursor-pointer tracking-wider uppercase select-none transition-colors"
            style={{ writingMode: 'vertical-rl', transform: 'rotate(180deg)' }}
          >
            AI Analyst
          </span>
        </div>

        <button
          onClick={onToggleOpen}
          className="w-7 h-7 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 flex items-center justify-center transition-colors cursor-pointer"
        >
          <Bot className="w-4 h-4" />
        </button>
      </div>
    );
  }

  return (
    <div className="bg-white border border-[#E2E8F0] rounded-2xl shadow-2xs flex flex-col h-full w-full overflow-hidden transition-all">
      {/* 1. Pinned Top Header (VS Code style) */}
      <div className="shrink-0 p-3.5 border-b border-[#F1F5F9] flex items-center justify-between bg-white z-10">
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-lg bg-blue-50 border border-blue-100 flex items-center justify-center text-blue-600 shrink-0">
            <Bot className="w-4 h-4" />
          </div>
          <div>
            <h2 className="text-sm font-bold text-[#0F172A] flex items-center gap-1.5">
              <span>AI Analyst</span>
            </h2>
            <div className="flex items-center gap-1.5 text-[11px] text-[#64748B]">
              <span>50-row feeder</span>
              <span>·</span>
              <span className="inline-flex items-center gap-1 text-[#059669] font-medium">
                <span className="w-1.5 h-1.5 rounded-full bg-[#10B981] animate-pulse"></span>
                In-Memory DuckDB
              </span>
            </div>
          </div>
        </div>

        {/* Header Right Actions */}
        <div className="flex items-center gap-1.5">
          {messages.length > 0 && (
            <button
              onClick={handleClearChat}
              title="Clear conversation"
              className="p-1.5 text-slate-400 hover:text-slate-700 hover:bg-slate-100 rounded-lg transition-colors cursor-pointer"
            >
              <Trash2 className="w-3.5 h-3.5" />
            </button>
          )}

          <div className="relative">
            <select
              value={provider}
              onChange={(e) => setProvider(e.target.value as 'gemini' | 'heuristic' | 'mcp')}
              className="appearance-none bg-slate-50 hover:bg-slate-100 border border-slate-200 text-[#0F172A] text-[11px] font-semibold py-1 pl-2 pr-5 rounded-lg cursor-pointer focus:outline-none focus:ring-1 focus:ring-blue-500 transition-colors"
            >
              <option value="gemini">Google Gemini</option>
              <option value="heuristic">Heuristic SQL</option>
              <option value="mcp">MCP Server (Agent)</option>
            </select>
            <ChevronDown className="w-3 h-3 text-slate-400 absolute right-1.5 top-2 pointer-events-none" />
          </div>

          <button
            onClick={onToggleOpen}
            title="Collapse AI Panel"
            className="p-1.5 text-slate-400 hover:text-slate-700 hover:bg-slate-100 rounded-lg transition-colors cursor-pointer"
          >
            <PanelRightClose className="w-4 h-4" />
          </button>
        </div>
      </div>

      {provider === 'mcp' ? (
        /* MCP Server Configuration & Live Activity Stream */
        <div className="flex-1 min-h-0 overflow-y-auto p-4 space-y-4 scrollbar-thin scrollbar-thumb-slate-200">
          {/* Status Banner */}
          <div className="bg-slate-900 text-white rounded-xl p-3.5 shadow-sm flex flex-col gap-2">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Plug className="w-4 h-4 text-blue-400" />
                <span className="text-xs font-bold">MCP Server & Live Sync</span>
              </div>
              <span className="inline-flex items-center gap-1.5 text-[10px] font-semibold px-2 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 border border-emerald-500/30">
                <span className={`w-1.5 h-1.5 rounded-full ${wsConnected ? 'bg-emerald-400 animate-pulse' : 'bg-amber-400'}`}></span>
                {wsConnected ? 'WebSocket Live' : 'Connecting WS...'}
              </span>
            </div>
            <p className="text-[11px] text-slate-300 leading-relaxed">
              Connect your local <strong className="text-white">Gemini Pro</strong>, <strong className="text-white">Antigravity</strong>, or <strong className="text-white">Claude</strong> agent directly to in-memory DuckDB. Updates pushed via MCP render live on the dashboard.
            </p>
          </div>

          {/* Endpoint URLs */}
          <div className="bg-slate-50 border border-slate-200 rounded-xl p-3 space-y-2">
            <div className="text-[11px] font-bold text-slate-700 uppercase tracking-wider">
              Connection Endpoints
            </div>
            <div className="space-y-1.5">
              <div className="bg-white border border-slate-200 rounded-lg px-2.5 py-1.5 flex items-center justify-between gap-2">
                <div className="min-w-0">
                  <span className="text-[10px] font-semibold text-blue-600 block">SSE Transport</span>
                  <code className="text-[11px] font-mono text-slate-800 truncate block">
                    {mcpStatus?.sse_url || 'http://127.0.0.1:8000/mcp/sse'}
                  </code>
                </div>
                <button
                  onClick={() => navigator.clipboard.writeText(mcpStatus?.sse_url || 'http://127.0.0.1:8000/mcp/sse')}
                  className="text-slate-400 hover:text-slate-700 p-1 cursor-pointer"
                  title="Copy SSE URL"
                >
                  <Copy className="w-3.5 h-3.5" />
                </button>
              </div>
              <div className="bg-white border border-slate-200 rounded-lg px-2.5 py-1.5 flex items-center justify-between gap-2">
                <div className="min-w-0">
                  <span className="text-[10px] font-semibold text-indigo-600 block">Streamable HTTP</span>
                  <code className="text-[11px] font-mono text-slate-800 truncate block">
                    {mcpStatus?.http_url || 'http://127.0.0.1:8000/mcp'}
                  </code>
                </div>
                <button
                  onClick={() => navigator.clipboard.writeText(mcpStatus?.http_url || 'http://127.0.0.1:8000/mcp')}
                  className="text-slate-400 hover:text-slate-700 p-1 cursor-pointer"
                  title="Copy HTTP URL"
                >
                  <Copy className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          </div>

          {/* Copyable Client Config JSON */}
          <div className="bg-[#0F172A] rounded-xl overflow-hidden border border-slate-800 shadow-xs">
            <div className="flex items-center justify-between px-3 py-1.5 bg-[#1E293B] border-b border-slate-700/60">
              <span className="text-[10px] font-mono text-slate-300 font-semibold">mcp_config.json</span>
              <button
                onClick={() => {
                  const cfg = JSON.stringify({
                    mcpServers: {
                      datai: {
                        url: mcpStatus?.sse_url || 'http://127.0.0.1:8000/mcp/sse',
                      },
                    },
                  }, null, 2);
                  navigator.clipboard.writeText(cfg);
                  setCopiedConfig(true);
                  setTimeout(() => setCopiedConfig(false), 1800);
                }}
                className="flex items-center gap-1 text-[10px] text-slate-300 hover:text-white cursor-pointer"
              >
                {copiedConfig ? <Check className="w-3 h-3 text-emerald-400" /> : <Copy className="w-3 h-3" />}
                <span>{copiedConfig ? 'Copied' : 'Copy Config'}</span>
              </button>
            </div>
            <pre className="p-3 text-[11px] font-mono text-emerald-400 overflow-x-auto leading-relaxed">
{`{
  "mcpServers": {
    "datai": {
      "url": "${mcpStatus?.sse_url || 'http://127.0.0.1:8000/mcp/sse'}"
    }
  }
}`}
            </pre>
          </div>

          {/* Registered Tools */}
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

          {/* Live MCP Activity Feed */}
          <div className="space-y-2">
            <div className="text-[11px] font-bold text-slate-700 uppercase tracking-wider flex items-center gap-1.5">
              <Radio className="w-3.5 h-3.5 text-emerald-600" />
              <span>Live Agent Activity</span>
            </div>
            {(mcpActivities.length > 0 ? mcpActivities : (mcpStatus?.activity_log || [])).length === 0 ? (
              <div className="bg-slate-50 border border-dashed border-slate-200 rounded-xl p-4 text-center text-xs text-slate-400">
                Waiting for external MCP tool calls...
              </div>
            ) : (
              <div className="space-y-1.5">
                {(mcpActivities.length > 0 ? mcpActivities : (mcpStatus?.activity_log || [])).map((act) => (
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
      ) : (
        <>
      {/* 2. Chat Conversation Scroll Area (Clean VS Code / Antigravity Style) */}
      <div
        ref={scrollRef}
        className="flex-1 min-h-0 overflow-y-auto p-4 space-y-4 scrollbar-thin scrollbar-thumb-slate-200"
      >
        {/* Clean Empty State when no messages */}
        {messages.length === 0 && (
          <div className="h-full flex flex-col items-center justify-center text-center px-4 py-8">
            <div className="w-12 h-12 rounded-2xl bg-gradient-to-tr from-blue-500 to-indigo-600 flex items-center justify-center text-white mb-4 shadow-sm shadow-blue-200">
              <Sparkles className="w-6 h-6" />
            </div>
            <h3 className="text-sm font-bold text-slate-900 mb-1">
              datai AI Analyst
            </h3>
            <p className="text-xs text-slate-500 max-w-[260px] mb-6 leading-relaxed">
              Ask natural language questions about your clean data. Gemini translates them into DuckDB SQL, runs them in RAM, and returns instant insights.
            </p>

            <div className="w-full space-y-1.5 text-left">
              <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wider block mb-1">
                Suggested Prompts
              </span>
              {STARTER_PROMPTS.map((prompt, idx) => (
                <button
                  key={idx}
                  onClick={() => handleSend(prompt)}
                  className="w-full text-left bg-slate-50 hover:bg-blue-50/60 border border-slate-200/80 hover:border-blue-300 rounded-xl px-3 py-2 text-xs text-slate-700 font-medium flex items-center justify-between transition-colors shadow-2xs cursor-pointer group"
                >
                  <span className="truncate">{prompt}</span>
                  <ArrowRight className="w-3.5 h-3.5 text-slate-400 group-hover:text-blue-600 shrink-0 ml-1.5 transition-colors" />
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Message Stream */}
        {messages.map((m) => {
          if (m.sender === 'user') {
            return (
              <div key={m.id} className="flex justify-end">
                <div className="bg-[#1E293B] text-white text-xs font-medium rounded-2xl rounded-tr-xs px-3.5 py-2.5 max-w-[90%] shadow-xs leading-relaxed">
                  {m.text}
                </div>
              </div>
            );
          }

          // Assistant Message Card
          return (
            <div
              key={m.id}
              className="bg-[#F8FAFC] border border-[#E2E8F0] rounded-xl p-3.5 shadow-2xs space-y-2.5"
            >
              {/* Header */}
              <div className="flex items-center justify-between">
                <span className="text-[10px] font-bold tracking-wider text-[#2563EB] uppercase flex items-center gap-1.5">
                  <Sparkles className="w-3 h-3" />
                  <span>{m.provider_used || 'AI Analyst'}</span>
                </span>
                <span className="text-[10px] font-mono text-[#94A3B8]">{m.latency}</span>
              </div>

              {/* Natural Language Explanation */}
              <p className="text-xs text-[#334155] leading-relaxed whitespace-pre-wrap">
                {m.insight}
              </p>

              {/* Embedded DuckDB SQL Card */}
              {m.sql && (
                <div className="bg-[#0F172A] rounded-lg p-2.5 shadow-inner">
                  <div className="flex items-center justify-between pb-1.5 mb-1.5 border-b border-slate-800 text-[10px] font-mono text-slate-400">
                    <span>DuckDB SQL</span>
                    <button
                      onClick={() => handleCopySql(m.id, m.sql!)}
                      className="text-slate-400 hover:text-white flex items-center gap-1 transition-colors cursor-pointer"
                      title="Copy SQL"
                    >
                      {copiedSqlId === m.id ? (
                        <>
                          <Check className="w-3 h-3 text-emerald-400" />
                          <span className="text-emerald-400">Copied</span>
                        </>
                      ) : (
                        <>
                          <Copy className="w-3 h-3" />
                          <span>Copy</span>
                        </>
                      )}
                    </button>
                  </div>
                  <pre className="text-[11px] font-mono text-emerald-400 overflow-x-auto whitespace-pre-wrap leading-relaxed">
                    {m.sql}
                  </pre>
                </div>
              )}

              {/* Notice if API key was missing or unauthenticated */}
              {m.key_status === 'invalid_or_missing' && (
                <div className="bg-amber-50 border border-amber-200 rounded-lg p-2 text-[11px] text-amber-800 flex items-start gap-1.5 leading-snug">
                  <KeyRound className="w-3.5 h-3.5 text-amber-600 shrink-0 mt-0.5" />
                  <span>
                    Gemini key authentication failed. Running query via deterministic DuckDB SQL engine until a valid key is provided in <code className="bg-amber-100 px-1 py-0.2 rounded font-mono">.env</code>.
                  </span>
                </div>
              )}

              {/* Action Pin Button */}
              {m.sql && (
                <button
                  onClick={() => handlePin(m.id, m.sql!, m.insight)}
                  disabled={pinnedId === m.id}
                  className="flex items-center gap-1.5 text-xs font-semibold text-[#2563EB] hover:text-[#1D4ED8] transition-colors cursor-pointer pt-0.5"
                >
                  {pinnedId === m.id ? (
                    <>
                      <Check className="w-3.5 h-3.5 text-emerald-600" />
                      <span className="text-emerald-600">Pinned to dashboard.json</span>
                    </>
                  ) : (
                    <>
                      <Pin className="w-3.5 h-3.5" />
                      <span>Pin to dashboard.json</span>
                    </>
                  )}
                </button>
              )}
            </div>
          );
        })}

        {/* Generating / Thinking State */}
        {loading && (
          <div className="bg-[#F8FAFC] border border-[#E2E8F0] rounded-xl p-3 shadow-2xs flex items-center gap-2 text-xs text-[#64748B]">
            <Sparkles className="w-3.5 h-3.5 text-[#2563EB] animate-spin" />
            <span>Generating analytical query & DuckDB execution...</span>
          </div>
        )}
      </div>

      {/* 3. Pinned Bottom Input Form (VS Code / Antigravity style) */}
      <div className="shrink-0 p-3 border-t border-[#F1F5F9] bg-white z-10">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            handleSend();
          }}
          className="relative flex flex-col gap-1.5 bg-[#F8FAFC] hover:bg-white focus-within:bg-white border border-[#E2E8F0] focus-within:border-blue-500 rounded-2xl p-2 transition-all shadow-2xs"
        >
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Ask about your clean data (Enter to send, Shift+Enter for newline)..."
            disabled={loading}
            rows={2}
            className="w-full bg-transparent text-xs text-[#0F172A] placeholder-[#94A3B8] focus:outline-none resize-none leading-relaxed"
          />

          <div className="flex items-center justify-between pt-1">
            <span className="text-[10px] text-slate-400 font-medium">
              Google Gemini · DuckDB
            </span>

            <button
              type="submit"
              disabled={!input.trim() || loading}
              className="w-7 h-7 rounded-xl bg-[#2563EB] hover:bg-[#1D4ED8] disabled:bg-slate-200 text-white flex items-center justify-center transition-colors shadow-xs cursor-pointer disabled:cursor-not-allowed"
            >
              <ArrowUp className="w-3.5 h-3.5" />
            </button>
          </div>
        </form>
      </div>
        </>
      )}
    </div>
  );
};
