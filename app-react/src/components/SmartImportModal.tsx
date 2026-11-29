import React, { useState } from 'react';
import {
  FileSpreadsheet,
  Sparkles,
  Columns2,
  Table2,
  Grid3X3,
  Check,
  X,
} from 'lucide-react';
import type { SheetInspectionResponse } from '../services/api';

interface SmartImportModalProps {
  inspection: SheetInspectionResponse;
  isSubmitting: boolean;
  onSwitchSheet: (sheetName: string) => void;
  onConfirm: (strategy: 'cleaned' | 'raw' | 'all_sheets', selectedTables: string[]) => void;
  onCancel: () => void;
}

function roleBadgeClass(role: string): string {
  if (role.startsWith('SECTION_TITLE')) return 'bg-purple-100 text-purple-700 border-purple-200';
  if (role === 'HEADER') return 'bg-blue-100 text-blue-700 border-blue-200';
  if (role === 'SUBHEADER') return 'bg-amber-100 text-amber-800 border-amber-200';
  if (role === 'SUBTOTAL') return 'bg-emerald-100 text-emerald-700 border-emerald-200';
  if (role === 'METADATA') return 'bg-slate-200 text-slate-600 border-slate-300';
  if (role === 'BLANK') return 'bg-slate-50 text-slate-300 border-slate-100';
  return 'bg-white text-slate-400 border-slate-200';
}

function shortRoleLabel(role: string): string {
  if (role.startsWith('SECTION_TITLE')) return 'Title';
  if (role === 'HEADER') return 'Header';
  if (role === 'SUBHEADER') return 'Section';
  if (role === 'SUBTOTAL') return 'Subtotal';
  if (role === 'METADATA') return 'Banner';
  if (role === 'BLANK') return '—';
  return 'Row';
}

