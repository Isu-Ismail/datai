import React, { useRef, useState } from 'react';
import { RefreshCw, Plus, FileJson, Trash2, Download, Pencil, Check, X, LayoutGrid } from 'lucide-react';
import {
  importDashboardConfig,
  clearDashboardConfig,
  getDashboardConfig,
  updateDashboardTitle,
} from '../services/api';
import type { NamedDashboardItem } from '../services/api';
import { useModal } from '../context/ModalContext';

interface SubheaderProps {
  title?: string;
  cleanCount?: number;
  latencyMs?: number;
  fileName?: string;
  dashboards?: NamedDashboardItem[];
  activeDashboardId?: string;
  isDashboardEmpty?: boolean;
  onRerun?: () => void;
  onDashboardImported?: () => void;
  onClearDashboard?: () => void;
  onSwitchDashboard?: (dashId: string) => void;
  onSaveNamedDashboard?: (name: string) => Promise<void> | void;
  onDeleteNamedDashboard?: (dashId: string) => Promise<void> | void;
}

export const Subheader: React.FC<SubheaderProps> = ({
  title = 'datai Dashboard',
  cleanCount = 0,
  latencyMs = 11,
  fileName,
  dashboards = [],
  activeDashboardId = 'default',
  isDashboardEmpty = false,
  onRerun,
  onDashboardImported,
  onClearDashboard,
  onSwitchDashboard,
  onSaveNamedDashboard,
  onDeleteNamedDashboard,
}) => {
  const { showAlert, showConfirm } = useModal();
  const jsonInputRef = useRef<HTMLInputElement>(null);
  const [clearing, setClearing] = useState(false);
  const [editingTitle, setEditingTitle] = useState(false);
  const [titleDraft, setTitleDraft] = useState(title);
  const [showSaveAs, setShowSaveAs] = useState(false);
  const [saveAsName, setSaveAsName] = useState('');

  const handleSaveTitle = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = titleDraft.trim();
    if (!trimmed) {
      setEditingTitle(false);
      return;
    }
    try {
      await updateDashboardTitle(trimmed);
      setEditingTitle(false);
      onRerun?.();
    } catch (err: unknown) {
      showAlert({
        title: 'Rename Failed',
        message: err instanceof Error ? err.message : 'Failed to update dashboard name.',
        type: 'error',
      });
    }
  };

  const handleJsonUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    try {
      const text = await file.text();
      const config = JSON.parse(text);
      await importDashboardConfig(config);
      if (onDashboardImported) {
        onDashboardImported();
      }
    } catch (err: unknown) {
      showAlert({
        title: 'Invalid Dashboard JSON',
        message: err instanceof Error ? err.message : 'The uploaded JSON file is malformed.',
        type: 'error',
      });
    } finally {
      if (jsonInputRef.current) {
        jsonInputRef.current.value = '';
      }
    }
  };

  const handleDeleteDashboard = () => {
    showConfirm({
      title: 'Delete Dashboard Layout?',
      message: 'This will reset your dashboard to an empty canvas. You will be able to upload a new dashboard.json or generate one with AI.',
      type: 'danger',
      confirmText: 'Delete Dashboard',
      onConfirm: async () => {
        setClearing(true);
        try {
          const isSavedSelected = dashboards.some((d) => d.id === activeDashboardId);
          if (isSavedSelected && onDeleteNamedDashboard) {
            await onDeleteNamedDashboard(activeDashboardId);
          } else {
            await clearDashboardConfig();
          }
          if (fileName) {
            localStorage.removeItem(`datai_dashboard_${fileName}`);
          }
          for (let i = 0; i < localStorage.length; i++) {
            const key = localStorage.key(i);
            if (key && key.startsWith('datai_dashboard_')) {
              localStorage.removeItem(key);
            }
          }
          if (onClearDashboard) {
            onClearDashboard();
          } else if (onRerun) {
            onRerun();
          }
        } catch (err: unknown) {
          showAlert({
            title: 'Error',
            message: `Failed to delete dashboard: ${err instanceof Error ? err.message : 'Unknown error'}`,
            type: 'error',
          });
        } finally {
          setClearing(false);
        }
      },
    });
  };

  const handleExportDashboard = async () => {
    try {
      const config = await getDashboardConfig();
      const jsonStr = JSON.stringify(config, null, 2);
      const blob = new Blob([jsonStr], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'dashboard.json';
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
    } catch (err: unknown) {
      showAlert({
        title: 'Export Failed',
        message: `Failed to export dashboard: ${err instanceof Error ? err.message : 'Unknown error'}`,
        type: 'error',
      });
    }
  };

  return (
    <div className="bg-white border border-[#E2E8F0] rounded-2xl p-4 px-5 shadow-2xs mb-4 mt-1 transition-all">
      {/* Row 1: Clean Editable Title & Record Summary */}
      <div className="flex items-center justify-between gap-4">
        <div className="min-w-0 flex-1">
          {editingTitle ? (
            <form onSubmit={handleSaveTitle} className="flex items-center gap-1.5 max-w-md">
              <input
                type="text"
                value={titleDraft}
                autoFocus
                placeholder="Enter dashboard name..."
                onChange={(e) => setTitleDraft(e.target.value)}
                className="flex-1 px-2.5 py-1 text-base font-bold text-[#0F172A] border border-blue-400 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-100"
              />
              <button
                type="submit"
                title="Save dashboard name"
                className="p-1.5 text-emerald-600 hover:bg-emerald-50 rounded-lg cursor-pointer"
              >
                <Check className="w-4 h-4" />
              </button>
              <button
                type="button"
                onClick={() => setEditingTitle(false)}
                title="Cancel"
                className="p-1.5 text-slate-400 hover:bg-slate-100 rounded-lg cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </form>
          ) : (
            <div className="flex items-center gap-2 group">
              <h1 className="text-xl font-extrabold text-[#0F172A] tracking-tight truncate">
                {title || 'datai Dashboard'}
              </h1>
              <button
                onClick={() => {
                  setTitleDraft(title || 'datai Dashboard');
                  setEditingTitle(true);
                }}
                title="Set dashboard name"
                className="p-1 text-slate-300 hover:text-blue-600 hover:bg-blue-50 rounded-md transition-colors cursor-pointer shrink-0"
              >
                <Pencil className="w-3.5 h-3.5" />
              </button>
            </div>
          )}
          <p className="text-xs text-[#64748B] mt-0.5 truncate">
            Rendered from dashboard.json · {cleanCount.toLocaleString()} clean records ({latencyMs} ms)
          </p>
        </div>
      </div>

      {/* Row Divider */}
      <div className="border-b border-[#F1F5F9] my-3" />

      {/* Row 2: Action Buttons Toolbar */}
      <div className="flex items-center justify-between gap-3 flex-wrap">
        {/* Left Actions: Dashboard Dropdown + Save As + Upload/Export/Delete */}
        <div className="flex items-center gap-2 flex-wrap">
          {dashboards.length > 0 && onSwitchDashboard && (
            <div className="bg-[#F8FAFC] border border-[#E2E8F0] rounded-lg px-2.5 py-1 flex items-center gap-1.5 shadow-2xs">
              <LayoutGrid className="w-3.5 h-3.5 text-blue-600 shrink-0" />
              <select
                value={activeDashboardId === '__empty__' ? '' : activeDashboardId}
                onChange={(e) => {
                  if (e.target.value) onSwitchDashboard(e.target.value);
                }}
                title="Switch saved dashboard"
                className="bg-transparent text-xs font-semibold text-[#0F172A] focus:outline-none cursor-pointer max-w-[200px]"
              >
                {activeDashboardId === '__empty__' && (
                  <option value="" disabled>
                    Select saved dashboard...
                  </option>
                )}
                {dashboards.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.title}
                  </option>
                ))}
              </select>
            </div>
          )}

          {!isDashboardEmpty && onSaveNamedDashboard && (
            showSaveAs ? (
              <form
                onSubmit={async (e) => {
                  e.preventDefault();
                  if (!saveAsName.trim()) return;
                  await onSaveNamedDashboard(saveAsName.trim());
                  setSaveAsName('');
                  setShowSaveAs(false);
                }}
                className="flex items-center gap-1"
              >
                <input
                  type="text"
                  autoFocus
                  value={saveAsName}
                  onChange={(e) => setSaveAsName(e.target.value)}
                  placeholder="Dashboard name..."
                  className="border border-slate-300 rounded-lg px-2.5 py-1 text-xs w-36 focus:outline-none focus:border-blue-400"
                />
                <button
                  type="submit"
                  className="px-2.5 py-1 rounded-lg bg-blue-600 text-white text-xs font-semibold cursor-pointer"
                >
                  Save
                </button>
                <button
                  type="button"
                  onClick={() => setShowSaveAs(false)}
                  className="p-1 text-slate-400 hover:text-slate-600 cursor-pointer"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              </form>
            ) : (
              <button
                type="button"
                onClick={() => setShowSaveAs(true)}
                className="bg-[#F8FAFC] hover:bg-slate-100 text-[#0F172A] border border-[#E2E8F0] text-xs font-semibold px-3 py-1.5 rounded-lg flex items-center gap-1.5 transition-colors cursor-pointer shadow-2xs"
              >
                <Plus className="w-3.5 h-3.5 text-blue-600" />
                <span>Save As</span>
              </button>
            )
          )}

          <label
            title="Upload custom dashboard.json configuration"
            className="bg-[#F8FAFC] hover:bg-slate-100 text-[#0F172A] border border-[#E2E8F0] text-xs font-semibold px-3 py-1.5 rounded-lg flex items-center gap-1.5 transition-colors cursor-pointer shadow-2xs"
          >
            <FileJson className="w-3.5 h-3.5 text-blue-600" />
            <span>Upload dashboard.json</span>
            <input
              ref={jsonInputRef}
              type="file"
              accept=".json"
              className="hidden"
              onChange={handleJsonUpload}
            />
          </label>

          {!isDashboardEmpty && (
            <>
              <button
                onClick={handleExportDashboard}
                title="Export current dashboard.json configuration"
                className="bg-[#F8FAFC] hover:bg-slate-100 text-[#0F172A] border border-[#E2E8F0] text-xs font-semibold px-3 py-1.5 rounded-lg flex items-center gap-1.5 transition-colors cursor-pointer shadow-2xs"
              >
                <Download className="w-3.5 h-3.5 text-slate-500" />
                <span>Export JSON</span>
              </button>

              <button
                onClick={handleDeleteDashboard}
                disabled={clearing}
                title="Delete selected dashboard and reset to empty canvas"
                className="bg-[#F8FAFC] hover:bg-red-50 text-slate-600 hover:text-red-600 border border-[#E2E8F0] hover:border-red-200 text-xs font-semibold px-3 py-1.5 rounded-lg flex items-center gap-1.5 transition-colors cursor-pointer shadow-2xs disabled:opacity-50"
              >
                <Trash2 className="w-3.5 h-3.5 text-slate-400" />
                <span>{clearing ? 'Deleting...' : 'Delete Dashboard'}</span>
              </button>
            </>
          )}
        </div>

        {/* Right Actions: Query Re-run */}
        <div className="flex items-center gap-2 shrink-0">
          <button
            onClick={onRerun}
            title="Re-run analytical queries"
            className="bg-[#F8FAFC] hover:bg-slate-100 text-[#0F172A] border border-[#E2E8F0] text-xs font-semibold px-3.5 py-1.5 rounded-lg flex items-center gap-1.5 transition-colors cursor-pointer shadow-2xs"
          >
            <RefreshCw className="w-3.5 h-3.5 text-[#64748B]" />
            <span>Re-run</span>
          </button>
        </div>
      </div>
    </div>
  );
};
