import React, { useEffect, useState, useRef, useCallback } from 'react';
import {
  Database,
  Plus,
  Trash2,
  Star,
  Table,
  AlertTriangle,
  Eye,
  CheckCircle2,
  Save,
  RefreshCw,
  Pencil,
  Check,
  X,
  Download,
  FileJson,
  History,
  Shield,
  Image as ImageIcon,
} from 'lucide-react';
import { AirlockPanel } from '../components/AirlockPanel';
import { JoinLinksPanel } from '../components/JoinLinksPanel';
import {
  listLoadedTables,
  inspectSpreadsheet,
  getStagedSheet,
  confirmStagedUpload,
  cancelStagedUpload,
  setPrimaryTable,
  deleteTable,
  renameTable,
  getTableSchema,
  updateTableValidation,
  getTableQuarantine,
  repairTableQuarantine,
  getTablePreview,
  getTableHistory,
  getTableAssets,
  getAssetUrl,
  checkoutTableVersion,
  exportFullSchemaJson,
} from '../services/api';
import type {
  TableSummary,
  TableRelationship,
  TableSchemaDetail,
  TableQuarantineResponse,
  TablePreviewResponse,
  TableHistoryResponse,
  TableAsset,
  SheetInspectionResponse,
} from '../services/api';
import { SmartImportModal } from '../components/SmartImportModal';
import { ExportModal } from '../components/ExportModal';
import { useModal } from '../context/ModalContext';

interface DataViewProps {
  onRefreshData?: () => void;
}

type InspectorTab = 'schema' | 'quarantine' | 'preview' | 'edits' | 'files' | 'airlock';