export const SmartImportModal: React.FC<SmartImportModalProps> = ({
  inspection,
  isSubmitting,
  onSwitchSheet,
  onConfirm,
  onCancel,
}) => {
  const [viewMode, setViewMode] = useState<'split' | 'exact' | 'cleaned'>('split');
  const [activeCleanIdx, setActiveCleanIdx] = useState(0);
  const [selectedTables, setSelectedTables] = useState<string[]>(() =>
    inspection.cleaned_tables.map((t) => t.table_name)
  );

  // Reset selected tables if sheet changes
  React.useEffect(() => {
    setSelectedTables(inspection.cleaned_tables.map((t) => t.table_name));
    setActiveCleanIdx(0);
  }, [inspection.active_sheet, inspection.staging_id]);

  const toggleTable = (name: string) => {
    setSelectedTables((prev) =>
      prev.includes(name) ? prev.filter((t) => t !== name) : [...prev, name]
    );
  };

  const activeCleaned = inspection.cleaned_tables[activeCleanIdx] || inspection.cleaned_tables[0];

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/55 flex items-center justify-center p-4">
      <div className="bg-white border border-slate-200 rounded-2xl shadow-2xl w-full max-w-[1440px] h-[88vh] flex flex-col overflow-hidden">
        {/* Pinned Top Header */}
        <div className="bg-white border-b border-slate-200 px-5 py-3 flex items-center justify-between gap-4 flex-wrap shrink-0">
          <div className="flex items-center gap-3 min-w-0">
            <div className="w-8 h-8 rounded-xl bg-blue-50 border border-blue-100 flex items-center justify-center text-blue-600 shrink-0">
              <FileSpreadsheet className="w-4 h-4" />
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-2 flex-wrap">
                <h2 className="text-sm font-bold text-slate-900 truncate">
                  Smart Sheet Inspector · {inspection.filename}
                </h2>
                <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-blue-50 text-blue-700 border border-blue-200">
                  {inspection.total_rows} × {inspection.total_cols} cells
                </span>
                {inspection.is_messy_or_matrix && (
                  <span className="inline-flex items-center gap-1 text-[11px] font-semibold px-2 py-0.5 rounded-full bg-amber-50 text-amber-800 border border-amber-200">
                    <Sparkles className="w-3 h-3" />
                    {inspection.cleaned_tables.length} clean table
                    {inspection.cleaned_tables.length === 1 ? '' : 's'} extracted
                  </span>
                )}
              </div>
              <p className="text-[11px] text-slate-500 truncate mt-0.5">
                Compare the exact uploaded Excel layout against the decomposed, SQL-ready tables before importing into DuckDB.
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <div className="flex items-center bg-slate-100 p-0.5 rounded-lg text-xs font-semibold">
              <button
                type="button"
                onClick={() => setViewMode('split')}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md cursor-pointer transition-colors ${
                  viewMode === 'split' ? 'bg-white text-blue-600 shadow-2xs' : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                <Columns2 className="w-3.5 h-3.5" />
                <span>Side-by-Side</span>
              </button>
              <button
                type="button"
                onClick={() => setViewMode('exact')}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md cursor-pointer transition-colors ${
                  viewMode === 'exact' ? 'bg-white text-blue-600 shadow-2xs' : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                <Grid3X3 className="w-3.5 h-3.5" />
                <span>Exact Excel</span>
              </button>
              <button
                type="button"
                onClick={() => setViewMode('cleaned')}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md cursor-pointer transition-colors ${
                  viewMode === 'cleaned' ? 'bg-white text-blue-600 shadow-2xs' : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                <Table2 className="w-3.5 h-3.5" />
                <span>Cleaned Tables</span>
              </button>
            </div>

            <button
              type="button"
              onClick={onCancel}
              className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 cursor-pointer"
              title="Close"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Flush Dual-Pane Body (Zero Outer Padding) */}
        <div className="flex-1 min-h-0 flex divide-x divide-slate-200 overflow-hidden bg-white">
          {/* Exact Excel Pane */}
          {(viewMode === 'split' || viewMode === 'exact') && (
            <div
              className={`${
                viewMode === 'split' ? 'w-1/2' : 'w-full'
              } flex flex-col min-h-0 overflow-hidden`}
            >
              <div className="px-4 py-2 border-b border-slate-200 bg-slate-50/80 flex items-center justify-between gap-2 shrink-0">
                <div className="flex items-center gap-2">
                  <Grid3X3 className="w-3.5 h-3.5 text-emerald-600" />
                  <span className="text-xs font-bold text-slate-800">Exact Uploaded Sheet</span>
                  <span className="text-[11px] text-slate-400">
                    (first {inspection.exact_grid.rows.length} rows)
                  </span>
                </div>
                <span className="text-[10px] font-mono text-slate-500">
                  Tab: {inspection.active_sheet}
                </span>
              </div>

              <div
                className="flex-1 overflow-auto scrollbar-thin scrollbar-thumb-slate-200"
                style={{ contain: 'strict' }}
              >
                <table className="border-collapse text-[11px] w-max min-w-full">
                  <thead className="sticky top-0 z-20 bg-slate-100 border-b border-slate-300">
                    <tr>
                      <th className="sticky left-0 z-30 bg-slate-100 border-r border-slate-300 px-2 py-1 text-center font-mono text-slate-500 w-9">
                        #
                      </th>
                      <th className="border-r border-slate-300 px-2 py-1 text-center font-semibold text-slate-500 w-16">
                        Role
                      </th>
                      {inspection.exact_grid.col_letters.map((letter) => (
                        <th
                          key={letter}
                          className="border-r border-slate-200 px-2.5 py-1 text-center font-mono font-semibold text-slate-600 min-w-[84px]"
                        >
                          {letter}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {inspection.exact_grid.rows.map((row) => (
                      <tr key={row.row_number} className="border-b border-slate-100">
                        <td className="sticky left-0 z-10 bg-slate-50 border-r border-slate-200 px-2 py-1 text-center font-mono text-slate-400">
                          {row.row_number}
                        </td>
                        <td className="border-r border-slate-200 px-1.5 py-0.5 text-center">
                          <span
                            className={`inline-block text-[9px] font-bold px-1.5 py-0.5 rounded border ${roleBadgeClass(
                              row.role
                            )}`}
                          >
                            {shortRoleLabel(row.role)}
                          </span>
                        </td>
                        {row.cells.map((cell) => {
                          if (cell.is_merged_child) return null;
                          const displayVal =
                            cell.value === null || cell.value === undefined ? '' : String(cell.value);
                          return (
                            <td
                              key={cell.col}
                              colSpan={cell.col_span > 1 ? cell.col_span : undefined}
                              rowSpan={cell.row_span > 1 ? cell.row_span : undefined}
                              style={cell.bg_color ? { backgroundColor: cell.bg_color } : undefined}
                              title={displayVal}
                              className={`border-r border-slate-100 px-2.5 py-1 max-w-[220px] truncate ${
                                cell.is_bold ? 'font-bold text-slate-900' : 'text-slate-700'
                              }`}
                            >
                              {displayVal}
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {/* Excel Sheet Tabs */}
              {inspection.sheets.length > 0 && (
                <div className="px-4 py-1.5 border-t border-slate-200 bg-slate-50 flex items-center gap-1.5 overflow-x-auto shrink-0">
                  {inspection.sheets.map((sh) => (
                    <button
                      key={sh}
                      type="button"
                      onClick={() => onSwitchSheet(sh)}
                      className={`px-2.5 py-1 rounded-md text-[11px] font-semibold cursor-pointer transition-colors whitespace-nowrap ${
                        sh === inspection.active_sheet
                          ? 'bg-white text-emerald-700 border border-slate-300 shadow-2xs'
                          : 'text-slate-500 hover:bg-slate-200/60'
                      }`}
                    >
                      {sh}
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* Cleaned Output Pane */}
          {(viewMode === 'split' || viewMode === 'cleaned') && (
            <div
              className={`${
                viewMode === 'split' ? 'w-1/2' : 'w-full'
              } flex flex-col min-h-0 overflow-hidden`}
            >
              <div className="px-4 py-2 border-b border-slate-200 bg-slate-50/80 flex items-center justify-between gap-2 shrink-0 flex-wrap">
                <div className="flex items-center gap-2">
                  <Table2 className="w-3.5 h-3.5 text-blue-600" />
                  <span className="text-xs font-bold text-slate-800">Cleaned &amp; Tidy DuckDB Tables</span>
                </div>
                <span className="text-[11px] text-slate-500">
                  {selectedTables.length} of {inspection.cleaned_tables.length} selected
                </span>
              </div>

              {/* Extracted Table Selector Pills */}
              <div className="px-4 py-2 border-b border-slate-200 flex items-center gap-2 flex-wrap shrink-0 bg-white">
                {inspection.cleaned_tables.map((tbl, idx) => {
                  const isChecked = selectedTables.includes(tbl.table_name);
                  const isActive = idx === activeCleanIdx;
                  return (
                    <div
                      key={tbl.table_name}
                      className={`inline-flex items-center gap-1.5 rounded-lg border px-2 py-1 text-xs transition-colors ${
                        isActive
                          ? 'border-blue-400 bg-blue-50/70 text-blue-900'
                          : 'border-slate-200 bg-slate-50 text-slate-700'
                      }`}
                    >
                      <button
                        type="button"
                        onClick={() => toggleTable(tbl.table_name)}
                        className={`w-4 h-4 rounded flex items-center justify-center border cursor-pointer ${
                          isChecked
                            ? 'bg-blue-600 border-blue-600 text-white'
                            : 'bg-white border-slate-300'
                        }`}
                        title={isChecked ? 'Exclude table' : 'Include table'}
                      >
                        {isChecked && <Check className="w-3 h-3" />}
                      </button>
                      <button
                        type="button"
                        onClick={() => setActiveCleanIdx(idx)}
                        className="font-mono font-bold cursor-pointer"
                      >
                        {tbl.table_name}
                      </button>
                      <span className="text-[10px] text-slate-500">
                        ({tbl.row_count} rows)
                      </span>
                    </div>
                  );
                })}
              </div>

              {/* Clean Table Preview */}
              <div
                className="flex-1 overflow-auto scrollbar-thin scrollbar-thumb-slate-200"
                style={{ contain: 'strict' }}
              >
                {!activeCleaned || activeCleaned.preview.length === 0 ? (
                  <div className="h-full flex items-center justify-center text-xs text-slate-400 p-8">
                    No clean rows extracted for this view.
                  </div>
                ) : (
                  <table className="w-full text-left border-collapse text-xs">
                    <thead className="sticky top-0 bg-slate-50 border-b border-slate-200 z-10">
                      <tr className="text-slate-600 font-semibold">
                        {activeCleaned.columns.map((col) => (
                          <th key={col} className="py-2 px-3.5 font-mono whitespace-nowrap">
                            {col}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {activeCleaned.preview.map((row, idx) => (
                        <tr key={idx}>
                          {activeCleaned.columns.map((col) => {
                            const val = row[col];
                            const isBool = typeof val === 'boolean';
                            return (
                              <td
                                key={col}
                                className="py-1.5 px-3.5 text-slate-700 whitespace-nowrap max-w-[220px] truncate"
                                title={String(val ?? '')}
                              >
                                {isBool ? (
                                  <span
                                    className={`text-[10px] font-mono px-1.5 py-0.5 rounded ${
                                      val
                                        ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                                        : 'bg-slate-100 text-slate-500'
                                    }`}
                                  >
                                    {String(val)}
                                  </span>
                                ) : typeof val === 'number' ? (
                                  <span className="font-mono">{val.toLocaleString()}</span>
                                ) : val === null || val === undefined ? (
                                  <span className="text-slate-300 font-mono text-[10px]">NULL</span>
                                ) : (
                                  String(val)
                                )}
                              </td>
                            );
                          })}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
            </div>
          )}
        </div>

        {/* Pinned Footer Actions */}
        <div className="bg-white border-t border-slate-200 px-5 py-3 flex items-center justify-between gap-3 flex-wrap shrink-0">
          <p className="text-xs text-slate-500">
            Cleaned tables are unpivoted and tagged with <code className="font-mono bg-slate-100 px-1 rounded">is_subtotal</code> so DuckDB queries never double-count.
          </p>
          <div className="flex items-center gap-2.5">
            <button
              type="button"
              disabled={isSubmitting}
              onClick={onCancel}
              className="px-3.5 py-1.5 rounded-xl border border-slate-200 text-xs font-semibold text-slate-600 hover:bg-slate-50 cursor-pointer disabled:opacity-50"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={isSubmitting}
              onClick={() => onConfirm('raw', [])}
              className="px-3.5 py-1.5 rounded-xl border border-slate-300 text-xs font-semibold text-slate-700 hover:bg-slate-50 cursor-pointer disabled:opacity-50"
            >
              Import Raw Grid As-Is
            </button>
            {inspection.sheets.length > 1 && (
              <button
                type="button"
                disabled={isSubmitting}
                onClick={() => onConfirm('all_sheets', [])}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl border border-indigo-200 bg-indigo-50 hover:bg-indigo-100 text-indigo-700 text-xs font-bold cursor-pointer disabled:opacity-50"
              >
                <Table2 className="w-3.5 h-3.5" />
                <span>Import All Data Sheets ({inspection.sheets.length})</span>
              </button>
            )}
            <button
              type="button"
              disabled={isSubmitting || selectedTables.length === 0}
              onClick={() => onConfirm('cleaned', selectedTables)}
              className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-xs font-bold shadow-xs cursor-pointer disabled:opacity-50"
            >
              <Sparkles className="w-3.5 h-3.5" />
              <span>
                {isSubmitting
                  ? 'Loading into DuckDB...'
                  : `Import ${selectedTables.length} Cleaned Table${selectedTables.length === 1 ? '' : 's'}`}
              </span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
