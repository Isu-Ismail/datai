import React, { useEffect, useState, useCallback } from 'react';
import { Shield, ShieldCheck, Download, RefreshCw, ArrowRight, Wand2, AlertTriangle } from 'lucide-react';
import {
  getAirlockStatus,
  toggleAirlock,
  updateAirlockRule,
  updateAirlockMoneyScale,
  updateSecurityPermission,
  rehydrateAirlockSql,
  getAirlockBundleUrl,
} from '../services/api';
import type { AirlockStatusResponse, MaskStrategy, AiPermission } from '../services/api';

interface AirlockPanelProps {
  tableName: string;
}

const STRATEGY_LABELS: { value: MaskStrategy; label: string }[] = [
  { value: 'none', label: "Don't Mask (Real)" },
  { value: 'entity', label: 'Entity Token (Entity_001)' },
  { value: 'pattern_id', label: 'Pattern ID (Format-Preserving)' },
  { value: 'email', label: 'Email (user_xxx@masked.local)' },
  { value: 'phone', label: 'Phone (Digit-Preserving)' },
  { value: 'date_shift', label: 'Date Shift (±Days)' },
  { value: 'money', label: 'Money (× k Shared Scale)' },
];

export const AirlockPanel: React.FC<AirlockPanelProps> = ({ tableName }) => {
  const [status, setStatus] = useState<AirlockStatusResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [updatingCol, setUpdatingCol] = useState<string | null>(null);
  const [sqlInput, setSqlInput] = useState('');
  const [rehydratedOut, setRehydratedOut] = useState<{
    sql: string;
    count: number;
    warnings: string[];
  } | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [scaleInput, setScaleInput] = useState('1');
  const [savingScale, setSavingScale] = useState(false);

  const loadStatus = useCallback(async () => {
    try {
      setLoading(true);
      const data = await getAirlockStatus();
      setStatus(data);
      setScaleInput(String(data.money_scale ?? 1));
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to load Airlock status');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadStatus();
  }, [loadStatus, tableName]);

  const handleToggle = async () => {
    if (!status) return;
    try {
      setErrorMsg(null);
      const next = await toggleAirlock(!status.enabled);
      setStatus(next);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to toggle Airlock');
    }
  };

  const handleStrategyChange = async (column: string, strategy: MaskStrategy) => {
    try {
      setUpdatingCol(column);
      setErrorMsg(null);
      const next = await updateAirlockRule({ table_name: tableName, column, strategy });
      setStatus(next);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to update rule');
    } finally {
      setUpdatingCol(null);
    }
  };

  const handleRehydrate = async () => {
    if (!sqlInput.trim()) return;
    try {
      setErrorMsg(null);
      const res = await rehydrateAirlockSql(sqlInput);
      setRehydratedOut({
        sql: res.rehydrated_sql,
        count: res.replacements_count,
        warnings: res.warnings,
      });
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to rehydrate SQL');
    }
  };

  const handleApplyScale = async () => {
    const parsed = Number(scaleInput);
    if (!Number.isFinite(parsed) || parsed <= 0) {
      setErrorMsg('Money scale factor k must be a non-zero positive number (e.g. 2.34).');
      return;
    }
    try {
      setSavingScale(true);
      setErrorMsg(null);
      const next = await updateAirlockMoneyScale(parsed);
      setStatus(next);
      setScaleInput(String(next.money_scale));
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to update money scale');
    } finally {
      setSavingScale(false);
    }
  };

  const handlePermissionChange = async (perm: AiPermission) => {
    try {
      setErrorMsg(null);
      const next = await updateSecurityPermission(perm);
      setStatus(next);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to update AI permission');
    }
  };

  if (loading && !status) {
    return (
      <div className="py-8 text-center text-xs text-slate-400">
        Loading Privacy Airlock rules for {tableName}...
      </div>
    );
  }

  const rules = status?.tables?.[tableName] ?? [];
  const enabled = Boolean(status?.enabled);
  const moneyColCount = Object.values(status?.tables ?? {})
    .flat()
    .filter((r) => r.strategy === 'money').length;

  return (
    <div className="space-y-5">
      {/* Status Banner */}
      <div
        className={`rounded-xl border p-4 flex items-center justify-between flex-wrap gap-3 ${
          enabled
            ? 'bg-emerald-50/70 border-emerald-200'
            : 'bg-slate-50 border-slate-200'
        }`}
      >
        <div className="flex items-start gap-3">
          <div
            className={`w-9 h-9 rounded-lg flex items-center justify-center shrink-0 ${
              enabled ? 'bg-emerald-600 text-white' : 'bg-slate-200 text-slate-600'
            }`}
          >
            {enabled ? <ShieldCheck className="w-5 h-5" /> : <Shield className="w-5 h-5" />}
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h3 className="text-sm font-bold text-slate-900">
                Privacy Airlock {enabled ? 'Active' : 'Inactive'}
              </h3>
              <span
                className={`text-[10px] font-bold px-2 py-0.5 rounded-full uppercase ${
                  enabled
                    ? 'bg-emerald-100 text-emerald-800'
                    : 'bg-slate-200 text-slate-600'
                }`}
              >
                {enabled ? 'AI & MCP Masked' : 'Real Data Exposed'}
              </span>
            </div>
            <p className="text-xs text-slate-600 mt-0.5">
              When ON, AI Copilot and external MCP agents only see deterministic masked tokens
              ({status?.masked_token_count ?? 0} cached across tables). Charts & commits rehydrate back to real values locally.
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <a
            href={getAirlockBundleUrl()}
            download
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-xs font-semibold text-slate-700 transition-colors"
          >
            <Download className="w-3.5 h-3.5" />
            <span>Export Bundle (.zip)</span>
          </a>
          <button
            type="button"
            onClick={handleToggle}
            className={`px-3.5 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
              enabled
                ? 'bg-slate-900 hover:bg-slate-800 text-white'
                : 'bg-blue-600 hover:bg-blue-700 text-white'
            }`}
          >
            {enabled ? 'Turn Airlock OFF' : 'Enable Airlock'}
          </button>
        </div>
      </div>

      {errorMsg && (
        <div className="rounded-lg bg-red-50 border border-red-200 px-3 py-2 text-xs text-red-700">
          {errorMsg}
        </div>
      )}

      {/* AI / MCP Access Guardrail */}
      <div className="rounded-xl border border-indigo-200/80 bg-indigo-50/40 p-3.5 flex items-center justify-between flex-wrap gap-3">
        <div>
          <div className="flex items-center gap-2">
            <span className="text-xs font-bold text-slate-900">AI &amp; MCP Access Level</span>
            <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-indigo-100 text-indigo-800 uppercase">
              {(status?.ai_permission || 'read_only').replace('_', ' ')}
            </span>
          </div>
          <p className="text-[11px] text-slate-600 mt-0.5">
            Controls what MCP agents can do: <strong>Read Only</strong> (default), <strong>Read + Write</strong> (create tables, insert/update tracking rows), or <strong>Full Access</strong> (delete/drop migrations).
          </p>
        </div>
        <select
          value={status?.ai_permission || 'read_only'}
          onChange={(e) => handlePermissionChange(e.target.value as AiPermission)}
          className="rounded-lg border border-indigo-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 focus:outline-none cursor-pointer"
        >
          <option value="read_only">Read Only (Default)</option>
          <option value="read_write">Read + Write (No Delete)</option>
          <option value="full">Full Access (Read + Write + Delete)</option>
        </select>
      </div>

      {/* Shared Money Scale Factor k */}
      <div className="rounded-xl border border-amber-200/80 bg-amber-50/50 p-3.5 flex items-center justify-between flex-wrap gap-3">
        <div>
          <div className="flex items-center gap-2">
            <span className="text-xs font-bold text-slate-900">Shared Money Scale Factor (k)</span>
            <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-amber-100 text-amber-800">
              {moneyColCount} money column(s) linked
            </span>
          </div>
          <p className="text-[11px] text-slate-600 mt-0.5">
            All <code className="font-mono">Money</code> columns across all tables multiply by this same non-zero positive secret <code className="font-mono">k</code> (e.g. <code className="font-mono">2.34</code>), preserving sums, markups, and <code className="font-mono">qty × price</code> ratios.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <input
            type="number"
            step="0.01"
            min="0.0001"
            value={scaleInput}
            onChange={(e) => setScaleInput(e.target.value)}
            className="w-24 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-xs font-semibold text-slate-900 focus:outline-none focus:border-blue-400"
            placeholder="2.34"
          />
          <button
            type="button"
            disabled={savingScale}
            onClick={handleApplyScale}
            className="px-3 py-1.5 rounded-lg bg-amber-600 hover:bg-amber-700 disabled:opacity-50 text-white text-xs font-semibold cursor-pointer"
          >
            {savingScale ? 'Applying...' : 'Apply k'}
          </button>
        </div>
      </div>

      {/* Per-Column Masking Rules Table */}
      <div className="border border-slate-200 rounded-xl overflow-hidden">
        <div className="bg-slate-50 px-4 py-2.5 border-b border-slate-200 flex items-center justify-between">
          <span className="text-xs font-bold text-slate-700">
            Column Masking Rules — <code className="font-mono text-blue-700">{tableName}</code>
          </span>
          <button
            type="button"
            onClick={loadStatus}
            className="inline-flex items-center gap-1 text-[11px] font-semibold text-slate-500 hover:text-slate-800 cursor-pointer"
          >
            <RefreshCw className="w-3 h-3" />
            <span>Refresh</span>
          </button>
        </div>
        <div className="overflow-x-auto max-h-[380px]">
          <table className="w-full text-left text-xs">
            <thead className="bg-white sticky top-0 border-b border-slate-200 text-[11px] uppercase text-slate-500">
              <tr>
                <th className="px-4 py-2.5 font-semibold">Column</th>
                <th className="px-4 py-2.5 font-semibold">Shared Domain</th>
                <th className="px-4 py-2.5 font-semibold">Masking Strategy</th>
                <th className="px-4 py-2.5 font-semibold">Real Sample</th>
                <th className="px-4 py-2.5 font-semibold">Masked Preview</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {rules.map((r) => {
                const isUnmasked = r.strategy === 'none';
                return (
                  <tr key={r.column} className="hover:bg-slate-50/70">
                    <td className="px-4 py-2.5 font-mono font-semibold text-slate-800">
                      {r.column}
                      <span className="ml-2 text-[10px] font-sans font-normal text-slate-400">
                        {r.detected_type}
                      </span>
                    </td>
                    <td className="px-4 py-2.5">
                      <span className="inline-block px-2 py-0.5 rounded-full bg-slate-100 text-slate-600 font-mono text-[10px]">
                        {r.domain}
                      </span>
                    </td>
                    <td className="px-4 py-2.5">
                      <select
                        value={r.strategy}
                        disabled={updatingCol === r.column}
                        onChange={(e) => handleStrategyChange(r.column, e.target.value as MaskStrategy)}
                        className={`rounded-lg border px-2.5 py-1 text-xs font-medium outline-none cursor-pointer ${
                          isUnmasked
                            ? 'border-slate-200 bg-slate-50 text-slate-500'
                            : 'border-blue-200 bg-blue-50/50 text-blue-900'
                        }`}
                      >
                        {STRATEGY_LABELS.map((opt) => (
                          <option key={opt.value} value={opt.value}>
                            {opt.label}
                          </option>
                        ))}
                      </select>
                    </td>
                    <td className="px-4 py-2.5 font-mono text-slate-600 max-w-[180px] truncate">
                      {r.sample_before || <span className="text-slate-300">—</span>}
                    </td>
                    <td className="px-4 py-2.5 font-mono max-w-[200px] truncate">
                      {isUnmasked ? (
                        <span className="inline-flex items-center px-2 py-0.5 rounded-full bg-slate-100 text-slate-500 text-[10px] font-sans font-semibold">
                          Unmasked (Real)
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-emerald-700 font-semibold">
                          <ArrowRight className="w-3 h-3 text-emerald-500 shrink-0" />
                          <span className="truncate">{r.sample_masked || '—'}</span>
                        </span>
                      )}
                    </td>
                  </tr>
                );
              })}
              {rules.length === 0 && (
                <tr>
                  <td colSpan={5} className="px-4 py-6 text-center text-slate-400">
                    No columns available for this table.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Standalone External SQL Rehydrator */}
      <div className="border border-slate-200 rounded-xl p-4 bg-slate-50/50 space-y-2.5">
        <div className="flex items-center justify-between">
          <span className="text-xs font-bold text-slate-700 flex items-center gap-1.5">
            <Wand2 className="w-3.5 h-3.5 text-blue-600" />
            <span>Rehydrate Masked SQL</span>
          </span>
          <button
            type="button"
            onClick={handleRehydrate}
            disabled={!sqlInput.trim()}
            className="px-3 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 disabled:opacity-40 text-white text-xs font-semibold cursor-pointer"
          >
            Rehydrate SQL
          </button>
        </div>
        <textarea
          rows={2}
          value={sqlInput}
          onChange={(e) => setSqlInput(e.target.value)}
          placeholder="Paste masked DuckDB SQL (e.g. SELECT * FROM sales_tbl WHERE company = 'Organiz_001')..."
          className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 font-mono text-xs text-slate-800 focus:outline-none focus:border-blue-400"
        />
        {rehydratedOut && (
          <div className="space-y-1.5">
            <div className="text-[11px] font-semibold text-emerald-700">
              Rehydrated ({rehydratedOut.count} literal(s) restored):
            </div>
            <pre className="rounded-lg bg-[#0F172A] text-slate-100 p-3 font-mono text-xs overflow-x-auto">
              {rehydratedOut.sql}
            </pre>
            {rehydratedOut.warnings.map((w, idx) => (
              <div key={idx} className="flex items-center gap-1.5 text-[11px] text-amber-700">
                <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
                <span>{w}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
