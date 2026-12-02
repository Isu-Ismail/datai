import React, { useState } from 'react';
import { Download, FileSpreadsheet, Files, Check, X } from 'lucide-react';
import { exportTablesBundle } from '../services/api';
import type { TableSummary } from '../services/api';

interface ExportModalProps {
  tables: TableSummary[];
  onClose: () => void;
  onError: (msg: string) => void;
}

export const ExportModal: React.FC<ExportModalProps> = ({ tables, onClose, onError }) => {
  const [selected, setSelected] = useState<string[]>(() => tables.map((t) => t.table_name));
  const [scope, setScope] = useState<'clean' | 'all' | 'raw'>('clean');
  const [format, setFormat] = useState<'xlsx' | 'separate'>('xlsx');
  const [embedImages, setEmbedImages] = useState(true);
  const [exporting, setExporting] = useState(false);

  const allSelected = selected.length === tables.length && tables.length > 0;

  const toggleAll = () => {
    setSelected(allSelected ? [] : tables.map((t) => t.table_name));
  };

  const toggleOne = (name: string) => {
    setSelected((prev) =>
      prev.includes(name) ? prev.filter((t) => t !== name) : [...prev, name]
    );
  };

  const handleDownload = async () => {
    if (selected.length === 0) return;
    setExporting(true);
    try {
      const { blob, filename } = await exportTablesBundle({
        tables: selected,
        scope,
        format,
        embed_images: format === 'xlsx' ? embedImages : false,
      });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
      onClose();
    } catch (err: unknown) {
      onError(err instanceof Error ? err.message : 'Export failed');
    } finally {
      setExporting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/55 flex items-center justify-center p-4">
      <div className="bg-white border border-slate-200 rounded-2xl shadow-2xl w-full max-w-lg overflow-hidden flex flex-col">
        {/* Header */}
        <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-xl bg-blue-50 border border-blue-100 flex items-center justify-center text-blue-600">
              <Download className="w-4 h-4" />
            </div>
            <div>
              <h2 className="text-sm font-bold text-slate-900">Export Data Tables</h2>
              <p className="text-[11px] text-slate-500">Choose tables, version scope, and file packaging</p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Body */}
        <div className="p-5 space-y-4 max-h-[70vh] overflow-y-auto">
          {/* 1. Table Checklist */}
          <div>
            <div className="flex items-center justify-between mb-2">
              <span className="text-xs font-bold text-slate-800">
                Select Tables ({selected.length}/{tables.length})
              </span>
              <button
                type="button"
                onClick={toggleAll}
                className="text-[11px] font-semibold text-blue-600 hover:text-blue-700 cursor-pointer"
              >
                {allSelected ? 'Clear All' : 'Select All'}
              </button>
            </div>
            <div className="border border-slate-200 rounded-xl divide-y divide-slate-100 max-h-44 overflow-y-auto">
              {tables.map((t) => {
                const checked = selected.includes(t.table_name);
                return (
                  <label
                    key={t.table_name}
                    onClick={() => toggleOne(t.table_name)}
                    className="flex items-center justify-between px-3 py-2 hover:bg-slate-50 cursor-pointer text-xs"
                  >
                    <div className="flex items-center gap-2.5 min-w-0">
                      <span
                        className={`w-4 h-4 rounded flex items-center justify-center border shrink-0 ${
                          checked ? 'bg-blue-600 border-blue-600 text-white' : 'bg-white border-slate-300'
                        }`}
                      >
                        {checked && <Check className="w-3 h-3" />}
                      </span>
                      <span className="font-mono font-bold text-slate-800 truncate">{t.table_name}</span>
                      <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-100 text-slate-500">
                        {t.head_commit_id || 'v0'}
                      </span>
                    </div>
                    <span className="text-[11px] text-slate-500 font-mono shrink-0">
                      {t.clean_rows.toLocaleString()} rows
                    </span>
                  </label>
                );
              })}
            </div>
          </div>

          {/* 2. Version / Scope */}
          <div>
            <span className="block text-xs font-bold text-slate-800 mb-2">Data Version &amp; Scope</span>
            <div className="grid grid-cols-3 gap-2">
              {[
                { id: 'clean', label: 'Clean (HEAD)', sub: 'Verified rows only' },
                { id: 'all', label: 'All Rows (HEAD)', sub: 'Includes quarantine' },
                { id: 'raw', label: 'Original (v0)', sub: 'Untouched upload' },
              ].map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setScope(opt.id as 'clean' | 'all' | 'raw')}
                  className={`p-2.5 rounded-xl border text-left transition-colors cursor-pointer ${
                    scope === opt.id
                      ? 'border-blue-500 bg-blue-50/70 text-blue-900'
                      : 'border-slate-200 hover:bg-slate-50 text-slate-700'
                  }`}
                >
                  <div className="text-xs font-bold">{opt.label}</div>
                  <div className="text-[10px] text-slate-500 mt-0.5">{opt.sub}</div>
                </button>
              ))}
            </div>
          </div>

          {/* 3. Packaging Format */}
          <div>
            <span className="block text-xs font-bold text-slate-800 mb-2">File Format</span>
            <div className="grid grid-cols-2 gap-2.5">
              <button
                type="button"
                onClick={() => setFormat('xlsx')}
                className={`p-3 rounded-xl border text-left flex items-start gap-2.5 transition-colors cursor-pointer ${
                  format === 'xlsx'
                    ? 'border-blue-500 bg-blue-50/70 text-blue-900'
                    : 'border-slate-200 hover:bg-slate-50 text-slate-700'
                }`}
              >
                <FileSpreadsheet className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
                <div>
                  <div className="text-xs font-bold">Separate Sheets (.xlsx)</div>
                  <div className="text-[10px] text-slate-500 mt-0.5">One Excel workbook with tabs</div>
                </div>
              </button>
              <button
                type="button"
                onClick={() => setFormat('separate')}
                className={`p-3 rounded-xl border text-left flex items-start gap-2.5 transition-colors cursor-pointer ${
                  format === 'separate'
                    ? 'border-blue-500 bg-blue-50/70 text-blue-900'
                    : 'border-slate-200 hover:bg-slate-50 text-slate-700'
                }`}
              >
                <Files className="w-4 h-4 text-blue-600 shrink-0 mt-0.5" />
                <div>
                  <div className="text-xs font-bold">Separate Files (.csv / .zip)</div>
                  <div className="text-[10px] text-slate-500 mt-0.5">
                    {selected.length <= 1 ? 'Single CSV file' : 'ZIP of individual CSVs'}
                  </div>
                </div>
              </button>
            </div>
            {format === 'xlsx' && (
              <label className="mt-2.5 inline-flex items-center gap-2 text-xs font-medium text-slate-700 cursor-pointer">
                <input
                  type="checkbox"
                  checked={embedImages}
                  onChange={(e) => setEmbedImages(e.target.checked)}
                  className="rounded border-slate-300 text-blue-600"
                />
                <span>Embed extracted images directly into Excel cells</span>
              </label>
            )}
          </div>
        </div>

        {/* Footer */}
        <div className="px-5 py-3 border-t border-slate-200 bg-slate-50 flex items-center justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            className="px-3.5 py-1.5 rounded-xl border border-slate-200 bg-white text-xs font-semibold text-slate-600 hover:bg-slate-50 cursor-pointer"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={selected.length === 0 || exporting}
            onClick={handleDownload}
            className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-xs font-bold cursor-pointer disabled:opacity-50"
          >
            <Download className="w-3.5 h-3.5" />
            <span>{exporting ? 'Exporting...' : `Download (${selected.length})`}</span>
          </button>
        </div>
      </div>
    </div>
  );
};
