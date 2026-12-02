import React from 'react';
import { Plus, Trash2 } from 'lucide-react';
import type { ScratchpadSummary } from '../../services/api';

interface SavedScratchpadsBarProps {
  title: string;
  activeSpId: string;
  scratchpads: ScratchpadSummary[];
  saving: boolean;
  showSaveAs: boolean;
  saveAsName: string;
  onSwitch: (spId: string) => void;
  onToggleSaveAs: () => void;
  onSaveAsNameChange: (v: string) => void;
  onSaveAsSubmit: (e: React.FormEvent) => void;
  onDelete: (spId: string) => void;
}

export const SavedScratchpadsBar: React.FC<SavedScratchpadsBarProps> = ({
  title,
  activeSpId,
  scratchpads,
  saving,
  showSaveAs,
  saveAsName,
  onSwitch,
  onToggleSaveAs,
  onSaveAsNameChange,
  onSaveAsSubmit,
  onDelete,
}) => (
  <div className="flex items-center justify-between flex-wrap gap-2 pb-3 border-b border-slate-100">
    <div className="flex items-center gap-2 flex-wrap">
      <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
        Saved Scratchpads
      </span>
      <select
        value={activeSpId}
        onChange={(e) => onSwitch(e.target.value)}
        className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-semibold text-slate-800 focus:border-blue-400 focus:outline-none cursor-pointer"
      >
        {scratchpads.length > 0 ? (
          scratchpads.map((sp) => (
            <option key={sp.id} value={sp.id}>
              {sp.title} ({sp.blocks_count})
            </option>
          ))
        ) : (
          <option value="default">{title}</option>
        )}
      </select>
      <button
        type="button"
        onClick={onToggleSaveAs}
        className="inline-flex items-center gap-1 rounded-lg border border-blue-200 bg-blue-50 px-2.5 py-1 text-[11px] font-semibold text-blue-700 hover:bg-blue-100 cursor-pointer"
      >
        <Plus className="w-3 h-3" />
        Save As
      </button>
      {scratchpads.length > 1 && (
        <button
          type="button"
          onClick={() => onDelete(activeSpId)}
          title="Delete current saved scratchpad"
          className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-white px-2 py-1 text-[11px] font-semibold text-rose-600 hover:bg-rose-50 cursor-pointer"
        >
          <Trash2 className="w-3 h-3" />
        </button>
      )}
    </div>
    {showSaveAs && (
      <form onSubmit={onSaveAsSubmit} className="flex items-center gap-1.5">
        <input
          type="text"
          autoFocus
          value={saveAsName}
          onChange={(e) => onSaveAsNameChange(e.target.value)}
          placeholder="Scratchpad name..."
          className="rounded-lg border border-slate-300 px-2.5 py-1 text-xs text-slate-800 focus:border-blue-500 focus:outline-none"
        />
        <button
          type="submit"
          disabled={saving || !saveAsName.trim()}
          className="rounded-lg bg-blue-600 px-2.5 py-1 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50 cursor-pointer"
        >
          Save
        </button>
      </form>
    )}
  </div>
);
