import React, { useState, useEffect } from 'react';
import {
  Play,
  Terminal,
  Download,
  AlertCircle,
  CheckCircle2,
  Clock,
  Trash2,
  Table2,
} from 'lucide-react';
import { runSqlQuery, listLoadedTables } from '../services/api';
import type { QueryResponse } from '../services/api';
import { VisualTableEditor } from '../components/VisualTableEditor';

const STORAGE_SQL_KEY = 'datai_editor_sql';
const STORAGE_RESULT_KEY = 'datai_editor_result';

const SAMPLE_QUERIES = [
  {
    label: 'Clean Records (First 50)',
    sql: 'SELECT * FROM clean_data LIMIT 50;',
  },
  {
    label: 'Quarantined Records Only',
    sql: 'SELECT * FROM data WHERE __is_valid_audit = 0 LIMIT 50;',
  },
  {
    label: 'Aggregate Counts by Category',
    sql: `SELECT 
    COALESCE(district, region, 'Unknown') AS category, 
    COUNT(*) AS total_records 
FROM clean_data 
GROUP BY 1 
ORDER BY total_records DESC 
LIMIT 10;`,
  },
  {
    label: 'Data Quality Summary',
    sql: `SELECT 
    __is_valid_audit AS is_clean, 
    COUNT(*) AS row_count, 
    ROUND(COUNT(*) * 100.0 / (SELECT COUNT(*) FROM data), 2) AS percentage 
FROM data 
GROUP BY __is_valid_audit;`,
  },
];

