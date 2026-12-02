import React from 'react';
import {
  Bot,
  ChevronDown,
  History,
  PanelRightClose,
  PanelRightOpen,
  Plus,
  Trash2,
} from 'lucide-react';
import type { AgentProviderOption } from '../../services/api';

interface CollapsedRailProps {
  onToggleOpen: () => void;
}

export const CollapsedAnalystRail: React.FC<CollapsedRailProps> = ({ onToggleOpen }) => (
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

interface AiAnalystHeaderProps {
  provider: string;
  providerOptions: AgentProviderOption[];
  showHistory: boolean;
  hasMessages: boolean;
  onProviderChange: (provider: string) => void;
  onNewChat: () => void;
  onToggleHistory: () => void;
  onClearChat: () => void;
  onToggleOpen: () => void;
}

export const AiAnalystHeader: React.FC<AiAnalystHeaderProps> = ({
  provider,
  providerOptions,
  showHistory,
  hasMessages,
  onProviderChange,
  onNewChat,
  onToggleHistory,
  onClearChat,
  onToggleOpen,
}) => (
  <div className="shrink-0 p-3.5 border-b border-[#F1F5F9] flex items-center justify-between bg-white z-10">
    <div className="flex items-center gap-2">
      <img src="/datai-icon.svg" alt="datai" className="w-7 h-7 shrink-0" />
      <h2 className="text-sm font-bold text-[#0F172A] whitespace-nowrap">datai AI</h2>
    </div>

    <div className="flex items-center gap-1">
      <button
        onClick={onNewChat}
        title="New chat"
        className="p-1.5 text-slate-400 hover:text-slate-700 hover:bg-slate-100 rounded-lg transition-colors cursor-pointer"
      >
        <Plus className="w-3.5 h-3.5" />
      </button>
      <button
        onClick={onToggleHistory}
        title="Profile chat history"
        className={`p-1.5 rounded-lg transition-colors cursor-pointer ${
          showHistory ? 'bg-blue-50 text-blue-600' : 'text-slate-400 hover:text-slate-700 hover:bg-slate-100'
        }`}
      >
        <History className="w-3.5 h-3.5" />
      </button>
      {hasMessages && (
        <button
          onClick={onClearChat}
          title="Clear view"
          className="p-1.5 text-slate-400 hover:text-slate-700 hover:bg-slate-100 rounded-lg transition-colors cursor-pointer"
        >
          <Trash2 className="w-3.5 h-3.5" />
        </button>
      )}

      <div className="relative">
        <select
          value={provider}
          onChange={(e) => onProviderChange(e.target.value)}
          className="appearance-none bg-slate-50 hover:bg-slate-100 border border-slate-200 text-[#0F172A] text-[11px] font-semibold py-1 pl-2 pr-5 rounded-lg cursor-pointer focus:outline-none focus:ring-1 focus:ring-blue-500 transition-colors max-w-[135px]"
        >
          {providerOptions.length > 0 ? (
            providerOptions.map((opt) => (
              <option key={opt.id} value={opt.id}>
                {opt.kind === 'acp'
                  ? `ACP: ${opt.name}`
                  : opt.id === 'gemini'
                    ? 'Google Gemini'
                    : opt.id === 'groq'
                      ? 'Groq Llama'
                      : opt.name}
              </option>
            ))
          ) : (
            <>
              <option value="gemini">Google Gemini</option>
              <option value="groq">Groq Llama</option>
            </>
          )}
          <option value="heuristic">Heuristic SQL</option>
          <option value="acp_setup">ACP Connectors (Setup)</option>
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
);