export const DataView: React.FC<DataViewProps> = ({ onRefreshData }) => {
  const { showAlert, showConfirm } = useModal();
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [tables, setTables] = useState<TableSummary[]>([]);
  const [relationships, setRelationships] = useState<TableRelationship[]>([]);
  const [totalRows, setTotalRows] = useState(0);
  const [totalQuarantine, setTotalQuarantine] = useState(0);
  const [selectedTable, setSelectedTable] = useState<string | null>(
    () => sessionStorage.getItem('datai_data_selected_table')
  );
  const [activeTab, setActiveTab] = useState<InspectorTab>(() => {
    const s = sessionStorage.getItem('datai_data_active_tab');
    return s && ['schema', 'quarantine', 'preview', 'edits', 'files', 'airlock'].includes(s)
      ? (s as InspectorTab)
      : 'schema';
  });

  useEffect(() => {
    if (selectedTable) sessionStorage.setItem('datai_data_selected_table', selectedTable);
    sessionStorage.setItem('datai_data_active_tab', activeTab);
  }, [selectedTable, activeTab]);
  const [loadingTables, setLoadingTables] = useState(true);
  const [uploading, setUploading] = useState(false);

  // Per-table inspector state
  const [schemaDetail, setSchemaDetail] = useState<TableSchemaDetail | null>(null);
  const [quarantineData, setQuarantineData] = useState<TableQuarantineResponse | null>(null);
  const [previewData, setPreviewData] = useState<TablePreviewResponse | null>(null);
  const [historyData, setHistoryData] = useState<TableHistoryResponse | null>(null);
  const [tableAssets, setTableAssets] = useState<TableAsset[]>([]);
  const [previewImage, setPreviewImage] = useState<string | null>(null);
  const [checkingOut, setCheckingOut] = useState<string | null>(null);
  const [showExportModal, setShowExportModal] = useState(false);
  const [loadingInspector, setLoadingInspector] = useState(false);

  // Validation & inline repair edits
  const [reqCols, setReqCols] = useState<string[]>([]);
  const [savingValidation, setSavingValidation] = useState(false);
  const [editedCells, setEditedCells] = useState<Record<number, Record<string, string>>>({});
  const [savingRepairs, setSavingRepairs] = useState(false);

  // Inline table rename state
  const [renamingTable, setRenamingTable] = useState<string | null>(null);
  const [renameDraft, setRenameDraft] = useState('');

  // Smart Import Dual-Preview state
  const [pendingInspection, setPendingInspection] = useState<SheetInspectionResponse | null>(null);
  const [confirmingImport, setConfirmingImport] = useState(false);

  const fetchTables = useCallback(async (preferTable?: string) => {
    setLoadingTables(true);
    try {
      const resp = await listLoadedTables();
      setTables(resp.tables);
      setRelationships(resp.relationships);
      setTotalRows(resp.total_rows);
      setTotalQuarantine(resp.total_quarantine_rows);

      setSelectedTable((prev) => {
        if (preferTable && resp.tables.some((t) => t.table_name === preferTable)) {
          return preferTable;
        }
        if (prev && resp.tables.some((t) => t.table_name === prev)) {
          return prev;
        }
        return resp.primary_table || resp.tables[0]?.table_name || null;
      });
    } catch (err: unknown) {
      showAlert({
        title: 'Failed to Load Tables',
        message: err instanceof Error ? err.message : 'Unable to list DuckDB tables.',
        type: 'error',
      });
    } finally {
      setLoadingTables(false);
    }
  }, [showAlert]);

  useEffect(() => {
    fetchTables();
  }, [fetchTables]);

  const fetchInspector = useCallback(async (tableName: string, tab: InspectorTab) => {
    setLoadingInspector(true);
    setEditedCells({});
    try {
      if (tab === 'schema') {
        const s = await getTableSchema(tableName);
        setSchemaDetail(s);
        setReqCols(s.required_columns);
      } else if (tab === 'quarantine') {
        const q = await getTableQuarantine(tableName);
        setQuarantineData(q);
      } else if (tab === 'preview') {
        const p = await getTablePreview(tableName);
        setPreviewData(p);
      } else if (tab === 'edits') {
        const h = await getTableHistory(tableName);
        setHistoryData(h);
      } else if (tab === 'files') {
        const a = await getTableAssets(tableName);
        setTableAssets(a.assets);
      }
    } catch (err: unknown) {
      showAlert({
        title: 'Inspector Error',
        message: err instanceof Error ? err.message : 'Failed to inspect table.',
        type: 'error',
      });
    } finally {
      setLoadingInspector(false);
    }
  }, [showAlert]);

  useEffect(() => {
    if (selectedTable && tables.some((t) => t.table_name === selectedTable)) {
      fetchInspector(selectedTable, activeTab);
    } else {
      setSchemaDetail(null);
      setQuarantineData(null);
      setPreviewData(null);
    }
  }, [selectedTable, activeTab, tables, fetchInspector]);

  const handleAddDataSource = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    setUploading(true);
    try {
      const mode = tables.length === 0 ? 'replace' : 'append';
      const inspection = await inspectSpreadsheet(file, mode);

      if (inspection.is_messy_or_matrix || inspection.sheets.length > 1) {
        setPendingInspection(inspection);
      } else {
        const res = (await confirmStagedUpload({
          staging_id: inspection.staging_id,
          strategy: 'raw',
          mode,
        })) as unknown as { table_name?: string };
        await fetchTables(res.table_name);
        onRefreshData?.();
      }
    } catch (err: unknown) {
      showAlert({
        title: 'Upload Failed',
        message: err instanceof Error ? err.message : 'Failed to add data source.',
        type: 'error',
      });
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const handleSwitchStagedSheet = async (sheetName: string) => {
    if (!pendingInspection) return;
    try {
      const updated = await getStagedSheet(pendingInspection.staging_id, sheetName);
      setPendingInspection(updated);
    } catch (err: unknown) {
      showAlert({
        title: 'Sheet Load Failed',
        message: err instanceof Error ? err.message : 'Failed to switch sheet tab.',
        type: 'error',
      });
    }
  };

  const handleConfirmSmartImport = async (strategy: 'cleaned' | 'raw' | 'all_sheets', selectedTables: string[]) => {
    if (!pendingInspection) return;
    setConfirmingImport(true);
    try {
      const res = (await confirmStagedUpload({
        staging_id: pendingInspection.staging_id,
        strategy,
        selected_tables: selectedTables,
        mode: pendingInspection.mode,
      })) as unknown as { table_name?: string };
      setPendingInspection(null);
      await fetchTables(res.table_name);
      onRefreshData?.();
    } catch (err: unknown) {
      showAlert({
        title: 'Import Failed',
        message: err instanceof Error ? err.message : 'Failed to import tables.',
        type: 'error',
      });
    } finally {
      setConfirmingImport(false);
    }
  };

  const handleSetPrimary = async (e: React.MouseEvent, tableName: string) => {
    e.stopPropagation();
    try {
      await setPrimaryTable(tableName);
      await fetchTables(tableName);
      onRefreshData?.();
    } catch (err: unknown) {
      showAlert({
        title: 'Error',
        message: err instanceof Error ? err.message : 'Failed to set primary table.',
        type: 'error',
      });
    }
  };

  const handleDeleteTable = (e: React.MouseEvent, tableName: string) => {
    e.stopPropagation();
    showConfirm({
      title: `Delete "${tableName}"?`,
      message: `This will remove table "${tableName}" from in-memory DuckDB. Other loaded tables will remain intact.`,
      type: 'danger',
      confirmText: 'Delete Table',
      onConfirm: async () => {
        try {
          await deleteTable(tableName);
          await fetchTables();
          onRefreshData?.();
        } catch (err: unknown) {
          showAlert({
            title: 'Delete Failed',
            message: err instanceof Error ? err.message : 'Failed to delete table.',
            type: 'error',
          });
        }
      },
    });
  };

  const handleToggleRequiredCol = (colName: string) => {
    setReqCols((prev) =>
      prev.includes(colName) ? prev.filter((c) => c !== colName) : [...prev, colName]
    );
  };

  const handleSaveValidation = async () => {
    if (!selectedTable) return;
    setSavingValidation(true);
    try {
      await updateTableValidation(selectedTable, reqCols);
      await fetchTables(selectedTable);
      await fetchInspector(selectedTable, 'schema');
      onRefreshData?.();
      showAlert({
        title: 'Validation Updated',
        message: `Re-evaluated __is_valid_audit for "${selectedTable}".`,
        type: 'success',
      });
    } catch (err: unknown) {
      showAlert({
        title: 'Validation Failed',
        message: err instanceof Error ? err.message : 'Failed to update validation rules.',
        type: 'error',
      });
    } finally {
      setSavingValidation(false);
    }
  };

  const handleCellChange = (rowIndex: number, col: string, val: string) => {
    setEditedCells((prev) => ({
      ...prev,
      [rowIndex]: {
        ...(prev[rowIndex] || {}),
        [col]: val,
      },
    }));
  };

  const handleSaveRepairs = async () => {
    if (!selectedTable) return;
    const repairs = Object.entries(editedCells).map(([rowIdx, updated_fields]) => ({
      row_index: Number(rowIdx),
      updated_fields,
    }));
    if (repairs.length === 0) return;

    setSavingRepairs(true);
    try {
      const res = await repairTableQuarantine(selectedTable, repairs);
      setEditedCells({});
      await fetchTables(selectedTable);
      await fetchInspector(selectedTable, 'quarantine');
      onRefreshData?.();
      showAlert({
        title: 'Repairs Saved',
        message: res.message,
        type: 'success',
      });
    } catch (err: unknown) {
      showAlert({
        title: 'Repair Failed',
        message: err instanceof Error ? err.message : 'Failed to save repairs.',
        type: 'error',
      });
    } finally {
      setSavingRepairs(false);
    }
  };

  const handleStartRename = (e: React.MouseEvent, currentName: string) => {
    e.stopPropagation();
    setRenamingTable(currentName);
    setRenameDraft(currentName);
  };

  const handleConfirmRename = async (e: React.MouseEvent | React.FormEvent, oldName: string) => {
    e.stopPropagation();
    e.preventDefault();
    const trimmed = renameDraft.trim();
    if (!trimmed || trimmed === oldName) {
      setRenamingTable(null);
      return;
    }
    try {
      const res = await renameTable(oldName, trimmed);
      setRenamingTable(null);
      await fetchTables(res.new_name);
      onRefreshData?.();
    } catch (err: unknown) {
      showAlert({
        title: 'Rename Failed',
        message: err instanceof Error ? err.message : 'Invalid table name.',
        type: 'error',
      });
    }
  };

  const handleExportSchema = async () => {
    try {
      const schemaObj = await exportFullSchemaJson();
      const jsonStr = JSON.stringify(schemaObj, null, 2);
      const blob = new Blob([jsonStr], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'datai_schema.json';
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    } catch (err: unknown) {
      showAlert({
        title: 'Export Schema Failed',
        message: err instanceof Error ? err.message : 'Unable to export schema JSON.',
        type: 'error',
      });
    }
  };

  const handleCheckoutVersion = async (commitId: string) => {
    if (!selectedTable) return;
    setCheckingOut(commitId);
    try {
      await checkoutTableVersion(selectedTable, commitId);
      await fetchTables(selectedTable);
      await fetchInspector(selectedTable, 'edits');
      onRefreshData?.();
    } catch (err: unknown) {
      showAlert({
        title: 'Version Switch Failed',
        message: err instanceof Error ? err.message : 'Unable to switch table version.',
        type: 'error',
      });
    } finally {
      setCheckingOut(null);
    }
  };

  const selectedTableObj = tables.find((t) => t.table_name === selectedTable) || null;
  const pendingEditCount = Object.keys(editedCells).length;

  return (
    <div className="flex flex-col gap-4 pb-6">
      {/* Hidden multi-source upload input */}
      <input
        ref={fileInputRef}
        type="file"
        accept=".csv,.xlsx,.xls"
        className="hidden"
        onChange={handleAddDataSource}
      />

      {/* 1. Top Header Banner (Single-Line Alignment) */}
      <div className="bg-white border border-[#E2E8F0] rounded-2xl p-4 px-5 shadow-2xs flex items-center justify-between gap-4">
        <div className="flex items-center gap-3 min-w-0">
          <div className="w-10 h-10 rounded-xl bg-blue-50 border border-blue-100 flex items-center justify-center text-blue-600 shadow-2xs shrink-0">
            <Database className="w-5 h-5" />
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <h1 className="text-lg font-extrabold text-[#0F172A] tracking-tight truncate">
                Data Sources & Hygiene Hub
              </h1>
              <span className="bg-slate-100 text-slate-700 text-[11px] font-semibold px-2.5 py-0.5 rounded-full shrink-0">
                {tables.length} {tables.length === 1 ? 'Table' : 'Tables'} · {totalRows.toLocaleString()} rows
              </span>
              {totalQuarantine > 0 && (
                <span className="bg-[#FEF2F2] border border-[#FECACA] text-[#DC2626] text-[11px] font-bold px-2.5 py-0.5 rounded-full shrink-0">
                  {totalQuarantine} flagged
                </span>
              )}
            </div>
            <p className="text-xs text-[#64748B] mt-0.5 truncate">
              Manage tables, inspect schemas & repair flagged rows.
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {tables.length > 0 && (
            <>
              <button
                onClick={() => setShowExportModal(true)}
                title="Export selected tables as Excel workbook (.xlsx) or separate CSV files"
                className="bg-[#F8FAFC] hover:bg-slate-100 text-[#0F172A] border border-[#E2E8F0] text-xs font-semibold px-3.5 py-2 rounded-xl flex items-center gap-1.5 transition-colors shadow-2xs cursor-pointer"
              >
                <Download className="w-3.5 h-3.5 text-emerald-600" />
                <span>Export</span>
              </button>
              <button
                onClick={handleExportSchema}
                title="Export complete multi-table MCP schema JSON (with required fields & types)"
                className="bg-[#F8FAFC] hover:bg-slate-100 text-[#0F172A] border border-[#E2E8F0] text-xs font-semibold px-3.5 py-2 rounded-xl flex items-center gap-1.5 transition-colors shadow-2xs cursor-pointer"
              >
                <FileJson className="w-3.5 h-3.5 text-blue-600" />
                <span>Export Schema</span>
              </button>
            </>
          )}

          <button
            onClick={() => fileInputRef.current?.click()}
            disabled={uploading}
            className="bg-[#2563EB] hover:bg-[#1D4ED8] text-white text-xs font-semibold px-4 py-2 rounded-xl flex items-center gap-1.5 transition-colors shadow-xs cursor-pointer disabled:opacity-50"
          >
            <Plus className="w-4 h-4" />
            <span>{uploading ? 'Adding Data...' : 'Add Data Source'}</span>
          </button>
        </div>
      </div>

      {/* 2. Data Cards Grid */}
      {loadingTables ? (
        <div className="bg-white border border-[#E2E8F0] rounded-2xl p-8 text-center text-xs text-slate-500">
          Loading tables from in-memory DuckDB...
        </div>
      ) : tables.length === 0 ? (
        <div className="bg-white border-2 border-dashed border-slate-200 rounded-2xl p-10 text-center flex flex-col items-center justify-center">
          <Database className="w-8 h-8 text-slate-300 mb-2" />
          <p className="text-sm font-bold text-slate-800">No Data Sources Loaded</p>
          <p className="text-xs text-slate-500 mt-1 mb-4">Upload one or more CSV / Excel files to begin.</p>
          <button
            onClick={() => fileInputRef.current?.click()}
            className="bg-[#2563EB] hover:bg-[#1D4ED8] text-white text-xs font-semibold px-4 py-2 rounded-xl flex items-center gap-1.5 cursor-pointer"
          >
            <Plus className="w-4 h-4" />
            <span>Add Data Source</span>
          </button>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
          {tables.map((tbl) => {
            const isSelected = tbl.table_name === selectedTable;
            return (
              <div
                key={tbl.table_name}
                onClick={() => setSelectedTable(tbl.table_name)}
                className={`bg-white rounded-2xl p-4 border transition-all cursor-pointer flex flex-col justify-between gap-3 shadow-2xs ${
                  isSelected
                    ? 'border-blue-500 ring-2 ring-blue-100'
                    : 'border-[#E2E8F0] hover:border-slate-300'
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0 flex-1">
                    {renamingTable === tbl.table_name ? (
                      <form
                        onSubmit={(e) => handleConfirmRename(e, tbl.table_name)}
                        onClick={(e) => e.stopPropagation()}
                        className="flex items-center gap-1"
                      >
                        <input
                          type="text"
                          value={renameDraft}
                          autoFocus
                          onChange={(e) => setRenameDraft(e.target.value)}
                          className="w-full max-w-[140px] px-2 py-0.5 text-xs font-mono font-bold border border-blue-400 rounded-md focus:outline-none focus:ring-1 focus:ring-blue-500"
                        />
                        <button
                          type="submit"
                          title="Save name"
                          className="p-1 text-emerald-600 hover:bg-emerald-50 rounded cursor-pointer"
                        >
                          <Check className="w-3.5 h-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            setRenamingTable(null);
                          }}
                          title="Cancel"
                          className="p-1 text-slate-400 hover:bg-slate-100 rounded cursor-pointer"
                        >
                          <X className="w-3.5 h-3.5" />
                        </button>
                      </form>
                    ) : (
                      <div className="flex items-center gap-1.5">
                        <Table className={`w-4 h-4 shrink-0 ${isSelected ? 'text-blue-600' : 'text-slate-400'}`} />
                        <h3 className="text-sm font-bold text-slate-900 font-mono truncate" title={tbl.table_name}>
                          {tbl.table_name}
                        </h3>
                        <button
                          onClick={(e) => handleStartRename(e, tbl.table_name)}
                          title="Rename table"
                          className="p-0.5 text-slate-300 hover:text-blue-600 rounded transition-colors cursor-pointer shrink-0"
                        >
                          <Pencil className="w-3 h-3" />
                        </button>
                      </div>
                    )}
                    <p className="text-[11px] text-slate-500 truncate mt-0.5" title={tbl.file_name}>
                      {tbl.file_name}
                    </p>
                  </div>

                  {tbl.quarantine_rows > 0 ? (
                    <span className="bg-[#FEF2F2] border border-[#FECACA] text-[#DC2626] text-[10px] font-bold px-2 py-0.5 rounded-full shrink-0">
                      {tbl.quarantine_rows} flagged
                    </span>
                  ) : (
                    <span className="bg-[#ECFDF5] border border-[#A7F3D0] text-[#059669] text-[10px] font-semibold px-2 py-0.5 rounded-full shrink-0">
                      100% clean
                    </span>
                  )}
                </div>

                <div className="flex items-center justify-between pt-2 border-t border-slate-100 text-[11px]">
                  <span className="text-slate-600 font-medium">
                    {tbl.total_rows.toLocaleString()} rows · {tbl.columns_count} cols
                  </span>

                  <div className="flex items-center gap-1.5">
                    {tbl.is_primary ? (
                      <span className="inline-flex items-center gap-1 text-[10px] font-semibold bg-blue-50 text-blue-700 border border-blue-100 px-2 py-0.5 rounded-md">
                        <Star className="w-3 h-3 fill-blue-600 text-blue-600" />
                        Primary
                      </span>
                    ) : (
                      <button
                        onClick={(e) => handleSetPrimary(e, tbl.table_name)}
                        title="Set as primary clean_data table"
                        className="text-[10px] font-semibold text-slate-500 hover:text-blue-600 bg-slate-50 hover:bg-blue-50 border border-slate-200 px-2 py-0.5 rounded-md transition-colors cursor-pointer"
                      >
                        Set Primary
                      </button>
                    )}

                    <button
                      onClick={(e) => handleDeleteTable(e, tbl.table_name)}
                      title={`Delete ${tbl.table_name}`}
                      className="p-1 text-slate-400 hover:text-red-600 hover:bg-red-50 rounded-md transition-colors cursor-pointer"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* 3. Verified & Editable Join Links Bar */}
      <JoinLinksPanel
        tables={tables}
        relationships={relationships}
        onChange={(next) => setRelationships(next)}
      />

      {/* 4. In-Page Table Inspector (Schema & Validation + Quarantine & Repair + Preview) */}
      {selectedTableObj && (
        <div className="bg-white border border-[#E2E8F0] rounded-2xl shadow-2xs overflow-hidden">
          {/* Inspector Header & Sub-tabs */}
          <div className="p-4 px-5 border-b border-slate-100 flex items-center justify-between flex-wrap gap-3 bg-slate-50/50">
            <div className="flex items-center gap-2">
              <span className="text-xs font-semibold text-slate-500">Inspecting:</span>
              <code className="text-xs font-mono font-bold text-slate-900 bg-white border border-slate-200 px-2.5 py-1 rounded-lg">
                {selectedTableObj.table_name}
              </code>
            </div>

            <div className="flex items-center gap-1.5 bg-slate-100 p-1 rounded-xl">
              <button
                onClick={() => setActiveTab('schema')}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
                  activeTab === 'schema'
                    ? 'bg-white text-blue-600 shadow-2xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                <Table className="w-3.5 h-3.5" />
                <span>Schema & Validation</span>
              </button>

              <button
                onClick={() => setActiveTab('quarantine')}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
                  activeTab === 'quarantine'
                    ? 'bg-white text-blue-600 shadow-2xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                <AlertTriangle className={`w-3.5 h-3.5 ${selectedTableObj.quarantine_rows > 0 ? 'text-red-500' : ''}`} />
                <span>Quarantine & Repair ({selectedTableObj.quarantine_rows})</span>
              </button>

              <button
                onClick={() => setActiveTab('preview')}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
                  activeTab === 'preview'
                    ? 'bg-white text-blue-600 shadow-2xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                <Eye className="w-3.5 h-3.5" />
                <span>Data Preview</span>
              </button>

              <button
                onClick={() => setActiveTab('edits')}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
                  activeTab === 'edits'
                    ? 'bg-white text-blue-600 shadow-2xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                <History className="w-3.5 h-3.5" />
                <span>Edits ({selectedTableObj.commits_count ?? 0})</span>
              </button>

              <button
                onClick={() => setActiveTab('files')}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
                  activeTab === 'files'
                    ? 'bg-white text-blue-600 shadow-2xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                <ImageIcon className="w-3.5 h-3.5" />
                <span>Files ({selectedTableObj.assets_count ?? 0})</span>
              </button>

              <button
                onClick={() => setActiveTab('airlock')}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
                  activeTab === 'airlock'
                    ? 'bg-white text-emerald-700 shadow-2xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                <Shield className="w-3.5 h-3.5" />
                <span>Security Panel</span>
              </button>
            </div>
          </div>

          {/* Inspector Body */}
          <div className="p-5">
            {loadingInspector ? (
              <div className="py-8 text-center text-xs text-slate-400">
                Inspecting {selectedTableObj.table_name} in DuckDB...
              </div>
            ) : activeTab === 'schema' && schemaDetail ? (
              <div className="space-y-4">
                <div className="flex items-center justify-between flex-wrap gap-2">
                  <p className="text-xs text-slate-500">
                    Check columns that must be non-null for <code className="font-mono text-slate-700">{schemaDetail.table_name}</code>. Rows missing required values are flagged to Quarantine.
                  </p>
                  <button
                    onClick={handleSaveValidation}
                    disabled={savingValidation}
                    className="bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold px-3.5 py-1.5 rounded-lg flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
                  >
                    <RefreshCw className={`w-3.5 h-3.5 ${savingValidation ? 'animate-spin' : ''}`} />
                    <span>{savingValidation ? 'Re-validating...' : 'Apply Validation Rules'}</span>
                  </button>
                </div>

                <div className="overflow-x-auto border border-slate-200 rounded-xl">
                  <table className="w-full text-left border-collapse text-xs">
                    <thead>
                      <tr className="bg-slate-50 border-b border-slate-200 text-slate-500 font-semibold">
                        <th className="py-2.5 px-3">Required</th>
                        <th className="py-2.5 px-3">Column Name</th>
                        <th className="py-2.5 px-3">Type</th>
                        <th className="py-2.5 px-3">Nulls</th>
                        <th className="py-2.5 px-3">Completeness</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {schemaDetail.columns.map((col) => {
                        const isReq = reqCols.includes(col.name);
                        const completeness = Math.max(0, Math.round(100 - col.null_percentage));
                        return (
                          <tr key={col.name} className="hover:bg-slate-50/70">
                            <td className="py-2.5 px-3">
                              <input
                                type="checkbox"
                                checked={isReq}
                                onChange={() => handleToggleRequiredCol(col.name)}
                                className="w-4 h-4 rounded border-slate-300 text-blue-600 cursor-pointer"
                              />
                            </td>
                            <td className="py-2.5 px-3 font-mono font-semibold text-slate-800">
                              {col.name}
                            </td>
                            <td className="py-2.5 px-3 font-mono text-slate-500">
                              {col.dtype || 'VARCHAR'}
                            </td>
                            <td className="py-2.5 px-3 text-slate-600">
                              {col.null_count} / {col.total_rows}
                            </td>
                            <td className="py-2.5 px-3 w-48">
                              <div className="flex items-center gap-2">
                                <div className="flex-1 h-2 bg-slate-100 rounded-full overflow-hidden">
                                  <div
                                    style={{ width: `${completeness}%` }}
                                    className={`h-full rounded-full ${
                                      completeness === 100 ? 'bg-emerald-500' : completeness > 70 ? 'bg-blue-500' : 'bg-amber-500'
                                    }`}
                                  />
                                </div>
                                <span className="font-mono text-[11px] font-semibold text-slate-600 w-9 text-right">
                                  {completeness}%
                                </span>
                              </div>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            ) : activeTab === 'quarantine' && quarantineData ? (
              <div className="space-y-4">
                <div className="flex items-center justify-between flex-wrap gap-2">
                  <p className="text-xs text-slate-500">
                    Showing flagged rows (<code className="font-mono text-red-600">__is_valid_audit = 0</code>) for <strong>{quarantineData.table_name}</strong> only. Edit cells inline and save.
                  </p>
                  <button
                    onClick={handleSaveRepairs}
                    disabled={pendingEditCount === 0 || savingRepairs}
                    className="bg-[#2563EB] hover:bg-[#1D4ED8] disabled:bg-slate-200 disabled:text-slate-400 text-white text-xs font-semibold px-4 py-1.5 rounded-lg flex items-center gap-1.5 transition-colors cursor-pointer disabled:cursor-not-allowed"
                  >
                    <Save className="w-3.5 h-3.5" />
                    <span>{savingRepairs ? 'Saving...' : `Save Repairs (${pendingEditCount})`}</span>
                  </button>
                </div>

                {quarantineData.records.length === 0 ? (
                  <div className="bg-emerald-50/60 border border-emerald-100 rounded-xl p-8 text-center flex flex-col items-center">
                    <CheckCircle2 className="w-8 h-8 text-emerald-500 mb-2" />
                    <p className="text-sm font-bold text-slate-800">All Rows Clean in {quarantineData.table_name}</p>
                    <p className="text-xs text-slate-500 mt-0.5">
                      No records failed validation criteria. Toggle required columns in Schema & Validation if needed.
                    </p>
                  </div>
                ) : (
                  <div className="overflow-x-auto border border-slate-200 rounded-xl max-h-[380px] overflow-y-auto">
                    <table className="w-full text-left border-collapse text-xs">
                      <thead className="sticky top-0 bg-slate-50 border-b border-slate-200 z-10">
                        <tr className="text-slate-500 font-semibold">
                          <th className="py-2.5 px-3 w-14">#</th>
                          {(quarantineData.columns || []).map((col) => (
                            <th key={col} className="py-2.5 px-3 font-mono whitespace-nowrap">
                              {col}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {quarantineData.records.map((rec) => {
                          const rowIdx = rec._row_index;
                          return (
                            <tr key={rowIdx} className="hover:bg-slate-50/70">
                              <td className="py-2 px-3 font-mono text-slate-400">{rowIdx}</td>
                              {(quarantineData.columns || []).map((col) => {
                                const editedVal = editedCells[rowIdx]?.[col];
                                const displayVal =
                                  editedVal !== undefined
                                    ? editedVal
                                    : rec[col] === null || rec[col] === undefined
                                    ? ''
                                    : String(rec[col]);
                                const isNull = rec[col] === null || rec[col] === undefined || rec[col] === '';
                                return (
                                  <td key={col} className="py-1.5 px-2 min-w-[140px]">
                                    <input
                                      type="text"
                                      value={displayVal}
                                      placeholder="NULL"
                                      onChange={(e) => handleCellChange(rowIdx, col, e.target.value)}
                                      className={`w-full px-2 py-1 rounded-md border text-xs font-mono focus:outline-none focus:ring-1 focus:ring-blue-500 ${
                                        editedVal !== undefined
                                          ? 'border-blue-400 bg-blue-50/40 text-slate-900'
                                          : isNull
                                          ? 'border-red-200 bg-red-50/50 text-red-700 placeholder-red-300'
                                          : 'border-slate-200 bg-white text-slate-800'
                                      }`}
                                    />
                                  </td>
                                );
                              })}
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            ) : activeTab === 'preview' && previewData ? (
              <div className="space-y-3">
                <div className="flex items-center justify-between flex-wrap gap-2">
                  <p className="text-xs text-slate-500">
                    Showing up to 50 verified clean rows from <code className="font-mono text-slate-700">{previewData.table_name}</code> ({previewData.total_clean.toLocaleString()} total clean).
                  </p>
                </div>
                <div className="overflow-x-auto border border-slate-200 rounded-xl max-h-[380px] overflow-y-auto">
                  <table className="w-full text-left border-collapse text-xs">
                    <thead className="sticky top-0 bg-slate-50 border-b border-slate-200 z-10">
                      <tr className="text-slate-500 font-semibold">
                        <th className="py-2 px-3 w-10">#</th>
                        {previewData.columns.map((col) => (
                          <th key={col} className="py-2 px-3 font-mono whitespace-nowrap">
                            {col}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {previewData.rows.map((row, rIdx) => (
                        <tr key={rIdx} className="hover:bg-slate-50/70">
                          <td className="py-2 px-3 font-mono text-slate-400">{rIdx + 1}</td>
                          {previewData.columns.map((col) => {
                            const v = row[col];
                            const strVal = v !== null && v !== undefined ? String(v) : '';
                            const imgMatch = strVal.match(/\[img:([^\]]+)\]/);
                            return (
                              <td key={col} className="py-2 px-3 text-slate-700 max-w-[220px] truncate">
                                {v === null || v === undefined ? (
                                  <span className="text-[10px] font-mono text-slate-300">NULL</span>
                                ) : imgMatch ? (
                                  <button
                                    type="button"
                                    onClick={() => setPreviewImage(imgMatch[1])}
                                    className="inline-flex items-center gap-1.5 text-xs font-mono font-semibold text-blue-600 hover:text-blue-800 hover:underline cursor-pointer"
                                  >
                                    <img
                                      src={getAssetUrl(imgMatch[1])}
                                      alt={imgMatch[1]}
                                      className="w-5 h-5 rounded object-cover border border-slate-200 shrink-0"
                                    />
                                    <span className="truncate">{imgMatch[1]}</span>
                                  </button>
                                ) : (
                                  strVal
                                )}
                              </td>
                            );
                          })}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            ) : activeTab === 'edits' && historyData ? (
              <div className="space-y-3">
                <div className="flex items-center justify-between flex-wrap gap-2">
                  <p className="text-xs text-slate-500">
                    Non-destructive version history for <code className="font-mono text-slate-700">{historyData.table_name}</code>. Switching versions loads that commit into DuckDB without deleting newer edits.
                  </p>
                  <span className="text-[11px] font-mono font-semibold px-2.5 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200">
                    Active HEAD: {historyData.head_commit_id}
                  </span>
                </div>

                <div className="border border-slate-200 rounded-xl divide-y divide-slate-100">
                  {historyData.versions.map((ver) => (
                    <div
                      key={ver.commit_id}
                      className={`p-3.5 flex items-center justify-between gap-3 flex-wrap ${
                        ver.is_active ? 'bg-emerald-50/40' : 'bg-white hover:bg-slate-50/70'
                      }`}
                    >
                      <div className="flex items-start gap-3 min-w-0">
                        <span
                          className={`font-mono text-xs font-bold px-2 py-0.5 rounded-lg border shrink-0 mt-0.5 ${
                            ver.is_active
                              ? 'bg-emerald-600 text-white border-emerald-600'
                              : 'bg-slate-100 text-slate-700 border-slate-200'
                          }`}
                        >
                          {ver.commit_id}
                        </span>
                        <div className="min-w-0">
                          <div className="flex items-center gap-2 flex-wrap">
                            <span className="text-xs font-bold text-slate-900">{ver.summary}</span>
                            <span
                              className={`text-[10px] font-semibold px-2 py-0.5 rounded-full border ${
                                ver.author === 'AI MCP'
                                  ? 'bg-indigo-50 text-indigo-700 border-indigo-200'
                                  : 'bg-slate-100 text-slate-600 border-slate-200'
                              }`}
                            >
                              {ver.author}
                            </span>
                            {ver.is_active && (
                              <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800">
                                Active (Main)
                              </span>
                            )}
                          </div>
                          <p className="text-[11px] text-slate-500 mt-0.5 font-mono">
                            {ver.clean_rows.toLocaleString()} clean / {ver.row_count.toLocaleString()} total rows · {ver.timestamp}
                          </p>
                        </div>
                      </div>

                      {!ver.is_active && (
                        <button
                          type="button"
                          disabled={checkingOut !== null}
                          onClick={() => handleCheckoutVersion(ver.commit_id)}
                          className="px-3 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-blue-50 hover:border-blue-300 hover:text-blue-700 text-xs font-semibold text-slate-700 transition-colors cursor-pointer shrink-0 disabled:opacity-50"
                        >
                          {checkingOut === ver.commit_id ? 'Loading...' : 'Set as Main'}
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            ) : activeTab === 'files' ? (
              <div className="space-y-3">
                <p className="text-xs text-slate-500">
                  Extracted embedded images for <code className="font-mono text-slate-700">{selectedTableObj.table_name}</code>, stored as <code className="font-mono">tablename_cell.ext</code> and linked via <code className="font-mono">[img:...]</code> placeholders.
                </p>
                {tableAssets.length === 0 ? (
                  <div className="py-8 text-center text-xs text-slate-400 border border-dashed border-slate-200 rounded-xl">
                    No embedded images were found in this table.
                  </div>
                ) : (
                  <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-3">
                    {tableAssets.map((asset) => (
                      <div
                        key={asset.filename}
                        className="border border-slate-200 rounded-xl overflow-hidden bg-white hover:border-blue-300 transition-colors flex flex-col"
                      >
                        <button
                          type="button"
                          onClick={() => setPreviewImage(asset.filename)}
                          className="h-28 bg-slate-50 flex items-center justify-center overflow-hidden cursor-pointer"
                        >
                          <img
                            src={getAssetUrl(asset.filename)}
                            alt={asset.filename}
                            className="max-h-full max-w-full object-contain"
                          />
                        </button>
                        <div className="p-2.5 border-t border-slate-100 flex items-center justify-between gap-2">
                          <div className="min-w-0">
                            <div className="text-[11px] font-mono font-bold text-slate-800 truncate">
                              {asset.filename}
                            </div>
                            <div className="text-[10px] text-slate-400">
                              Cell {asset.cell} · {(asset.size_bytes / 1024).toFixed(1)} KB
                            </div>
                          </div>
                          <a
                            href={getAssetUrl(asset.filename)}
                            download={asset.filename}
                            className="p-1.5 rounded-lg border border-slate-200 text-slate-500 hover:text-blue-600 hover:bg-blue-50 shrink-0"
                            title="Download image"
                          >
                            <Download className="w-3.5 h-3.5" />
                          </a>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ) : activeTab === 'airlock' ? (
              <AirlockPanel tableName={selectedTableObj.table_name} />
            ) : null}
          </div>
        </div>
      )}

      {previewImage && (
        <div
          className="fixed inset-0 z-50 bg-slate-900/70 backdrop-blur-xs flex items-center justify-center p-4"
          onClick={() => setPreviewImage(null)}
        >
          <div
            className="bg-white rounded-2xl shadow-2xl max-w-2xl w-full overflow-hidden border border-slate-200"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-4 py-3 border-b border-slate-100 flex items-center justify-between">
              <span className="text-xs font-mono font-bold text-slate-800">{previewImage}</span>
              <div className="flex items-center gap-2">
                <a
                  href={getAssetUrl(previewImage)}
                  download={previewImage}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold"
                >
                  <Download className="w-3.5 h-3.5" />
                  <span>Download</span>
                </a>
                <button
                  type="button"
                  onClick={() => setPreviewImage(null)}
                  className="p-1 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 cursor-pointer"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>
            <div className="p-4 bg-slate-50 flex items-center justify-center max-h-[70vh] overflow-auto">
              <img
                src={getAssetUrl(previewImage)}
                alt={previewImage}
                className="max-w-full max-h-[62vh] object-contain rounded-lg shadow-xs"
              />
            </div>
          </div>
        </div>
      )}

      {showExportModal && (
        <ExportModal
          tables={tables}
          onClose={() => setShowExportModal(false)}
          onError={(msg) =>
            showAlert({
              title: 'Export Failed',
              message: msg,
              type: 'error',
            })
          }
        />
      )}

      {pendingInspection && (
        <SmartImportModal
          inspection={pendingInspection}
          isSubmitting={confirmingImport}
          onSwitchSheet={handleSwitchStagedSheet}
          onConfirm={handleConfirmSmartImport}
          onCancel={() => {
            cancelStagedUpload(pendingInspection.staging_id);
            setPendingInspection(null);
          }}
        />
      )}
    </div>
  );
};