export const EditorView: React.FC = () => {
  const [tableNames, setTableNames] = useState<string[]>([]);
  const [editorMode, setEditorMode] = useState<'sql' | 'visual'>(() => {
    const saved = sessionStorage.getItem('datai_editor_mode');
    return saved === 'visual' ? 'visual' : 'sql';
  });
  const [sql, setSql] = useState<string>(() => {
    return localStorage.getItem(STORAGE_SQL_KEY) || 'SELECT * FROM clean_data LIMIT 25;';
  });

  useEffect(() => {
    listLoadedTables()
      .then((resp) => setTableNames(resp.tables.map((t) => t.table_name)))
      .catch(() => {});
  }, []);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<QueryResponse | null>(() => {
    try {
      const saved = sessionStorage.getItem(STORAGE_RESULT_KEY);
      return saved ? JSON.parse(saved) : null;
    } catch {
      return null;
    }
  });
  const [filterText, setFilterText] = useState('');

  const handleSqlChange = (newSql: string) => {
    setSql(newSql);
    localStorage.setItem(STORAGE_SQL_KEY, newSql);
  };

  const handleRunQuery = async (queryToRun?: string) => {
    const targetSql = (queryToRun || sql).trim();
    if (!targetSql || loading) return;

    setLoading(true);
    setError(null);
    try {
      const resp = await runSqlQuery(targetSql);
      setResult(resp);
      sessionStorage.setItem(STORAGE_RESULT_KEY, JSON.stringify(resp));
      localStorage.setItem(STORAGE_SQL_KEY, targetSql);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'SQL Execution Error');
      setResult(null);
      sessionStorage.removeItem(STORAGE_RESULT_KEY);
    } finally {
      setLoading(false);
    }
  };

  const handleClear = () => {
    setSql('');
    setResult(null);
    setError(null);
    setFilterText('');
    localStorage.removeItem(STORAGE_SQL_KEY);
    sessionStorage.removeItem(STORAGE_RESULT_KEY);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
      e.preventDefault();
      handleRunQuery();
    }
  };

  const handleExportCsv = () => {
    if (!result || result.rows.length === 0) return;
    const headers = result.columns.join(',');
    const rows = result.rows.map((row) =>
      result.columns
        .map((col) => {
          const val = row[col];
          if (val === null || val === undefined) return '';
          const str = String(val).replace(/"/g, '""');
          return `"${str}"`;
        })
        .join(',')
    );
    const csvContent = [headers, ...rows].join('\n');
    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.setAttribute('download', 'duckdb_query_result.csv');
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  const filteredRows =
    result?.rows.filter((r) => {
      if (!filterText) return true;
      return Object.values(r).some((v) =>
        String(v ?? '').toLowerCase().includes(filterText.toLowerCase())
      );
    }) || [];

  return (
    <div className="flex flex-col gap-4">
      {/* Header Bar */}
      <div className="bg-white border border-[#E2E8F0] rounded-2xl p-4 shadow-2xs flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-slate-900 flex items-center justify-center text-white">
            <Terminal className="w-5 h-5 text-blue-400" />
          </div>
          <div>
            <h1 className="text-base font-bold text-[#0F172A]">DuckDB SQL Editor</h1>
            <p className="text-xs text-[#64748B] flex items-center gap-1 flex-wrap">
              <span>Tables available:</span>
              {tableNames.map((t) => (
                <code key={t} className="bg-blue-50 text-blue-700 px-1.5 py-0.5 rounded text-[11px] font-mono font-semibold">
                  {t}
                </code>
              ))}
              <code className="bg-slate-100 text-blue-700 px-1.5 py-0.5 rounded text-[11px] font-mono">clean_data</code>
              <code className="bg-slate-100 text-slate-700 px-1.5 py-0.5 rounded text-[11px] font-mono">data</code>
            </p>
          </div>
        </div>

        {/* Mode Switcher + Quick Sample Queries Dropdown */}
        <div className="flex items-center gap-2.5">
          <div className="bg-slate-100 p-1 rounded-xl flex items-center gap-1">
            <button
              type="button"
              onClick={() => {
                setEditorMode('sql');
                sessionStorage.setItem('datai_editor_mode', 'sql');
              }}
              className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs font-semibold cursor-pointer transition-colors ${
                editorMode === 'sql' ? 'bg-white text-blue-600 shadow-2xs' : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <Terminal className="w-3.5 h-3.5" />
              <span>SQL Editor</span>
            </button>
            <button
              type="button"
              onClick={() => {
                setEditorMode('visual');
                sessionStorage.setItem('datai_editor_mode', 'visual');
              }}
              className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs font-semibold cursor-pointer transition-colors ${
                editorMode === 'visual' ? 'bg-white text-blue-600 shadow-2xs' : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <Table2 className="w-3.5 h-3.5" />
              <span>Visual Editor</span>
            </button>
          </div>
          {editorMode === 'sql' && (
          <select
            onChange={(e) => {
              if (e.target.value) {
                handleSqlChange(e.target.value);
                handleRunQuery(e.target.value);
              }
            }}
            defaultValue=""
            className="bg-slate-50 hover:bg-slate-100 border border-slate-200 text-[#0F172A] text-xs font-semibold py-1.5 px-3 rounded-lg cursor-pointer focus:outline-none focus:ring-1 focus:ring-blue-500"
          >
            <option value="" disabled>
              Sample Queries...
            </option>
            {SAMPLE_QUERIES.map((q, idx) => (
              <option key={idx} value={q.sql}>
                {q.label}
              </option>
            ))}
          </select>
          )}
        </div>
      </div>

      {editorMode === 'visual' ? (
        <VisualTableEditor tableNames={tableNames} />
      ) : (
        <>

      {/* Editor Box */}
      <div className="bg-white border border-[#E2E8F0] rounded-2xl shadow-2xs overflow-hidden flex flex-col">
        {/* Editor Toolbar */}
        <div className="bg-[#F8FAFC] border-b border-[#E2E8F0] px-4 py-2 flex items-center justify-between">
          <div className="flex items-center gap-2 text-xs text-slate-500 font-mono">
            <span>SQL Query</span>
            <span className="text-slate-300">|</span>
            <span className="text-[11px] text-slate-400">Ctrl + Enter to run</span>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={handleClear}
              className="text-slate-500 hover:text-red-600 border border-slate-200 hover:border-red-200 hover:bg-red-50 text-xs font-semibold px-2.5 py-1 rounded-lg flex items-center gap-1.5 transition-colors cursor-pointer"
              title="Clear query and results"
            >
              <Trash2 className="w-3.5 h-3.5" />
              <span>Clear</span>
            </button>
            <button
              onClick={() => handleRunQuery()}
              disabled={loading || !sql.trim()}
              className="bg-[#2563EB] hover:bg-[#1D4ED8] disabled:bg-slate-200 text-white text-xs font-semibold px-4 py-1.5 rounded-lg flex items-center gap-1.5 transition-colors cursor-pointer disabled:cursor-not-allowed shadow-xs"
            >
              <Play className="w-3.5 h-3.5 fill-current" />
              <span>{loading ? 'Executing...' : 'Run Query'}</span>
            </button>
          </div>
        </div>

        {/* Text Area */}
        <div className="p-3 bg-slate-900">
          <textarea
            value={sql}
            onChange={(e) => handleSqlChange(e.target.value)}
            onKeyDown={handleKeyDown}
            rows={5}
            placeholder="SELECT * FROM clean_data LIMIT 20;"
            className="w-full bg-transparent text-emerald-400 font-mono text-xs focus:outline-none resize-y leading-relaxed placeholder-slate-600 selection:bg-blue-600 selection:text-white"
            spellCheck={false}
          />
        </div>
      </div>

      {/* Error Message */}
      {error && (
        <div className="bg-red-50 border border-red-200 text-red-800 text-xs font-medium px-4 py-3 rounded-xl flex items-start gap-2.5">
          <AlertCircle className="w-4 h-4 text-red-600 shrink-0 mt-0.5" />
          <div className="flex-1 font-mono text-[11px] whitespace-pre-wrap">{error}</div>
        </div>
      )}

      {/* Query Results */}
      {result && (
        <div className="bg-white border border-[#E2E8F0] rounded-2xl shadow-2xs overflow-hidden flex flex-col">
          {/* Results Summary Bar */}
          <div className="p-3.5 border-b border-[#E2E8F0] flex items-center justify-between bg-[#F8FAFC]">
            <div className="flex items-center gap-3">
              <span className="text-xs font-bold text-[#0F172A] flex items-center gap-1.5">
                <CheckCircle2 className="w-4 h-4 text-emerald-600" />
                Query Results ({result.row_count.toLocaleString()} rows)
              </span>
              <span className="inline-flex items-center gap-1 text-[11px] text-slate-500 font-mono bg-white border border-slate-200 px-2 py-0.5 rounded-md">
                <Clock className="w-3 h-3 text-slate-400" />
                {result.latency_ms} ms
              </span>
              {result.displayed_count < result.row_count && (
                <span className="text-[11px] text-slate-400">
                  (Showing first {result.displayed_count})
                </span>
              )}
            </div>

            <div className="flex items-center gap-2">
              <input
                type="text"
                placeholder="Filter results..."
                value={filterText}
                onChange={(e) => setFilterText(e.target.value)}
                className="text-xs bg-white border border-slate-200 rounded-lg px-2.5 py-1 focus:outline-none focus:ring-1 focus:ring-blue-500 placeholder-slate-400"
              />
              <button
                onClick={handleExportCsv}
                className="bg-white hover:bg-slate-50 text-slate-700 border border-slate-200 text-xs font-semibold px-3 py-1 rounded-lg flex items-center gap-1.5 transition-colors cursor-pointer shadow-2xs"
              >
                <Download className="w-3.5 h-3.5 text-slate-500" />
                <span>Export CSV</span>
              </button>
            </div>
          </div>

          {/* Table */}
          <div className="overflow-x-auto max-h-[450px]">
            <table className="w-full text-left text-xs border-collapse">
              <thead className="bg-[#F8FAFC] border-b border-[#E2E8F0] sticky top-0 z-10 text-[11px] font-bold text-[#475569] uppercase tracking-wider">
                <tr>
                  <th className="py-2.5 px-3 border-r border-[#E2E8F0] w-12 text-center">#</th>
                  {result.columns.map((col) => (
                    <th key={col} className="py-2.5 px-3 border-r border-[#E2E8F0] whitespace-nowrap">
                      {col}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0] font-mono text-[11px] text-[#0F172A]">
                {filteredRows.length === 0 ? (
                  <tr>
                    <td colSpan={result.columns.length + 1} className="py-8 text-center text-slate-400 font-sans">
                      No matching records found.
                    </td>
                  </tr>
                ) : (
                  filteredRows.map((row, rIdx) => (
                    <tr key={rIdx} className="hover:bg-slate-50/70 transition-colors">
                      <td className="py-2 px-3 border-r border-[#E2E8F0] text-center text-[#64748B] font-sans font-medium">
                        {rIdx + 1}
                      </td>
                      {result.columns.map((col) => {
                        const val = row[col];
                        return (
                          <td key={col} className="py-2 px-3 border-r border-[#E2E8F0] whitespace-nowrap">
                            {val === null || val === undefined ? (
                              <span className="text-slate-300 italic">null</span>
                            ) : (
                              String(val)
                            )}
                          </td>
                        );
                      })}
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}
        </>
      )}
    </div>
  );
};
