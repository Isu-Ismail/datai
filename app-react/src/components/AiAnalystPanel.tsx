import React, { useEffect, useRef, useState } from 'react';
import {
  deleteChatSession,
  getChatSession,
  getMcpStatus,
  listAgentProviders,
  listChatSessions,
  sendCopilotChatStream,
  uploadChatAttachment,
} from '../services/api';
import type {
  AcpConnectorInfo,
  AgentProviderOption,
  ChatAttachment,
  ChatSessionSummary,
  McpStatusResponse,
} from '../services/api';
import { AcpConnectorsPanel } from './AcpConnectorsPanel';
import { AiChatHistoryDrawer } from './AiChatHistoryDrawer';
import { AiAnalystHeader, CollapsedAnalystRail } from './ai_analyst/AiAnalystHeader';
import { AiComposer } from './ai_analyst/AiComposer';
import { AiMessageList } from './ai_analyst/AiMessageList';
import { McpConnectView } from './ai_analyst/McpConnectView';
import type { AiAnalystPanelProps, LiveStreamState, Message } from './ai_analyst/types';

export const AiAnalystPanel: React.FC<AiAnalystPanelProps> = ({
  isOpen,
  onToggleOpen,
  onPinWidget,
  wsConnected = false,
  mcpActivities = [],
}) => {
  const [provider, setProvider] = useState<string>(
    () => sessionStorage.getItem('datai_ai_provider') || 'gemini'
  );
  const [providerOptions, setProviderOptions] = useState<AgentProviderOption[]>([]);
  const [acpAgents, setAcpAgents] = useState<AcpConnectorInfo[]>([]);
  const [persistentChat, setPersistentChat] = useState(false);
  const [sessions, setSessions] = useState<ChatSessionSummary[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(
    () => sessionStorage.getItem('datai_ai_session_id')
  );
  const [showHistory, setShowHistory] = useState(false);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [thinkingSecs, setThinkingSecs] = useState(0);
  const [attachments, setAttachments] = useState<ChatAttachment[]>([]);
  const [uploadingAtt, setUploadingAtt] = useState(false);
  const [expandedTools, setExpandedTools] = useState<Record<string, boolean>>({});
  const [pinnedId, setPinnedId] = useState<string | null>(null);
  const [copiedSqlId, setCopiedSqlId] = useState<string | null>(null);
  const [mcpStatus, setMcpStatus] = useState<McpStatusResponse | null>(null);
  const [messages, setMessages] = useState<Message[]>(() => {
    try {
      const saved = sessionStorage.getItem('datai_ai_messages');
      return saved ? (JSON.parse(saved) as Message[]) : [];
    } catch {
      return [];
    }
  });
  const [liveStream, setLiveStream] = useState<LiveStreamState | null>(null);
  const [isAtBottom, setIsAtBottom] = useState(true);

  const scrollRef = useRef<HTMLDivElement>(null);
  const attInputRef = useRef<HTMLInputElement>(null);
  const abortCtrlRef = useRef<AbortController | null>(null);
  const liveStreamRef = useRef<LiveStreamState | null>(null);

  useEffect(() => {
    if (!loading) {
      setThinkingSecs(0);
      return;
    }
    const timer = setInterval(() => setThinkingSecs((s) => s + 1), 1000);
    return () => clearInterval(timer);
  }, [loading]);

  const refreshSessions = () => {
    listChatSessions()
      .then((res) => {
        setPersistentChat(Boolean(res.persistent));
        setSessions(res.sessions || []);
      })
      .catch(() => {});
  };

  const refreshProviders = () => {
    listAgentProviders()
      .then((res) => {
        setProviderOptions(res.providers || []);
        setAcpAgents(res.acp_agents || []);
        setPersistentChat(Boolean(res.persistent_chat_enabled));
      })
      .catch(() => {});
  };

  useEffect(() => {
    sessionStorage.setItem('datai_ai_provider', provider);
  }, [provider]);

  useEffect(() => {
    if (activeSessionId) {
      sessionStorage.setItem('datai_ai_session_id', activeSessionId);
    } else {
      sessionStorage.removeItem('datai_ai_session_id');
    }
  }, [activeSessionId]);

  useEffect(() => {
    refreshProviders();
    refreshSessions();
    const savedSid = sessionStorage.getItem('datai_ai_session_id');
    if (savedSid) {
      handleSelectSession(savedSid);
    }
  }, []);

  useEffect(() => {
    if (provider === 'mcp') {
      getMcpStatus().then(setMcpStatus).catch(() => {});
    }
  }, [provider]);

  useEffect(() => {
    try {
      sessionStorage.setItem('datai_ai_messages', JSON.stringify(messages.slice(-60)));
    } catch {
      // ignore storage quota errors
    }
  }, [messages]);

  useEffect(() => {
    if (!loading) return;
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = '';
    };
    window.addEventListener('beforeunload', onBeforeUnload);
    return () => window.removeEventListener('beforeunload', onBeforeUnload);
  }, [loading]);

  useEffect(() => {
    if (isAtBottom && scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages, loading, liveStream, isAtBottom]);

  const handleChatScroll = () => {
    const el = scrollRef.current;
    if (!el) return;
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    setIsAtBottom(distanceFromBottom < 48);
  };

  const scrollToBottom = () => {
    setIsAtBottom(true);
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  };

  const handleAttachmentPick = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files || []);
    if (files.length === 0) return;
    setUploadingAtt(true);
    try {
      const uploaded = await Promise.all(files.map((f) => uploadChatAttachment(f)));
      setAttachments((prev) => [...prev, ...uploaded]);
    } catch {
      // ignore failed attachment
    } finally {
      setUploadingAtt(false);
      if (attInputRef.current) attInputRef.current.value = '';
    }
  };

  const handleSend = async (queryText?: string) => {
    const textToSend = (queryText || input).trim();
    if ((!textToSend && attachments.length === 0) || loading) return;

    const currentAtts = [...attachments];
    const effectiveText =
      textToSend || `Analyze attached file(s): ${currentAtts.map((a) => a.filename).join(', ')}`;

    const userMsg: Message = {
      id: `u-${Date.now()}`,
      sender: 'user',
      text: effectiveText,
      attachments: currentAtts.map((a) => a.filename),
    };

    setMessages((prev) => [...prev, userMsg]);
    setInput('');
    setAttachments([]);
    setIsAtBottom(true);
    setLoading(true);
    let capturedThought = '';
    const initLive: LiveStreamState = { thought: '', tools: [], text: '' };
    liveStreamRef.current = initLive;
    setLiveStream(initLive);

    const ctrl = new AbortController();
    abortCtrlRef.current = ctrl;

    try {
      const resp = await sendCopilotChatStream(
        effectiveText,
        provider,
        activeSessionId,
        currentAtts,
        (ev) => {
          if (ev.type === 'thought') {
            capturedThought += ev.text;
            setLiveStream((prev) => {
              const next = prev ? { ...prev, thought: prev.thought + ev.text } : { thought: ev.text, tools: [], text: '' };
              liveStreamRef.current = next;
              return next;
            });
          } else if (ev.type === 'delta') {
            setLiveStream((prev) => {
              const next = prev ? { ...prev, text: prev.text + ev.text } : { thought: '', tools: [], text: ev.text };
              liveStreamRef.current = next;
              return next;
            });
          } else if (ev.type === 'tool') {
            setLiveStream((prev) => {
              const cur = prev || { thought: '', tools: [], text: '' };
              const idx = cur.tools.findIndex((t) => t.id === ev.id);
              const nextTools = [...cur.tools];
              const step = { id: ev.id, tool: ev.tool, status: ev.status, ok: ev.ok, detail: ev.detail };
              if (idx >= 0) {
                nextTools[idx] = { ...nextTools[idx], ...step };
              } else {
                nextTools.push(step);
              }
              const next = { ...cur, tools: nextTools };
              liveStreamRef.current = next;
              return next;
            });
          }
        },
        ctrl.signal
      );
      if (resp.session_id) {
        setActiveSessionId(resp.session_id);
        refreshSessions();
      }
      const botMsg: Message = {
        id: `b-${Date.now()}`,
        sender: 'assistant',
        thinking: capturedThought.trim() || undefined,
        insight: resp.insight,
        suggestions: resp.suggestions,
        sql: resp.sql,
        tool_calls: resp.tool_calls,
        latency: resp.latency || '1000 ms',
        latency_ms: resp.latency_ms,
        provider_used: resp.provider_used || 'datai AI',
        key_status: resp.key_status,
        input_tokens: resp.input_tokens,
        output_tokens: resp.output_tokens,
      };
      setMessages((prev) => [...prev, botMsg]);
    } catch (err: unknown) {
      const isAbort = err instanceof DOMException && err.name === 'AbortError';
      const partial = liveStreamRef.current;
      if (isAbort) {
        const partialText = partial?.text?.trim()
          ? `${partial.text.trim()}\n\n*(Stopped by user)*`
          : '*(Generation stopped by user)*';
        setMessages((prev) => [
          ...prev,
          {
            id: `b-${Date.now()}`,
            sender: 'assistant',
            thinking: partial?.thought?.trim() || undefined,
            insight: partialText,
            tool_calls: partial?.tools.map((t) => ({ tool: t.tool, ok: t.ok !== false })) || [],
            latency: `${thinkingSecs}s`,
          },
        ]);
      } else {
        const botMsg: Message = {
          id: `b-${Date.now()}`,
          sender: 'assistant',
          insight: `Error: ${err instanceof Error ? err.message : 'Unknown error'}`,
          sql: '',
          latency: '0 ms',
          latency_ms: 0,
          key_status: 'invalid_or_missing',
        };
        setMessages((prev) => [...prev, botMsg]);
      }
    } finally {
      abortCtrlRef.current = null;
      liveStreamRef.current = null;
      setLiveStream(null);
      setLoading(false);
    }
  };

  const handleStop = () => {
    abortCtrlRef.current?.abort();
  };

  const handleNewChat = () => {
    setActiveSessionId(null);
    setMessages([]);
    setShowHistory(false);
  };

  const handleSelectSession = async (sessionId: string) => {
    try {
      const res = await getChatSession(sessionId);
      setActiveSessionId(res.session.id);
      setMessages(
        res.session.messages.map((m) => ({
          id: String(m.id),
          sender: m.role,
          text: m.role === 'user' ? m.content : undefined,
          insight: m.role === 'assistant' ? m.content : undefined,
          sql: m.sql || undefined,
          tool_calls: m.tool_calls,
          latency: `${m.latency_ms} ms`,
          input_tokens: m.input_tokens,
          output_tokens: m.output_tokens,
          provider_used: res.session.provider,
        }))
      );
      setShowHistory(false);
    } catch {
      // ignore
    }
  };

  const handleDeleteSession = async (sessionId: string) => {
    try {
      await deleteChatSession(sessionId);
      if (activeSessionId === sessionId) {
        setActiveSessionId(null);
        setMessages([]);
      }
      refreshSessions();
    } catch {
      // ignore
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

  if (!isOpen) {
    return <CollapsedAnalystRail onToggleOpen={onToggleOpen} />;
  }

  return (
    <div className="bg-white border border-[#E2E8F0] rounded-2xl shadow-2xs flex flex-col h-full w-full overflow-hidden transition-all">
      <AiAnalystHeader
        provider={provider}
        providerOptions={providerOptions}
        showHistory={showHistory}
        hasMessages={messages.length > 0}
        onProviderChange={setProvider}
        onNewChat={handleNewChat}
        onToggleHistory={() => {
          setShowHistory((v) => !v);
          refreshSessions();
        }}
        onClearChat={() => setMessages([])}
        onToggleOpen={onToggleOpen}
      />

      <AiChatHistoryDrawer
        isOpen={showHistory}
        persistentEnabled={persistentChat}
        sessions={sessions}
        activeSessionId={activeSessionId}
        onClose={() => setShowHistory(false)}
        onNewChat={handleNewChat}
        onSelectSession={handleSelectSession}
        onDeleteSession={handleDeleteSession}
      />

      {provider === 'acp_setup' ? (
        <AcpConnectorsPanel
          acpAgents={acpAgents}
          onRefreshProviders={refreshProviders}
          onSelectAcpAgent={(aid) => setProvider(aid)}
        />
      ) : provider === 'mcp' ? (
        <McpConnectView
          wsConnected={wsConnected}
          mcpStatus={mcpStatus}
          mcpActivities={mcpActivities}
        />
      ) : (
        <>
          <AiMessageList
            scrollRef={scrollRef}
            messages={messages}
            loading={loading}
            thinkingSecs={thinkingSecs}
            liveStream={liveStream}
            isAtBottom={isAtBottom}
            expandedTools={expandedTools}
            copiedSqlId={copiedSqlId}
            pinnedId={pinnedId}
            onScroll={handleChatScroll}
            onScrollToBottom={scrollToBottom}
            onSend={handleSend}
            onToggleTools={(id) => setExpandedTools((prev) => ({ ...prev, [id]: !prev[id] }))}
            onCopySql={handleCopySql}
            onPin={handlePin}
          />
          <AiComposer
            input={input}
            loading={loading}
            uploadingAtt={uploadingAtt}
            attachments={attachments}
            attInputRef={attInputRef}
            onInputChange={setInput}
            onAttachmentPick={handleAttachmentPick}
            onRemoveAttachment={(id) => setAttachments((prev) => prev.filter((x) => x.id !== id))}
            onSend={() => handleSend()}
            onStop={handleStop}
          />
        </>
      )}
    </div>
  );
};
