import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Save,
  RotateCcw,
  Search,
  SlidersHorizontal,
  Check,
  ChevronDown,
  ChevronUp,
} from 'lucide-react';
import {
  getQuarantinedRecords,
  repairQuarantineRecords,
  getValidationColumns,
  updateValidationColumns,
} from '../services/api';
import type { QuarantineResponse, ColumnValidationInfo } from '../services/api';

interface QuarantineViewProps {
  onRefreshData?: () => void;
}

export const QuarantineView: React.FC<QuarantineViewProps> = ({ onRefreshData }) => {
  const [data, setData] = useState<QuarantineResponse | null>(null);
  const [columnsInfo, setColumnsInfo] = useState<ColumnValidationInfo[]>([]);
  const [selectedRequired, setSelectedRequired] = useState<string[]>([]);
  const [isRulesExpanded, setIsRulesExpanded] = useState<boolean>(false);
  const [updatingRules, setUpdatingRules] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [editedCells, setEditedCells] = useState<Record<number, Record<string, unknown>>>({});
  const [saving, setSaving] = useState(false);
  const [saveSuccess, setSaveSuccess] = useState<string | null>(null);
  const [searchTerm, setSearchTerm] = useState('');

  const loadData = async () => {
    setLoading(true);
    setError(null);
    try {
      const [recordsResp, valResp] = await Promise.all([
        getQuarantinedRecords(),
        getValidationColumns(),
      ]);
      setData(recordsResp);
      setColumnsInfo(valResp.columns);
      setSelectedRequired(valResp.required_columns || []);
      setEditedCells({});
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Failed to load quarantined rows');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  const handleCellChange = (rowIndex: number, column: string, value: string) => {
    setEditedCells((prev) => ({
      ...prev,
      [rowIndex]: {
        ...(prev[rowIndex] || {}),
        [column]: value,
      },
    }));
  };

  const handleToggleColumnRequired = (colName: string) => {
    setSelectedRequired((prev) =>
      prev.includes(colName) ? prev.filter((c) => c !== colName) : [...prev, colName]
    );
  };

  const handleApplyValidationRules = async () => {
    setUpdatingRules(true);
    setError(null);
    setSaveSuccess(null);
    try {
      const res = await updateValidationColumns(selectedRequired);
      setSaveSuccess(
        `Updated: ${res.clean_rows} clean rows, ${res.quarantine_rows} quarantined.`
      );
      await loadData();
      if (onRefreshData) onRefreshData();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Failed to update validation rules');
    } finally {
      setUpdatingRules(false);
    }
  };

  const handleSaveRepairs = async () => {
    const repairs = Object.entries(editedCells).map(([rowIndexStr, updatedFields]) => ({
      row_index: parseInt(rowIndexStr, 10),
      updated_fields: updatedFields,
    }));

    if (repairs.length === 0) return;

    setSaving(true);
    setSaveSuccess(null);
    try {
      const res = await repairQuarantineRecords(repairs);
      setSaveSuccess(
        `Saved repairs: ${res.clean_rows} clean, ${res.quarantine_rows} quarantined.`
      );
      await loadData();
      if (onRefreshData) onRefreshData();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Failed to save repairs');
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return (
      <div className="bg-white border border-[#E2E8F0] rounded-2xl p-12 shadow-2xs flex flex-col items-center justify-center min-h-[400px]">
        <div className="w-8 h-8 border-2 border-blue-600 border-t-transparent rounded-full animate-spin mb-3"></div>
        <p className="text-xs text-slate-500 font-medium">Loading quarantine records...</p>
      </div>
    );
  }

  const columns = data?.columns || [];
  const records = data?.records || [];
  const count = data?.count ?? 0;
  const pendingCount = Object.keys(editedCells).length;

  const filteredRecords = records.filter((r) => {
    if (!searchTerm) return true;
    return Object.values(r).some((val) =>
      String(val ?? '').toLowerCase().includes(searchTerm.toLowerCase())
    );
  });

  return (
    <div className="flex flex-col gap-3.5">
      {/* 1. Clean, Spacious Header Bar */}
      <div className="bg-white border border-[#E2E8F0] rounded-2xl p-4 px-5 shadow-2xs flex items-center justify-between gap-4">
        {/* Left: Title & Status */}
        <div className="flex items-center gap-3.5 min-w-0">
          <div
            className={`w-9 h-9 rounded-xl flex items-center justify-center shrink-0 ${
              count > 0
                ? 'bg-amber-50 border border-amber-200 text-amber-600'
                : 'bg-emerald-50 border border-emerald-200 text-emerald-600'
            }`}
          >
            {count > 0 ? (
              <AlertTriangle className="w-4 h-4" />
            ) : (
              <CheckCircle2 className="w-4 h-4" />
            )}
          </div>

          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <h1 className="text-sm font-bold text-[#0F172A]">
                Quarantine Review Queue
              </h1>
              {count > 0 ? (
                <span className="bg-red-50 border border-red-200 text-red-600 font-bold text-[11px] px-2 py-0.5 rounded-full">
                  {count} flagged
                </span>
              ) : (
                <span className="bg-emerald-50 border border-emerald-200 text-emerald-700 font-semibold text-[11px] px-2 py-0.5 rounded-full inline-flex items-center gap-1">
                  <span className="w-1.5 h-1.5 rounded-full bg-emerald-500"></span>
                  All records clean
                </span>
              )}
            </div>
            <p className="text-xs text-slate-500 mt-0.5 truncate">
              {count > 0
                ? 'Review and repair quarantined rows, or toggle required columns.'
                : 'Zero quarantined records. All rows meet active data quality standards.'}
            </p>
          </div>
        </div>

        {/* Right Actions */}
        <div className="flex items-center gap-2 shrink-0">
          <button
            onClick={() => setIsRulesExpanded(!isRulesExpanded)}
            className={`text-xs font-semibold px-3 py-1.5 rounded-lg border flex items-center gap-1.5 transition-colors cursor-pointer ${
              isRulesExpanded
                ? 'bg-blue-50 text-blue-700 border-blue-200 shadow-2xs'
                : 'bg-white text-slate-700 border-slate-200 hover:bg-slate-50'
            }`}
          >
            <SlidersHorizontal className="w-3.5 h-3.5 text-slate-500" />
            <span>Rules ({selectedRequired.length})</span>
            {isRulesExpanded ? (
              <ChevronUp className="w-3 h-3 text-slate-400 ml-0.5" />
            ) : (
              <ChevronDown className="w-3 h-3 text-slate-400 ml-0.5" />
            )}
          </button>

          <button
            onClick={loadData}
            className="p-1.5 text-slate-500 hover:text-slate-800 bg-white hover:bg-slate-50 border border-slate-200 rounded-lg transition-colors cursor-pointer"
            title="Refresh table"
          >
            <RotateCcw className="w-3.5 h-3.5" />
          </button>

          {pendingCount > 0 && (
            <button
              onClick={handleSaveRepairs}
              disabled={saving}
              className="bg-[#2563EB] hover:bg-[#1D4ED8] text-white text-xs font-semibold px-3.5 py-1.5 rounded-lg flex items-center gap-1.5 transition-colors cursor-pointer shadow-xs"
            >
              <Save className="w-3.5 h-3.5" />
              <span>{saving ? 'Saving...' : `Save (${pendingCount})`}</span>
            </button>
          )}
        </div>
      </div>

      {/* 2. Validation Rules Drawer (Collapsed by default so it never crowds the screen) */}
      {isRulesExpanded && (
        <div className="bg-white border border-[#E2E8F0] rounded-2xl p-4 shadow-2xs space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-xs font-bold text-[#0F172A] uppercase tracking-wider">
              Validation Rules: Required vs Optional Columns
            </h2>
            <button
              onClick={handleApplyValidationRules}
              disabled={updatingRules}
              className="bg-slate-900 hover:bg-slate-800 disabled:bg-slate-300 text-white text-xs font-semibold px-3 py-1 rounded-lg flex items-center gap-1.5 transition-colors cursor-pointer shadow-xs"
            >
              <Check className="w-3.5 h-3.5 text-emerald-400" />
              <span>{updatingRules ? 'Recalculating...' : 'Apply Rules'}</span>
            </button>
          </div>

          <p className="text-xs text-slate-500 leading-relaxed">
            Unchecked columns are treated as <strong>optional</strong>. Rows with missing values in optional fields will not be quarantined.
          </p>

          <div className="flex flex-wrap gap-1.5 pt-1">
            {columnsInfo.map((col) => {
              const isChecked = selectedRequired.includes(col.name);
              return (
                <label
                  key={col.name}
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-xs cursor-pointer transition-all ${
                    isChecked
                      ? 'bg-blue-50/80 border-blue-300 text-blue-900 font-semibold shadow-2xs'
                      : 'bg-slate-50/80 border-slate-200 text-slate-600 hover:border-slate-300'
                  }`}
                >
                  <input
                    type="checkbox"
                    checked={isChecked}
                    onChange={() => handleToggleColumnRequired(col.name)}
                    className="rounded border-slate-300 text-blue-600 focus:ring-blue-500 w-3 h-3"
                  />
                  <span className="font-mono text-[11px]">{col.name}</span>
                  {col.null_count > 0 && (
                    <span className="text-[10px] text-slate-400 font-sans">
                      ({col.null_count} nulls)
                    </span>
                  )}
                </label>
              );
            })}
          </div>
        </div>
      )}

      {/* Notifications */}
      {saveSuccess && (
        <div className="bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs font-medium px-4 py-2 rounded-xl flex items-center gap-2">
          <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
          <span>{saveSuccess}</span>
        </div>
      )}

      {error && (
        <div className="bg-red-50 border border-red-200 text-red-800 text-xs font-medium px-4 py-2 rounded-xl flex items-center gap-2">
          <AlertTriangle className="w-3.5 h-3.5 text-red-600 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* 3. Search Bar */}
      <div className="bg-white border border-[#E2E8F0] rounded-xl p-2 px-3 shadow-2xs flex items-center gap-2">
        <Search className="w-3.5 h-3.5 text-slate-400" />
        <input
          type="text"
          value={searchTerm}
          onChange={(e) => setSearchTerm(e.target.value)}
          placeholder="Filter quarantined rows by any value..."
          className="w-full text-xs text-slate-800 placeholder-slate-400 focus:outline-none"
        />
      </div>

      {/* 4. Table Container */}
      <div className="bg-white border border-[#E2E8F0] rounded-2xl shadow-2xs overflow-hidden">
        <div className="overflow-x-auto max-h-[520px]">
          <table className="w-full text-left text-xs border-collapse">
            <thead className="bg-[#F8FAFC] border-b border-[#E2E8F0] sticky top-0 z-10 text-[11px] font-bold text-[#475569] uppercase tracking-wider">
              <tr>
                <th className="py-2.5 px-3 border-r border-[#E2E8F0] w-12 text-center">Row</th>
                {columns.map((col) => (
                  <th key={col} className="py-2.5 px-3 border-r border-[#E2E8F0] whitespace-nowrap">
                    {col}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0] font-mono text-[11px] text-[#0F172A]">
              {filteredRecords.length === 0 ? (
                <tr>
                  <td colSpan={columns.length + 1} className="py-12 text-center text-slate-400 font-sans">
                    <CheckCircle2 className="w-6 h-6 text-emerald-500 mx-auto mb-2 opacity-80" />
                    <p className="text-xs font-semibold text-slate-700">No quarantined records found</p>
                    <p className="text-[11px] text-slate-400 mt-0.5">All rows meet your active data quality standards.</p>
                  </td>
                </tr>
              ) : (
                filteredRecords.map((row) => {
                  const rIdx = row._row_index;
                  const isModified = Boolean(editedCells[rIdx]);

                  return (
                    <tr
                      key={rIdx}
                      className={isModified ? 'bg-amber-50/60' : 'hover:bg-slate-50/60 transition-colors'}
                    >
                      <td className="py-2 px-3 border-r border-[#E2E8F0] text-center text-[#64748B] font-sans font-medium">
                        {rIdx}
                      </td>
                      {columns.map((col) => {
                        const originalVal = row[col];
                        const isEdited = editedCells[rIdx]?.[col] !== undefined;
                        const displayVal = isEdited ? editedCells[rIdx][col] : originalVal;
                        const isNullOrEmpty = displayVal === null || displayVal === undefined || displayVal === '';

                        return (
                          <td key={col} className="p-1 border-r border-[#E2E8F0] whitespace-nowrap">
                            <input
                              type="text"
                              value={displayVal === null || displayVal === undefined ? '' : String(displayVal)}
                              placeholder={isNullOrEmpty ? '<null>' : ''}
                              onChange={(e) => handleCellChange(rIdx, col, e.target.value)}
                              className={`w-full px-2 py-1 rounded text-xs focus:outline-none focus:ring-1 focus:ring-blue-500 font-mono transition-colors ${
                                isEdited
                                  ? 'bg-amber-100/80 font-bold text-amber-900 border border-amber-300'
                                  : isNullOrEmpty
                                  ? 'bg-red-50 text-red-500 italic placeholder-red-300'
                                  : 'bg-transparent text-[#0F172A]'
                              }`}
                            />
                          </td>
                        );
                      })}
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
