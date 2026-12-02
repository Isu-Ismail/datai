import React from 'react';
import {
  ArrowDown,
  Check,
  ChevronRight,
  Copy,
  KeyRound,
  Paperclip,
  Pin,
  Sparkles,
} from 'lucide-react';
import { MarkdownContent } from '../MarkdownContent';
import { formatDuration, STARTER_PROMPTS, type LiveStreamState, type Message } from './types';

interface AiMessageListProps {
  scrollRef: React.RefObject<HTMLDivElement | null>;
  messages: Message[];
  loading: boolean;
  thinkingSecs: number;
  liveStream: LiveStreamState | null;
  isAtBottom: boolean;
  expandedTools: Record<string, boolean>;
  copiedSqlId: string | null;
  pinnedId: string | null;
  onScroll: () => void;
  onScrollToBottom: () => void;
  onSend: (queryText?: string) => void;
  onToggleTools: (id: string) => void;
  onCopySql: (id: string, sqlText: string) => void;
  onPin: (id: string, sqlText: string, insight?: string) => void;
}

export const AiMessageList: React.FC<AiMessageListProps> = ({
  scrollRef,
  messages,
  loading,
  thinkingSecs,
  liveStream,
  isAtBottom,
  expandedTools,
  copiedSqlId,
  pinnedId,
  onScroll,
  onScrollToBottom,
  onSend,
  onToggleTools,
  onCopySql,
  onPin,
}) => (
  <div className="relative flex-1 min-h-0 flex flex-col">
    <div
      ref={scrollRef}
      onScroll={onScroll}
      className="flex-1 min-h-0 overflow-y-auto p-4 space-y-4 scrollbar-thin scrollbar-thumb-slate-200"
    >
    {messages.length === 0 && !loading && (
      <div className="h-full flex flex-col items-center justify-center text-center px-4 py-8 space-y-5">
        <div className="relative flex items-center justify-center">
          <div className="w-16 h-16 rounded-full bg-gradient-to-tr from-violet-400 via-rose-300 to-amber-200 shadow-md opacity-90" />
          <div className="absolute inset-1.5 rounded-full bg-white/30 backdrop-blur-xs" />
        </div>
        <div className="space-y-1">
          <h3 className="text-base font-bold text-slate-900">How can I assist you today?</h3>
          <p className="text-xs text-slate-500 max-w-[270px] leading-relaxed">
            Ask questions, inspect tables, or build live dashboards on your workspace data.
          </p>
        </div>

        <div className="w-full flex flex-wrap items-center justify-center gap-2 pt-1">
          {STARTER_PROMPTS.map((item, idx) => (
            <button
              key={idx}
              onClick={() => onSend(item.prompt)}
              className="inline-flex items-center gap-1.5 bg-white hover:bg-blue-50/70 border border-slate-200 hover:border-blue-300 rounded-full px-3 py-1.5 text-[11px] text-slate-700 font-medium transition-colors shadow-2xs cursor-pointer"
            >
              <Sparkles className="w-3 h-3 text-violet-500" />
              <span>{item.label}</span>
            </button>
          ))}
        </div>
      </div>
    )}

    {messages.map((m) => {
      if (m.sender === 'user') {
        return (
          <div key={m.id} className="flex flex-col items-end gap-1">
            {m.attachments && m.attachments.length > 0 && (
              <div className="flex flex-wrap justify-end gap-1">
                {m.attachments.map((fn, fi) => (
                  <span
                    key={fi}
                    className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-slate-50 px-2 py-0.5 text-[10px] font-medium text-slate-600"
                  >
                    <Paperclip className="h-2.5 w-2.5" />
                    {fn}
                  </span>
                ))}
              </div>
            )}
            <div className="bg-blue-50 border border-blue-200 text-slate-900 text-xs font-medium rounded-2xl rounded-tr-xs px-3.5 py-2.5 max-w-[90%] shadow-2xs leading-relaxed">
              {m.text}
            </div>
          </div>
        );
      }

      const durationStr = formatDuration(m.latency_ms, m.latency);
      const toolsCount = m.tool_calls?.length || 0;
      const hasTrace = toolsCount > 0 || Boolean(m.thinking);
      const isToolsOpen = Boolean(expandedTools[m.id]);

      return (
        <div key={m.id} className="px-1 py-1 space-y-2">
          <button
            type="button"
            onClick={() => hasTrace && onToggleTools(m.id)}
            className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-500 hover:text-slate-800 cursor-pointer transition-colors"
          >
            <span>
              Worked for {durationStr}
              {toolsCount > 0 ? ` · ${toolsCount} tool${toolsCount === 1 ? '' : 's'}` : ''}
            </span>
            {hasTrace && (
              <ChevronRight className={`w-3 h-3 transition-transform ${isToolsOpen ? 'rotate-90' : ''}`} />
            )}
          </button>

          {isToolsOpen && hasTrace && (
            <div className="space-y-1.5 pl-2.5 border-l-2 border-slate-200">
              {m.thinking && (
                <pre className="text-[11px] font-sans text-slate-500 whitespace-pre-wrap leading-relaxed max-h-40 overflow-y-auto">
                  {m.thinking}
                </pre>
              )}
              {m.tool_calls && m.tool_calls.length > 0 && (
                <div className="space-y-1">
                  {m.tool_calls.map((tc, i) => (
                    <div key={`${tc.tool}-${i}`} className="flex items-center gap-1.5 text-[11px] font-mono text-slate-600">
                      <span className={`w-1.5 h-1.5 rounded-full ${tc.ok ? 'bg-emerald-500' : 'bg-rose-500'}`} />
                      <span>{tc.tool}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          <MarkdownContent text={m.insight || ''} />

          {m.suggestions && m.suggestions.length > 0 && (
            <div className="flex flex-wrap gap-1.5 pt-1">
              {m.suggestions.map((sug, si) => (
                <button
                  key={si}
                  type="button"
                  disabled={loading}
                  onClick={() => onSend(sug)}
                  className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-white hover:bg-blue-50/70 hover:border-blue-300 px-2.5 py-1 text-[11px] font-medium text-slate-700 transition-colors cursor-pointer disabled:opacity-50"
                >
                  <Sparkles className="h-2.5 w-2.5 text-violet-500 shrink-0" />
                  <span>{sug}</span>
                </button>
              ))}
            </div>
          )}

          {m.sql && (
            <div className="bg-white border border-slate-200 rounded-lg p-2.5">
              <div className="flex items-center justify-between pb-1.5 mb-1.5 border-b border-slate-100 text-[10px] font-mono text-slate-500">
                <span>DuckDB SQL</span>
                <button
                  onClick={() => onCopySql(m.id, m.sql!)}
                  className="text-slate-500 hover:text-slate-900 flex items-center gap-1 transition-colors cursor-pointer"
                  title="Copy SQL"
                >
                  {copiedSqlId === m.id ? (
                    <>
                      <Check className="w-3 h-3 text-emerald-600" />
                      <span className="text-emerald-600">Copied</span>
                    </>
                  ) : (
                    <>
                      <Copy className="w-3 h-3" />
                      <span>Copy</span>
                    </>
                  )}
                </button>
              </div>
              <pre className="text-[11px] font-mono text-slate-800 overflow-x-auto whitespace-pre-wrap leading-relaxed">
                {m.sql}
              </pre>
            </div>
          )}

          {m.key_status === 'invalid_or_missing' && (
            <div className="bg-amber-50 border border-amber-200 rounded-lg p-2 text-[11px] text-amber-800 flex items-start gap-1.5 leading-snug">
              <KeyRound className="w-3.5 h-3.5 text-amber-600 shrink-0 mt-0.5" />
              <span>
                AI API key missing or invalid. Add your personal key in{' '}
                <span className="font-semibold">Settings → AI Keys</span> (using deterministic DuckDB fallback).
              </span>
            </div>
          )}

          <div className="flex items-center justify-between gap-2 pt-1">
            {m.sql ? (
              <button
                onClick={() => onPin(m.id, m.sql!, m.insight)}
                disabled={pinnedId === m.id}
                className="flex items-center gap-1.5 text-[11px] font-semibold text-[#2563EB] hover:text-[#1D4ED8] transition-colors cursor-pointer"
              >
                {pinnedId === m.id ? (
                  <>
                    <Check className="w-3.5 h-3.5 text-emerald-600" />
                    <span className="text-emerald-600">Pinned to dashboard</span>
                  </>
                ) : (
                  <>
                    <Pin className="w-3.5 h-3.5" />
                    <span>Pin to dashboard</span>
                  </>
                )}
              </button>
            ) : (
              <span />
            )}
            <span className="text-[10px] font-mono text-slate-400">
              {(m.input_tokens !== undefined || m.output_tokens !== undefined) &&
              ((m.input_tokens ?? 0) > 0 || (m.output_tokens ?? 0) > 0)
                ? `${(m.input_tokens ?? 0).toLocaleString()} in · ${(m.output_tokens ?? 0).toLocaleString()} out`
                : ''}
            </span>
          </div>
        </div>
      );
    })}

    {loading && (
      <div className="px-1 py-1.5 space-y-2">
        <div className="flex items-center gap-2.5 text-xs text-slate-500">
          <div className="flex items-center gap-1">
            <span className="w-1.5 h-1.5 rounded-full bg-violet-500 animate-bounce" style={{ animationDelay: '0ms' }} />
            <span className="w-1.5 h-1.5 rounded-full bg-rose-400 animate-bounce" style={{ animationDelay: '150ms' }} />
            <span className="w-1.5 h-1.5 rounded-full bg-amber-400 animate-bounce" style={{ animationDelay: '300ms' }} />
          </div>
          <span className="font-medium">
            {liveStream && (liveStream.tools.length > 0 || liveStream.text) ? 'Working' : 'Thinking'}
            {thinkingSecs > 0 ? ` · ${thinkingSecs}s` : '...'}
          </span>
        </div>

        {liveStream?.thought && (
          <div className="pl-2.5 border-l-2 border-violet-200">
            <pre className="text-[11px] font-sans text-slate-500 whitespace-pre-wrap leading-relaxed max-h-36 overflow-y-auto">
              {liveStream.thought}
            </pre>
          </div>
        )}

        {liveStream && liveStream.tools.length > 0 && (
          <div className="space-y-1 pl-2.5 border-l-2 border-blue-200">
            {liveStream.tools.map((tc) => (
              <div key={tc.id} className="flex items-center gap-1.5 text-[11px] font-mono text-slate-600">
                <span
                  className={`w-1.5 h-1.5 rounded-full shrink-0 ${
                    tc.ok === true
                      ? 'bg-emerald-500'
                      : tc.ok === false
                        ? 'bg-rose-500'
                        : 'bg-blue-500 animate-pulse'
                  }`}
                />
                <span className="font-semibold text-slate-700">{tc.tool}</span>
                {tc.detail && (
                  <span className="truncate text-slate-400" title={tc.detail}>
                    {tc.detail}
                  </span>
                )}
              </div>
            ))}
          </div>
        )}

        {liveStream?.text && <MarkdownContent text={liveStream.text} />}
      </div>
    )}
    </div>
    {!isAtBottom && (loading || messages.length > 0) && (
      <button
        type="button"
        onClick={onScrollToBottom}
        className="absolute bottom-3 left-1/2 -translate-x-1/2 inline-flex items-center gap-1 rounded-full border border-slate-200 bg-white/95 backdrop-blur-xs px-3 py-1 text-[11px] font-semibold text-slate-700 shadow-md hover:bg-blue-50 hover:border-blue-300 hover:text-blue-700 transition-colors cursor-pointer z-10"
      >
        <ArrowDown className="w-3 h-3" />
        <span>{loading ? 'Follow live output' : 'Jump to latest'}</span>
      </button>
    )}
  </div>
);
