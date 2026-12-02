import React, { useEffect, useState, useCallback } from 'react';
import {
  FileSpreadsheet,
  Heading,
  AlignLeft,
  Table2,
  Trash2,
  Download,
  RefreshCw,
  Save,
} from 'lucide-react';
import { SavedScratchpadsBar } from './scratchpad/SavedScratchpadsBar';
import { ScratchpadImageModal } from './scratchpad/ScratchpadImageModal';
import {
  getScratchpad,
  saveScratchpad,
  clearScratchpad,
  exportScratchpad,
  getAssetUrl,
  listScratchpads,
  saveNamedScratchpad,
  activateScratchpad,
  deleteScratchpad,
} from '../services/api';
import type { ScratchpadBlock, ScratchpadBlockType, ScratchpadSummary } from '../services/api';

interface ScratchpadViewProps {
  refreshNonce?: number;
}

export const ScratchpadView: React.FC<ScratchpadViewProps> = ({ refreshNonce = 0 }) => {
  const [title, setTitle] = useState('datai Report');
  const [blocks, setBlocks] = useState<ScratchpadBlock[]>([]);
  const [scratchpads, setScratchpads] = useState<ScratchpadSummary[]>([]);
  const [activeSpId, setActiveSpId] = useState('default');
  const [saveAsName, setSaveAsName] = useState('');
  const [showSaveAs, setShowSaveAs] = useState(false);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [layout, setLayout] = useState<'same_sheet' | 'separate_sheets'>(() => {
    const s = sessionStorage.getItem('datai_scratchpad_layout');
    return s === 'separate_sheets' ? 'separate_sheets' : 'same_sheet';
  });
  const [imageMode, setImageMode] = useState<'embed' | 'link' | 'placeholder'>(() => {
    const s = sessionStorage.getItem('datai_scratchpad_image_mode');
    return s === 'link' || s === 'placeholder' ? s : 'embed';
  });

  useEffect(() => {
    sessionStorage.setItem('datai_scratchpad_layout', layout);
    sessionStorage.setItem('datai_scratchpad_image_mode', imageMode);
  }, [layout, imageMode]);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [previewImage, setPreviewImage] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setLoading(true);
      setErrorMsg(null);
      const [res, listRes] = await Promise.all([
        getScratchpad(),
        listScratchpads().catch(() => ({ active_scratchpad_id: 'default', scratchpads: [] })),
      ]);
      setTitle(res.title || 'datai Report');
      setBlocks(res.blocks || []);
      setActiveSpId(listRes.active_scratchpad_id || 'default');
      setScratchpads(listRes.scratchpads || []);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to load Scratchpad');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load, refreshNonce]);

  const handleAddBlock = (type: ScratchpadBlockType) => {
    const newBlock: ScratchpadBlock = {
      id: `blk_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
      type,
      title: type === 'table_sql' ? 'Query Table' : '',
      content:
        type === 'heading'
          ? 'Section Heading'
          : type === 'text'
            ? 'Summary notes...'
            : 'SELECT * FROM clean_data LIMIT 25',
      sheet_name: type === 'table_sql' ? `Sheet_${blocks.length + 1}` : '',
    };
    setBlocks((prev) => [...prev, newBlock]);
  };

  const handleUpdateBlock = (id: string, patch: Partial<ScratchpadBlock>) => {
    setBlocks((prev) => prev.map((b) => (b.id === id ? { ...b, ...patch } : b)));
  };

  const handleRemoveBlock = (id: string) => {
    setBlocks((prev) => prev.filter((b) => b.id !== id));
  };

  const handleSaveAndRun = async () => {
    try {
      setSaving(true);
      setErrorMsg(null);
      const res = await saveScratchpad({
        title,
        blocks: blocks.map((b) => ({
          id: b.id,
          type: b.type,
          title: b.title,
          content: b.content,
          sheet_name: b.sheet_name,
        })),
      });
      setTitle(res.title);
      setBlocks(res.blocks);
      const listRes = await listScratchpads().catch(() => null);
      if (listRes) {
        setActiveSpId(listRes.active_scratchpad_id);
        setScratchpads(listRes.scratchpads);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to run Scratchpad');
    } finally {
      setSaving(false);
    }
  };

  const handleSwitchScratchpad = async (spId: string) => {
    try {
      setLoading(true);
      setErrorMsg(null);
      const res = await activateScratchpad(spId);
      setTitle(res.title || 'datai Report');
      setBlocks(res.blocks || []);
      setActiveSpId(res.active_scratchpad_id);
      setScratchpads(res.scratchpads || []);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to switch Scratchpad');
    } finally {
      setLoading(false);
    }
  };

  const handleSaveAsScratchpad = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!saveAsName.trim()) return;
    try {
      setSaving(true);
      setErrorMsg(null);
      const res = await saveNamedScratchpad({
        name: saveAsName.trim(),
        title: saveAsName.trim(),
        blocks: blocks.map((b) => ({
          id: b.id,
          type: b.type,
          title: b.title,
          content: b.content,
          sheet_name: b.sheet_name,
        })),
      });
      setTitle(res.title || saveAsName.trim());
      setBlocks(res.blocks || []);
      setActiveSpId(res.active_scratchpad_id);
      setScratchpads(res.scratchpads || []);
      setSaveAsName('');
      setShowSaveAs(false);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to save named Scratchpad');
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteScratchpad = async (spId: string) => {
    try {
      setLoading(true);
      const res = await deleteScratchpad(spId);
      setTitle(res.title || 'datai Report');
      setBlocks(res.blocks || []);
      setActiveSpId(res.active_scratchpad_id);
      setScratchpads(res.scratchpads || []);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to delete Scratchpad');
    } finally {
      setLoading(false);
    }
  };

  const handleClear = async () => {
    try {
      const res = await clearScratchpad();
      setTitle(res.title);
      setBlocks(res.blocks);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to clear Scratchpad');
    }
  };

  const handleExport = async () => {
    try {
      setExporting(true);
      setErrorMsg(null);
      await handleSaveAndRun();
      const { blob, filename } = await exportScratchpad({
        layout,
        include_assets: imageMode === 'link',
        image_mode: imageMode,
      });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Export failed');
    } finally {
      setExporting(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Header & Controls */}
      <div className="bg-white border border-[#E2E8F0] rounded-2xl p-5 shadow-2xs space-y-4">
        <SavedScratchpadsBar
          title={title}
          activeSpId={activeSpId}
          scratchpads={scratchpads}
          saving={saving}
          showSaveAs={showSaveAs}
          saveAsName={saveAsName}
          onSwitch={handleSwitchScratchpad}
          onToggleSaveAs={() => {
            setSaveAsName('');
            setShowSaveAs((v) => !v);
          }}
          onSaveAsNameChange={setSaveAsName}
          onSaveAsSubmit={handleSaveAsScratchpad}
          onDelete={handleDeleteScratchpad}
        />

        <div className="flex items-center justify-between flex-wrap gap-3">
          <div className="flex items-center gap-3 flex-1 min-w-[240px]">
            <div className="w-9 h-9 rounded-xl bg-blue-50 text-blue-600 flex items-center justify-center shrink-0">
              <FileSpreadsheet className="w-5 h-5" />
            </div>
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              className="text-base font-bold text-slate-900 bg-transparent border-b border-transparent focus:border-blue-400 focus:outline-none w-full max-w-md"
              placeholder="Report Title..."
            />
          </div>

          <div className="flex items-center gap-2 flex-wrap">
            <button
              type="button"
              onClick={load}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-xs font-semibold text-slate-700 cursor-pointer"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              <span>Refresh</span>
            </button>
            <button
              type="button"
              disabled={saving}
              onClick={handleSaveAndRun}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold cursor-pointer disabled:opacity-50"
            >
              <Save className="w-3.5 h-3.5" />
              <span>{saving ? 'Running...' : 'Run & Preview'}</span>
            </button>
            <button
              type="button"
              onClick={handleClear}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-200 text-slate-500 hover:text-red-600 hover:bg-red-50 text-xs font-semibold cursor-pointer"
            >
              <Trash2 className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>

        {/* Add Block & Export Bar */}
        <div className="pt-3 border-t border-slate-100 flex items-center justify-between flex-wrap gap-3">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="text-[11px] font-semibold text-slate-400 uppercase mr-1">Add Block:</span>
            <button
              type="button"
              onClick={() => handleAddBlock('heading')}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-100 hover:bg-slate-200 text-xs font-semibold text-slate-700 cursor-pointer"
            >
              <Heading className="w-3.5 h-3.5" />
              <span>Heading</span>
            </button>
            <button
              type="button"
              onClick={() => handleAddBlock('text')}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-100 hover:bg-slate-200 text-xs font-semibold text-slate-700 cursor-pointer"
            >
              <AlignLeft className="w-3.5 h-3.5" />
              <span>Note</span>
            </button>
            <button
              type="button"
              onClick={() => handleAddBlock('table_sql')}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-blue-50 hover:bg-blue-100 text-xs font-semibold text-blue-700 cursor-pointer"
            >
              <Table2 className="w-3.5 h-3.5" />
              <span>SQL Table</span>
            </button>
          </div>

          <div className="flex items-center gap-3 flex-wrap">
            <select
              value={layout}
              onChange={(e) => setLayout(e.target.value as 'same_sheet' | 'separate_sheets')}
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700"
            >
              <option value="same_sheet">Single Sheet (.xlsx)</option>
              <option value="separate_sheets">Separate Sheets (.xlsx)</option>
            </select>
            <select
              value={imageMode}
              onChange={(e) => setImageMode(e.target.value as 'embed' | 'link' | 'placeholder')}
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700"
            >
              <option value="embed">Embed Images in Cells (.xlsx)</option>
              <option value="link">Link Images + Folder (.zip)</option>
              <option value="placeholder">Keep [img:...] Text</option>
            </select>
            <button
              type="button"
              disabled={exporting || blocks.length === 0}
              onClick={handleExport}
              className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-40 text-white text-xs font-semibold cursor-pointer shadow-2xs"
            >
              <Download className="w-3.5 h-3.5" />
              <span>{exporting ? 'Exporting...' : 'Export Excel / ZIP'}</span>
            </button>
          </div>
        </div>
      </div>

      {errorMsg && (
        <div className="rounded-xl bg-red-50 border border-red-200 px-4 py-2.5 text-xs text-red-700 font-medium">
          {errorMsg}
        </div>
      )}

      {/* Blocks */}
      {loading ? (
        <div className="bg-white border border-slate-200 rounded-2xl p-8 text-center text-xs text-slate-400">
          Loading Scratchpad...
        </div>
      ) : blocks.length === 0 ? (
        <div className="bg-white border border-dashed border-slate-300 rounded-2xl p-10 text-center space-y-2">
          <p className="text-sm font-bold text-slate-700">Scratchpad is empty</p>
          <p className="text-xs text-slate-500 max-w-md mx-auto">
            Add a Heading, Note, or SQL Table above — or ask your AI/MCP agent to compose a report via <code className="font-mono">push_scratchpad_report</code>. Under Privacy Airlock, SQL is rehydrated locally so real data never leaves your machine.
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {blocks.map((blk) => (
            <div key={blk.id} className="bg-white border border-[#E2E8F0] rounded-2xl p-4 shadow-2xs space-y-3">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 flex-1">
                  <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-full bg-slate-100 text-slate-600">
                    {blk.type === 'table_sql' ? 'SQL Table' : blk.type}
                  </span>
                  {blk.type === 'table_sql' && (
                    <>
                      <input
                        type="text"
                        value={blk.title}
                        onChange={(e) => handleUpdateBlock(blk.id, { title: e.target.value })}
                        placeholder="Table Title"
                        className="text-xs font-bold text-slate-800 border border-slate-200 rounded-md px-2 py-1 w-44"
                      />
                      <input
                        type="text"
                        value={blk.sheet_name || ''}
                        onChange={(e) => handleUpdateBlock(blk.id, { sheet_name: e.target.value })}
                        placeholder="Sheet Tab Name"
                        className="text-xs font-mono text-slate-600 border border-slate-200 rounded-md px-2 py-1 w-36"
                      />
                    </>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => handleRemoveBlock(blk.id)}
                  className="p-1 rounded-md text-slate-400 hover:text-red-600 hover:bg-red-50 cursor-pointer"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>

              {blk.type === 'heading' ? (
                <input
                  type="text"
                  value={blk.content}
                  onChange={(e) => handleUpdateBlock(blk.id, { content: e.target.value })}
                  className="w-full text-base font-bold text-slate-900 border border-slate-200 rounded-lg px-3 py-2"
                />
              ) : blk.type === 'text' ? (
                <textarea
                  rows={2}
                  value={blk.content}
                  onChange={(e) => handleUpdateBlock(blk.id, { content: e.target.value })}
                  className="w-full text-xs text-slate-700 border border-slate-200 rounded-lg px-3 py-2"
                />
              ) : (
                <div className="space-y-2.5">
                  <textarea
                    rows={2}
                    value={blk.content}
                    onChange={(e) => handleUpdateBlock(blk.id, { content: e.target.value })}
                    className="w-full font-mono text-xs bg-slate-50 text-slate-800 border border-slate-200 rounded-lg px-3 py-2"
                  />
                  {blk.error && (
                    <div className="text-xs text-red-600 font-medium">{blk.error}</div>
                  )}
                  {blk.rows && blk.columns && blk.columns.length > 0 && (
                    <div className="overflow-x-auto border border-slate-200 rounded-xl max-h-72">
                      <table className="w-full text-left text-xs">
                        <thead className="bg-slate-50 border-b border-slate-200 sticky top-0">
                          <tr>
                            {blk.columns.map((c) => (
                              <th key={c} className="px-3 py-2 font-mono font-semibold text-slate-600 whitespace-nowrap">
                                {c}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-100">
                          {blk.rows.map((r, rIdx) => (
                            <tr key={rIdx} className="hover:bg-slate-50/70">
                              {blk.columns!.map((c) => {
                                const val = r[c];
                                const sVal = val !== null && val !== undefined ? String(val) : '';
                                const imgM = sVal.match(/\[img:([^\]]+)\]/);
                                return (
                                  <td key={c} className="px-3 py-1.5 text-slate-700 max-w-[220px] truncate">
                                    {val === null || val === undefined ? (
                                      <span className="text-[10px] font-mono text-slate-300">NULL</span>
                                    ) : imgM ? (
                                      <button
                                        type="button"
                                        onClick={() => setPreviewImage(imgM[1])}
                                        className="inline-flex items-center gap-1.5 text-xs font-mono font-semibold text-blue-600 hover:underline cursor-pointer"
                                      >
                                        <img
                                          src={getAssetUrl(imgM[1])}
                                          alt={imgM[1]}
                                          className="w-5 h-5 rounded object-cover border border-slate-200"
                                        />
                                        <span>{imgM[1]}</span>
                                      </button>
                                    ) : (
                                      sVal
                                    )}
                                  </td>
                                );
                              })}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      <ScratchpadImageModal
        previewImage={previewImage}
        onClose={() => setPreviewImage(null)}
      />
    </div>
  );
};
