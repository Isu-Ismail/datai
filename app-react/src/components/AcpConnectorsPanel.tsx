import React, { useState } from 'react';
import { Bot, Plus, Trash2 } from 'lucide-react';
import { addAcpConnector, deleteAcpConnector } from '../services/api';
import type { AcpConnectorInfo } from '../services/api';

interface AcpConnectorsPanelProps {
  acpAgents: AcpConnectorInfo[];
  onRefreshProviders: () => void;
  onSelectAcpAgent: (agentId: string) => void;
}

export const AcpConnectorsPanel: React.FC<AcpConnectorsPanelProps> = ({
  acpAgents,
  onRefreshProviders,
  onSelectAcpAgent,
}) => {
  const [connId, setConnId] = useState('');
  const [name, setName] = useState('');
  const [command, setCommand] = useState('');
  const [argsText, setArgsText] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!connId.trim() || !command.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const args = argsText.trim() ? argsText.trim().split(/\s+/) : [];
      await addAcpConnector({
        id: connId.trim(),
        name: name.trim() || connId.trim(),
        command: command.trim(),
        args,
      });
      setConnId('');
      setName('');
      setCommand('');
      setArgsText('');
      onRefreshProviders();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save connector');
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (id: string) => {
    setBusy(true);
    try {
      await deleteAcpConnector(id);
      onRefreshProviders();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to remove connector');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex-1 min-h-0 overflow-y-auto p-4 space-y-4">
      <div className="rounded-xl border border-blue-200 bg-blue-50/70 p-3.5 space-y-1.5">
        <div className="flex items-center gap-2 text-xs font-bold text-slate-900">
          <Bot className="h-4 w-4 text-blue-600" />
          <span>Server-Side ACP Connectors</span>
        </div>
        <p className="text-[11px] leading-relaxed text-slate-600">
          Connect any ACP-compatible CLI installed on your server (such as <code className="rounded bg-white px-1 py-0.5 font-mono text-slate-800">agy acp</code>, <code className="rounded bg-white px-1 py-0.5 font-mono text-slate-800">gemini --acp</code>, or <code className="rounded bg-white px-1 py-0.5 font-mono text-slate-800">claude-code-acp</code>). Agents run sandboxed and access data only through DatAI&apos;s <code className="rounded bg-white px-1 py-0.5 font-mono text-slate-800">/mcp</code> server.
        </p>
      </div>

      <div className="space-y-2">
        <h4 className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
          Available ACP Agents
        </h4>
        {acpAgents.length === 0 ? (
          <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50 p-3 text-[11px] text-slate-500">
            No ACP CLI detected on the server PATH yet. Install <code className="font-mono text-slate-700">gemini</code> or <code className="font-mono text-slate-700">claude-code-acp</code>, or register a custom command below.
          </div>
        ) : (
          <div className="space-y-1.5">
            {acpAgents.map((a) => (
              <div
                key={a.id}
                className="flex items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white px-3 py-2"
              >
                <div className="min-w-0">
                  <div className="text-xs font-semibold text-slate-900">{a.name}</div>
                  <code className="block truncate text-[10px] font-mono text-slate-500">
                    {a.command} {(a.args || []).join(' ')}
                  </code>
                </div>
                <div className="flex items-center gap-1.5 shrink-0">
                  <button
                    type="button"
                    onClick={() => onSelectAcpAgent(a.id)}
                    className="rounded-lg bg-blue-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-blue-700 cursor-pointer"
                  >
                    Use
                  </button>
                  {a.custom && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => handleDelete(a.id)}
                      className="rounded-lg p-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600 cursor-pointer"
                      title="Delete connector"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <form onSubmit={handleAdd} className="space-y-2.5 rounded-xl border border-slate-200 bg-slate-50 p-3">
        <div className="text-[11px] font-bold uppercase tracking-wider text-slate-600">
          Add Custom ACP Connector (Admin)
        </div>
        {error && <p className="text-[11px] font-medium text-rose-600">{error}</p>}
        <div className="grid grid-cols-2 gap-2">
          <input
            type="text"
            placeholder="ID (e.g. my_gemini)"
            value={connId}
            onChange={(e) => setConnId(e.target.value)}
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs focus:border-blue-500 focus:outline-none"
          />
          <input
            type="text"
            placeholder="Display Name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs focus:border-blue-500 focus:outline-none"
          />
        </div>
        <div className="grid grid-cols-2 gap-2">
          <input
            type="text"
            placeholder="Command (e.g. gemini)"
            value={command}
            onChange={(e) => setCommand(e.target.value)}
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs focus:border-blue-500 focus:outline-none"
          />
          <input
            type="text"
            placeholder="Args (e.g. --acp)"
            value={argsText}
            onChange={(e) => setArgsText(e.target.value)}
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs focus:border-blue-500 focus:outline-none"
          />
        </div>
        <div className="flex justify-end">
          <button
            type="submit"
            disabled={busy || !connId.trim() || !command.trim()}
            className="inline-flex items-center gap-1 rounded-lg bg-blue-600 px-3 py-1.5 text-[11px] font-semibold text-white hover:bg-blue-700 disabled:opacity-50 cursor-pointer"
          >
            <Plus className="h-3 w-3" />
            Add Connector
          </button>
        </div>
      </form>
    </div>
  );
};
