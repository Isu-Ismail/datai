import React from 'react';
import { MessageSquare, Plus, Trash2, X } from 'lucide-react';
import type { ChatSessionSummary } from '../services/api';

interface AiChatHistoryDrawerProps {
  isOpen: boolean;
  persistentEnabled: boolean;
  sessions: ChatSessionSummary[];
  activeSessionId: string | null;
  onClose: () => void;
  onNewChat: () => void;
  onSelectSession: (sessionId: string) => void;
  onDeleteSession: (sessionId: string) => void;
}

export const AiChatHistoryDrawer: React.FC<AiChatHistoryDrawerProps> = ({
  isOpen,
  persistentEnabled,
  sessions,
  activeSessionId,
  onClose,
  onNewChat,
  onSelectSession,
  onDeleteSession,
}) => {
  if (!isOpen) return null;

  return (
    <div className="border-b border-slate-200 bg-slate-50 p-3 space-y-2.5">
      <div className="flex items-center justify-between">
        <span className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
          Profile Chat History
        </span>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={onNewChat}
            className="inline-flex items-center gap-1 rounded-md bg-blue-600 px-2 py-1 text-[10px] font-semibold text-white hover:bg-blue-700 cursor-pointer"
          >
            <Plus className="h-3 w-3" />
            New Chat
          </button>
          <button
            type="button"
            onClick={onClose}
            className="rounded-md p-1 text-slate-400 hover:bg-slate-200 hover:text-slate-700 cursor-pointer"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {!persistentEnabled ? (
        <p className="rounded-lg border border-dashed border-slate-300 bg-white p-2.5 text-[11px] text-slate-500">
          In-Memory mode is stateless. Switch to a persistent profile to save multi-turn chat history and run ACP agents.
        </p>
      ) : sessions.length === 0 ? (
        <p className="rounded-lg border border-dashed border-slate-300 bg-white p-2.5 text-[11px] text-slate-400">
          No saved chats in this profile yet.
        </p>
      ) : (
        <div className="max-h-48 space-y-1 overflow-y-auto pr-1">
          {sessions.map((s) => {
            const active = s.id === activeSessionId;
            return (
              <div
                key={s.id}
                onClick={() => onSelectSession(s.id)}
                className={`group flex cursor-pointer items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 text-xs transition ${
                  active
                    ? 'border-blue-300 bg-blue-50 text-blue-900'
                    : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-100'
                }`}
              >
                <div className="flex min-w-0 items-center gap-1.5">
                  <MessageSquare className="h-3 w-3 shrink-0 text-slate-400" />
                  <span className="truncate text-[11px] font-semibold">{s.title}</span>
                </div>
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    onDeleteSession(s.id);
                  }}
                  className="opacity-0 group-hover:opacity-100 rounded p-0.5 text-slate-400 hover:text-rose-600"
                  title="Delete chat"
                >
                  <Trash2 className="h-3 w-3" />
                </button>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
