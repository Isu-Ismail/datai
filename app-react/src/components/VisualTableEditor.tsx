import React, { useState, useEffect, useCallback } from 'react';
import {
  Search,
  Plus,
  ChevronLeft,
  ChevronRight,
  RefreshCw,
  Table2,
  Pencil,
} from 'lucide-react';
import {
  getVisualEditorRows,
  addVisualEditorRow,
  patchVisualEditorRow,
} from '../services/api';
import type { VisualEditorRowsResponse } from '../services/api';
import { RowEditorModal } from './RowEditorModal';

interface VisualTableEditorProps {
  tableNames: string[];
}

export const VisualTableEditor: React.FC<VisualTableEditorProps> = ({ tableNames }) => {
  const [selectedTable, setSelectedTable] = useState<string>(
    () => sessionStorage.getItem('datai_visual_table') || tableNames[0] || ''
  );
  const [search, setSearch] = useState(() => sessionStorage.getItem('datai_visual_search') || '');
  const [searchCol, setSearchCol] = useState(
    () => sessionStorage.getItem('datai_visual_search_col') || '__all__'
  );
  const [filterMode, setFilterMode] = useState<'all' | 'nulls' | 'invalid'>(() => {
    const s = sessionStorage.getItem('datai_visual_filter_mode');
    return s === 'nulls' || s === 'invalid' ? s : 'all';
  });
  const [page, setPage] = useState(() => Number(sessionStorage.getItem('datai_visual_page') || '0') || 0);
  const [data, setData] = useState<VisualEditorRowsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Modal state for Add / Edit Row
  const [modalMode, setModalMode] = useState<'add' | 'edit' | null>(null);
  const [editingRow, setEditingRow] = useState<Record<string, unknown> | undefined>(undefined);
  const [savingModal, setSavingModal] = useState(false);

  useEffect(() => {
    if ((!selectedTable || !tableNames.includes(selectedTable)) && tableNames.length > 0) {
      setSelectedTable(tableNames[0]);
    }
  }, [tableNames, selectedTable]);

  useEffect(() => {
    if (selectedTable) sessionStorage.setItem('datai_visual_table', selectedTable);
    sessionStorage.setItem('datai_visual_search', search);
    sessionStorage.setItem('datai_visual_search_col', searchCol);
    sessionStorage.setItem('datai_visual_filter_mode', filterMode);
    sessionStorage.setItem('datai_visual_page', String(page));
  }, [selectedTable, search, searchCol, filterMode, page]);

  const fetchRows = useCallback(async () => {
    if (!selectedTable) return;
    try {
      setLoading(true);
      setErrorMsg(null);
      const res = await getVisualEditorRows({
        tableName: selectedTable,
        page,
        pageSize: 100,
        search,
        searchCol,
        filterMode,
      });
      setData(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to load rows');
    } finally {
      setLoading(false);
    }
  }, [selectedTable, page, search, searchCol, filterMode]);

  useEffect(() => {
    fetchRows();
  }, [fetchRows]);

  const handleModalSave = async (values: Record<string, unknown>) => {
    if (!selectedTable) return;
    try {
      setSavingModal(true);
      setErrorMsg(null);
      if (modalMode === 'add') {
        await addVisualEditorRow(selectedTable, values);
      } else if (modalMode === 'edit' && editingRow) {
        const rIdx = Number(editingRow._row_index);
        await patchVisualEditorRow(selectedTable, rIdx, values);
      }
      setModalMode(null);
      setEditingRow(undefined);
      await fetchRows();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to save row');
    } finally {
      setSavingModal(false);
    }
  };

  if (tableNames.length === 0) {
    return (
      <div className="bg-white border border-slate-200 rounded-2xl p-10 text-center text-xs text-slate-400">
        No tables loaded in the active profile yet. Upload a CSV or Excel file in the Data tab.
      </div>
    );
  }

  const cols = data?.columns || [];
  const reqCols = data?.required_columns || [];
  const rows = data?.rows || [];
  const totalMatching = data?.total_matching ?? 0;
  const totalPages = data?.total_pages ?? 1;
  const startItem = totalMatching === 0 ? 0 : page * 100 + 1;
  const endItem = Math.min(totalMatching, (page + 1) * 100);

  return (
    <div className="bg-white border border-[#E2E8F0] rounded-2xl shadow-2xs overflow-hidden flex flex-col">
      {/* Toolbar: Table Selector, Column Search, Null Filter, Add Row */}
      <div className="p-4 border-b border-slate-200 bg-slate-50/70 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1.5 bg-white border border-slate-200 rounded-lg px-2.5 py-1.5">
            <Table2 className="w-3.5 h-3.5 text-blue-600" />
            <select
              value={selectedTable}
              onChange={(e) => {
                setSelectedTable(e.target.value);
                setSearchCol('__all__');
                setPage(0);
              }}
              className="text-xs font-mono font-bold text-slate-900 bg-transparent focus:outline-none cursor-pointer"
            >
              {tableNames.map((t) => (
                <option key={t} value={t}>
                  {t}
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center bg-white border border-slate-200 rounded-lg overflow-hidden">
            <select
              value={searchCol}
              onChange={(e) => {
                setSearchCol(e.target.value);
                setPage(0);
              }}
              className="bg-slate-50 border-r border-slate-200 px-2.5 py-1.5 text-xs font-semibold text-slate-700 focus:outline-none cursor-pointer"
            >
              <option value="__all__">All Columns</option>
              {cols.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
            <div className="flex items-center px-2.5 gap-1.5">
              <Search className="w-3.5 h-3.5 text-slate-400" />
              <input
                type="text"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(0);
                }}
                placeholder="Search values..."
                className="text-xs text-slate-800 py-1.5 w-44 focus:outline-none"
              />
            </div>
          </div>

          <select
            value={filterMode}
            onChange={(e) => {
              setFilterMode(e.target.value as 'all' | 'nulls' | 'invalid');
              setPage(0);
            }}
            className="bg-white border border-slate-200 rounded-lg px-2.5 py-1.5 text-xs font-semibold text-slate-700 focus:outline-none cursor-pointer"
          >
            <option value="all">All Rows</option>
            <option value="nulls">Has Empty / Null</option>
            <option value="invalid">Invalid (__is_valid_audit = 0)</option>
          </select>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={fetchRows}
            className="p-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-slate-600 cursor-pointer"
            title="Refresh rows"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          </button>
          <button
            type="button"
            onClick={() => {
              setEditingRow(undefined);
              setModalMode('add');
            }}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>Add Row</span>
          </button>
        </div>
      </div>

      {errorMsg && (
        <div className="px-4 py-2 bg-red-50 border-b border-red-200 text-xs text-red-700 font-medium">
          {errorMsg}
        </div>
      )}

      {/* Paginated Data Grid (100 rows max per page) */}
      <div className="overflow-x-auto max-h-[520px]">
        <table className="w-full text-left border-collapse text-xs">
          <thead className="bg-slate-50 border-b border-slate-200 sticky top-0 z-10">
            <tr>
              <th className="py-2 px-3 font-mono text-slate-400 w-16">Action</th>
              <th className="py-2 px-3 font-mono text-slate-400 w-12">#</th>
              {cols.map((c) => (
                <th key={c} className="py-2 px-3 font-mono font-semibold text-slate-700 whitespace-nowrap">
                  {c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {rows.map((r) => {
              const rIdx = Number(r._row_index);
              const isInvalid = r.__is_valid_audit === 0;
              return (
                <tr key={rIdx} className={isInvalid ? 'bg-amber-50/40 hover:bg-amber-50/70' : 'hover:bg-slate-50/80'}>
                  <td className="py-1.5 px-3 whitespace-nowrap">
                    <button
                      type="button"
                      onClick={() => {
                        setEditingRow(r);
                        setModalMode('edit');
                      }}
                      className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-slate-200 bg-white hover:bg-blue-50 hover:border-blue-300 text-[11px] font-semibold text-slate-600 hover:text-blue-700 cursor-pointer"
                    >
                      <Pencil className="w-3 h-3" />
                      <span>Edit</span>
                    </button>
                  </td>
                  <td className="py-1.5 px-3 font-mono text-[11px] text-slate-400 whitespace-nowrap">
                    {rIdx + 1}
                    {isInvalid && (
                      <span className="ml-1 text-[9px] font-bold text-amber-700 bg-amber-100 px-1 rounded">
                        !
                      </span>
                    )}
                  </td>
                  {cols.map((c) => {
                    const val = r[c];
                    return (
                      <td key={c} className="py-1.5 px-3 text-slate-700 max-w-[240px]">
                        {val === null || val === undefined || String(val) === '' ? (
                          <span className="text-[10px] font-mono text-slate-300">NULL</span>
                        ) : (
                          <span className="block truncate">{String(val)}</span>
                        )}
                      </td>
                    );
                  })}
                </tr>
              );
            })}
            {rows.length === 0 && !loading && (
              <tr>
                <td colSpan={cols.length + 2} className="py-8 text-center text-slate-400">
                  No matching rows found.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {/* Pagination Footer */}
      <div className="px-4 py-2.5 border-t border-slate-200 bg-slate-50 flex items-center justify-between text-xs text-slate-600">
        <span>
          Showing <strong>{startItem}–{endItem}</strong> of <strong>{totalMatching.toLocaleString()}</strong> matching rows
          {data && data.total_rows !== totalMatching ? ` (${data.total_rows.toLocaleString()} total)` : ''}
        </span>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            disabled={page === 0 || loading}
            onClick={() => setPage((p) => Math.max(0, p - 1))}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 disabled:opacity-40 cursor-pointer"
          >
            <ChevronLeft className="w-3.5 h-3.5" />
            <span>Prev 100</span>
          </button>
          <span className="px-2 font-mono text-[11px]">
            Page {page + 1} / {totalPages}
          </span>
          <button
            type="button"
            disabled={page + 1 >= totalPages || loading}
            onClick={() => setPage((p) => p + 1)}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 disabled:opacity-40 cursor-pointer"
          >
            <span>Next 100</span>
            <ChevronRight className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {modalMode && (
        <RowEditorModal
          mode={modalMode}
          tableName={selectedTable}
          columns={cols}
          requiredColumns={reqCols}
          initialValues={editingRow}
          saving={savingModal}
          onSave={handleModalSave}
          onClose={() => {
            setModalMode(null);
            setEditingRow(undefined);
          }}
        />
      )}
    </div>
  );
};
