import React, { useState, useEffect } from 'react';
import { Link2, Plus, Pencil, X, Check } from 'lucide-react';
import {
  getTableSchema,
  createRelationship,
  updateRelationship,
  deleteRelationship,
} from '../services/api';
import type { TableRelationship, TableSummary } from '../services/api';

interface JoinLinksPanelProps {
  tables: TableSummary[];
  relationships: TableRelationship[];
  onChange: (next: TableRelationship[]) => void;
}

export const JoinLinksPanel: React.FC<JoinLinksPanelProps> = ({
  tables,
  relationships,
  onChange,
}) => {
  const [isEditing, setIsEditing] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [fromTable, setFromTable] = useState('');
  const [fromCol, setFromCol] = useState('');
  const [toTable, setToTable] = useState('');
  const [toCol, setToCol] = useState('');
  const [colCache, setColCache] = useState<Record<string, string[]>>({});
  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadCols = async (tbl: string) => {
    if (!tbl || colCache[tbl]) return colCache[tbl] || [];
    try {
      const schema = await getTableSchema(tbl);
      const cols = schema.columns.map((c) => c.name);
      setColCache((prev) => ({ ...prev, [tbl]: cols }));
      return cols;
    } catch {
      return [];
    }
  };

  useEffect(() => {
    if (isEditing) {
      if (fromTable) loadCols(fromTable);
      if (toTable) loadCols(toTable);
    }
  }, [isEditing, fromTable, toTable]);

  if (tables.length < 2) return null;

  const openAdd = async () => {
    const t1 = tables[0]?.table_name || '';
    const t2 = tables[1]?.table_name || '';
    setEditingId(null);
    setFromTable(t1);
    setToTable(t2);
    setErrorMsg(null);
    setIsEditing(true);
    const [c1s, c2s] = await Promise.all([loadCols(t1), loadCols(t2)]);
    setFromCol(c1s[0] || '');
    setToCol(c2s[0] || '');
  };

  const openEdit = async (rel: TableRelationship) => {
    setEditingId(rel.id);
    setFromTable(rel.from_table);
    setFromCol(rel.from_col);
    setToTable(rel.to_table);
    setToCol(rel.to_col);
    setErrorMsg(null);
    setIsEditing(true);
    await Promise.all([loadCols(rel.from_table), loadCols(rel.to_table)]);
  };

  const handleSave = async () => {
    if (!fromTable || !fromCol || !toTable || !toCol) return;
    try {
      setSaving(true);
      setErrorMsg(null);
      const res = editingId
        ? await updateRelationship(editingId, {
            from_table: fromTable,
            from_col: fromCol,
            to_table: toTable,
            to_col: toCol,
          })
        : await createRelationship({
            from_table: fromTable,
            from_col: fromCol,
            to_table: toTable,
            to_col: toCol,
          });
      onChange(res.relationships);
      setIsEditing(false);
      setEditingId(null);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to save link');
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (relId: string) => {
    try {
      setErrorMsg(null);
      const res = await deleteRelationship(relId);
      onChange(res.relationships);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to remove link');
    }
  };

  const fromCols = colCache[fromTable] || [];
  const toCols = colCache[toTable] || [];

  return (
    <div className="bg-indigo-50/50 border border-indigo-100 rounded-xl overflow-hidden">
      {/* Fixed Header with Add Link Button */}
      <div className="px-4 py-2.5 border-b border-indigo-100/80 flex items-center justify-between gap-2 bg-indigo-50/80">
        <div className="flex items-center gap-1.5 text-xs font-bold text-indigo-900">
          <Link2 className="w-4 h-4 text-indigo-600" />
          <span>Join &amp; Airlock Links ({relationships.length})</span>
          <span className="text-[10px] font-normal text-indigo-600/80 hidden sm:inline">
            · ≥50% value match required
          </span>
        </div>
        <button
          type="button"
          onClick={openAdd}
          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-[11px] font-semibold transition-colors cursor-pointer"
        >
          <Plus className="w-3 h-3" />
          <span>Add Link</span>
        </button>
      </div>

      {/* Inline Add/Edit Bar */}
      {isEditing && (
        <div className="px-4 py-2.5 bg-white border-b border-indigo-100 flex flex-wrap items-center gap-2 text-xs">
          <select
            value={fromTable}
            onChange={async (e) => {
              const t = e.target.value;
              setFromTable(t);
              const cols = await loadCols(t);
              setFromCol(cols[0] || '');
            }}
            className="rounded-md border border-slate-200 px-2 py-1 text-xs font-mono"
          >
            {tables.map((t) => (
              <option key={t.table_name} value={t.table_name}>
                {t.table_name}
              </option>
            ))}
          </select>
          <select
            value={fromCol}
            onChange={(e) => setFromCol(e.target.value)}
            className="rounded-md border border-slate-200 px-2 py-1 text-xs font-mono"
          >
            {fromCols.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
          <span className="text-indigo-500 font-bold">↔</span>
          <select
            value={toTable}
            onChange={async (e) => {
              const t = e.target.value;
              setToTable(t);
              const cols = await loadCols(t);
              setToCol(cols[0] || '');
            }}
            className="rounded-md border border-slate-200 px-2 py-1 text-xs font-mono"
          >
            {tables.map((t) => (
              <option key={t.table_name} value={t.table_name}>
                {t.table_name}
              </option>
            ))}
          </select>
          <select
            value={toCol}
            onChange={(e) => setToCol(e.target.value)}
            className="rounded-md border border-slate-200 px-2 py-1 text-xs font-mono"
          >
            {toCols.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
          <button
            type="button"
            disabled={saving}
            onClick={handleSave}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-emerald-600 hover:bg-emerald-700 text-white text-[11px] font-semibold cursor-pointer disabled:opacity-50"
          >
            <Check className="w-3 h-3" />
            <span>{saving ? 'Checking...' : 'Save'}</span>
          </button>
          <button
            type="button"
            onClick={() => {
              setIsEditing(false);
              setErrorMsg(null);
            }}
            className="px-2 py-1 rounded-md border border-slate-200 text-slate-600 hover:bg-slate-50 text-[11px] font-semibold cursor-pointer"
          >
            Cancel
          </button>
        </div>
      )}

      {errorMsg && (
        <div className="px-4 py-1.5 bg-red-50 border-b border-red-100 text-[11px] text-red-700 font-medium">
          {errorMsg}
        </div>
      )}

      {/* Fixed-Height Scrollable Links Area */}
      <div className="px-4 py-2.5 max-h-32 overflow-y-auto flex flex-wrap gap-2">
        {relationships.length === 0 ? (
          <span className="text-xs text-indigo-700/70">
            No verified links yet (requires ≥50% matching values). Click <strong>Add Link</strong> to connect columns across tables.
          </span>
        ) : (
          relationships.map((rel) => (
            <div
              key={rel.id}
              className="inline-flex items-center gap-1.5 bg-white border border-indigo-200 text-indigo-800 text-[11px] font-mono font-semibold pl-2.5 pr-1.5 py-1 rounded-lg shadow-2xs"
            >
              <span>
                {rel.from_table}.{rel.from_col} ↔ {rel.to_table}.{rel.to_col}
              </span>
              <span className="px-1.5 py-0.2 rounded bg-emerald-50 text-emerald-700 font-sans text-[10px] font-bold border border-emerald-200">
                {rel.match_pct}%
              </span>
              <button
                type="button"
                title="Edit link"
                onClick={() => openEdit(rel)}
                className="p-0.5 rounded hover:bg-indigo-50 text-slate-400 hover:text-indigo-600 cursor-pointer"
              >
                <Pencil className="w-3 h-3" />
              </button>
              <button
                type="button"
                title="Remove link"
                onClick={() => handleDelete(rel.id)}
                className="p-0.5 rounded hover:bg-red-50 text-slate-400 hover:text-red-600 cursor-pointer"
              >
                <X className="w-3 h-3" />
              </button>
            </div>
          ))
        )}
      </div>
    </div>
  );
};
