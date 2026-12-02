import React, { useState } from 'react';
import { CheckCircle2, Plus, Sparkles, Trash2 } from 'lucide-react';
import { addMyAiKey, deleteMyAiKey, setDefaultMyAiKey } from '../../../services/api';
import type { UserAiKeyItem } from '../../../services/api';

interface AiKeysTabProps {
  aiKeys: UserAiKeyItem[];
  onReloadKeys: () => Promise<void>;
  onNotice: (type: 'ok' | 'err', text: string) => void;
}

export const AiKeysTab: React.FC<AiKeysTabProps> = ({ aiKeys, onReloadKeys, onNotice }) => {
  const [provider, setProvider] = useState<'gemini' | 'groq' | 'openai'>('gemini');
  const [label, setLabel] = useState('');
  const [modelName, setModelName] = useState('');
  const [apiKey, setApiKey] = useState('');
  const [busy, setBusy] = useState(false);

  const handleAddKey = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!apiKey.trim()) return;
    setBusy(true);
    try {
      await addMyAiKey({
        provider,
        api_key: apiKey.trim(),
        label: label.trim() || undefined,
        model_name: modelName.trim() || undefined,
        is_default: true,
      });
      setApiKey('');
      setLabel('');
      setModelName('');
      await onReloadKeys();
      onNotice('ok', 'Your personal AI API key was encrypted and saved.');
    } catch (err) {
      onNotice('err', err instanceof Error ? err.message : 'Failed to save AI key');
    } finally {
      setBusy(false);
    }
  };

  const handleSetDefault = async (keyId: number) => {
    setBusy(true);
    try {
      await setDefaultMyAiKey(keyId);
      await onReloadKeys();
      onNotice('ok', 'Default AI key updated.');
    } catch (err) {
      onNotice('err', err instanceof Error ? err.message : 'Failed to update default key');
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (keyId: number) => {
    setBusy(true);
    try {
      await deleteMyAiKey(keyId);
      await onReloadKeys();
      onNotice('ok', 'AI key deleted.');
    } catch (err) {
      onNotice('err', err instanceof Error ? err.message : 'Failed to delete AI key');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="rounded-xl border border-blue-200 bg-blue-50/70 px-4 py-3 text-xs text-blue-900">
        Your AI provider keys are encrypted at rest in SQLite and private to your account — administrators cannot view or manage your AI keys.
      </div>

      <form onSubmit={handleAddKey} className="space-y-3 rounded-xl border border-slate-200 bg-slate-50/50 p-4">
        <h3 className="flex items-center gap-1.5 text-sm font-bold text-slate-800">
          <Sparkles className="h-4 w-4 text-blue-600" />
          Add Personal AI Provider Key
        </h3>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
          <select
            value={provider}
            onChange={(e) => setProvider(e.target.value as 'gemini' | 'groq' | 'openai')}
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs focus:border-blue-500 focus:outline-none"
          >
            <option value="gemini">Google Gemini</option>
            <option value="groq">Groq</option>
            <option value="openai">OpenAI</option>
          </select>
          <input
            type="text"
            placeholder="Label (e.g. Work Gemini)"
            value={label}
            onChange={(e) => setLabel(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs focus:border-blue-500 focus:outline-none"
          />
          <input
            type="text"
            placeholder="Model (optional, e.g. gemini-2.5-flash)"
            value={modelName}
            onChange={(e) => setModelName(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs focus:border-blue-500 focus:outline-none"
          />
          <input
            type="password"
            placeholder="Paste API Key..."
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs focus:border-blue-500 focus:outline-none"
          />
        </div>
        <div className="flex justify-end">
          <button
            type="submit"
            disabled={busy || !apiKey.trim()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
          >
            <Plus className="h-3.5 w-3.5" />
            Save Key
          </button>
        </div>
      </form>

      <div className="space-y-2">
        <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500">Your Saved AI Keys</h4>
        {aiKeys.length === 0 ? (
          <p className="rounded-xl border border-dashed border-slate-200 py-6 text-center text-xs text-slate-400">
            No personal AI keys saved yet. Add one above to power the built-in AI Analyst.
          </p>
        ) : (
          <div className="divide-y divide-slate-100 rounded-xl border border-slate-200">
            {aiKeys.map((k) => (
              <div key={k.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-xs font-bold text-slate-800">{k.label}</span>
                    <span className="rounded bg-blue-50 px-1.5 py-0.5 text-[10px] font-bold uppercase text-blue-700">
                      {k.provider}
                    </span>
                    <code className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] text-slate-600">
                      {k.key_masked}
                    </code>
                    {k.model_name && (
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-600">
                        {k.model_name}
                      </span>
                    )}
                    {k.is_default && (
                      <span className="inline-flex items-center gap-1 rounded bg-emerald-50 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-700">
                        <CheckCircle2 className="h-3 w-3" />
                        Default
                      </span>
                    )}
                  </div>
                  <p className="mt-0.5 text-[11px] text-slate-400">Added {k.created_at.slice(0, 10)}</p>
                </div>
                <div className="flex items-center gap-1.5">
                  {!k.is_default && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => handleSetDefault(k.id)}
                      className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-50"
                    >
                      Set Default
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => handleDelete(k.id)}
                    className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-rose-600 hover:bg-rose-50"
                  >
                    <Trash2 className="h-3 w-3" />
                    Delete
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
