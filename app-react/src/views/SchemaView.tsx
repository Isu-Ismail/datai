import React, { useEffect, useState } from 'react';
import { Database, Table, Code2, Copy, Check } from 'lucide-react';
import { getSchemaExplorer } from '../services/api';
import type { SchemaResponse } from '../services/api';

export const SchemaView: React.FC = () => {
  const [schemaData, setSchemaData] = useState<SchemaResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    const fetchSchema = async () => {
      setLoading(true);
      setError(null);
      try {
        const resp = await getSchemaExplorer();
        setSchemaData(resp);
      } catch (err: unknown) {
        setError(err instanceof Error ? err.message : 'Failed to load DuckDB schema');
      } finally {
        setLoading(false);
      }
    };
    fetchSchema();
  }, []);

  const handleCopySchemaJson = () => {
    if (!schemaData) return;
    navigator.clipboard.writeText(JSON.stringify(schemaData.schema, null, 2));
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  if (loading) {
    return (
      <div className="bg-white border border-[#E2E8F0] rounded-2xl p-8 shadow-2xs flex flex-col items-center justify-center min-h-[400px]">
        <div className="w-8 h-8 border-2 border-blue-600 border-t-transparent rounded-full animate-spin mb-3"></div>
        <p className="text-xs text-slate-500 font-medium">Inspecting DuckDB in-memory schema...</p>
      </div>
    );
  }

  const columns = Object.entries(schemaData?.schema || {});
  const sampleRows = schemaData?.sample || [];

  return (
    <div className="flex flex-col gap-4">
      {/* Top Header Card */}
      <div className="bg-white border border-[#E2E8F0] rounded-2xl p-4 shadow-2xs flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-slate-900 flex items-center justify-center text-white">
            <Database className="w-5 h-5 text-blue-400" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-base font-bold text-[#0F172A]">DuckDB Schema Explorer</h1>
              <span className="bg-blue-50 border border-blue-200 text-blue-700 font-bold text-xs px-2 py-0.5 rounded-full">
                table: {schemaData?.table_name || 'df'}
              </span>
            </div>
            <p className="text-xs text-[#64748B]">
              In-memory table schema with coerced data types and synthesized{' '}
              <code className="text-blue-600 bg-blue-50 px-1 py-0.5 rounded text-[11px]">__is_valid_audit</code> flag.
            </p>
          </div>
        </div>

        <button
          onClick={handleCopySchemaJson}
          className="bg-white hover:bg-slate-50 text-slate-700 border border-slate-200 text-xs font-semibold px-3 py-1.5 rounded-lg flex items-center gap-1.5 transition-colors cursor-pointer shadow-2xs"
        >
          {copied ? (
            <>
              <Check className="w-3.5 h-3.5 text-emerald-600" />
              <span className="text-emerald-600">Copied!</span>
            </>
          ) : (
            <>
              <Copy className="w-3.5 h-3.5 text-slate-500" />
              <span>Copy Schema JSON</span>
            </>
          )}
        </button>
      </div>

      {error && (
        <div className="bg-red-50 border border-red-200 text-red-800 text-xs font-medium px-4 py-2.5 rounded-xl">
          {error}
        </div>
      )}

      {/* Schema Columns Table */}
      <div className="bg-white border border-[#E2E8F0] rounded-2xl shadow-2xs overflow-hidden">
        <div className="p-3.5 border-b border-[#E2E8F0] flex items-center gap-2 bg-[#F8FAFC]">
          <Code2 className="w-4 h-4 text-blue-600" />
          <h2 className="text-xs font-bold text-[#0F172A] uppercase tracking-wider">
            Columns & Data Types ({columns.length} columns)
          </h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs border-collapse">
            <thead className="bg-[#F8FAFC] border-b border-[#E2E8F0] text-[11px] font-bold text-[#475569] uppercase tracking-wider">
              <tr>
                <th className="py-2.5 px-4">Column Name</th>
                <th className="py-2.5 px-4">DuckDB Type</th>
                <th className="py-2.5 px-4">Role</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0]">
              {columns.map(([colName, colType]) => {
                const isAudit = colName === '__is_valid_audit';
                const isId = colName.toLowerCase().includes('id');
                const isMetric = ['double', 'float', 'decimal', 'hugeint', 'bigint', 'integer'].some((t) =>
                  colType.toLowerCase().includes(t)
                );

                return (
                  <tr key={colName} className="hover:bg-slate-50/70 transition-colors">
                    <td className="py-2.5 px-4 font-mono font-semibold text-[#0F172A]">
                      {colName}
                    </td>
                    <td className="py-2.5 px-4 font-mono text-[11px] text-blue-600">
                      <span className="bg-blue-50 px-2 py-0.5 rounded border border-blue-100">
                        {colType}
                      </span>
                    </td>
                    <td className="py-2.5 px-4 text-slate-500">
                      {isAudit ? (
                        <span className="bg-emerald-50 text-emerald-700 border border-emerald-200 text-[10px] font-bold px-2 py-0.5 rounded-full">
                          Audit Filter
                        </span>
                      ) : isId ? (
                        <span className="text-[11px] text-slate-500 font-medium">Identifier</span>
                      ) : isMetric ? (
                        <span className="text-[11px] text-blue-700 font-medium">Metric / Measure</span>
                      ) : (
                        <span className="text-[11px] text-slate-500">Dimension</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* Sample Clean Records Preview */}
      <div className="bg-white border border-[#E2E8F0] rounded-2xl shadow-2xs overflow-hidden">
        <div className="p-3.5 border-b border-[#E2E8F0] flex items-center gap-2 bg-[#F8FAFC]">
          <Table className="w-4 h-4 text-slate-600" />
          <h2 className="text-xs font-bold text-[#0F172A] uppercase tracking-wider">
            Sample Clean Records Preview (First {sampleRows.length} rows)
          </h2>
        </div>
        <div className="overflow-x-auto max-h-[350px]">
          <table className="w-full text-left text-xs border-collapse">
            <thead className="bg-[#F8FAFC] border-b border-[#E2E8F0] sticky top-0 z-10 text-[11px] font-bold text-[#475569] uppercase tracking-wider">
              <tr>
                {columns.map(([colName]) => (
                  <th key={colName} className="py-2 px-3 border-r border-[#E2E8F0] whitespace-nowrap">
                    {colName}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0] font-mono text-[11px] text-[#0F172A]">
              {sampleRows.map((row, idx) => (
                <tr key={idx} className="hover:bg-slate-50/70 transition-colors">
                  {columns.map(([colName]) => (
                    <td key={colName} className="py-1.5 px-3 border-r border-[#E2E8F0] whitespace-nowrap">
                      {row[colName] === null || row[colName] === undefined ? (
                        <span className="text-slate-300 italic">null</span>
                      ) : (
                        String(row[colName])
                      )}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
