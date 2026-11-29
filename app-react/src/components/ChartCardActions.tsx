import React from 'react';
import { BarChart3, Table2, Download } from 'lucide-react';

export function downloadRowsAsCsv(filename: string, rows: Array<Record<string, unknown>>): void {
  if (!rows || rows.length === 0) return;
  const cols = Object.keys(rows[0]);
  const escapeCell = (val: unknown): string => {
    if (val === null || val === undefined) return '';
    const str = String(val);
    if (str.includes(',') || str.includes('"') || str.includes('\n')) {
      return `"${str.replace(/"/g, '""')}"`;
    }
    return str;
  };
  const header = cols.map(escapeCell).join(',');
  const body = rows.map((r) => cols.map((c) => escapeCell(r[c])).join(',')).join('\n');
  const csv = `${header}\n${body}`;
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.setAttribute('download', `${filename.replace(/[^a-z0-9_-]/gi, '_').toLowerCase()}.csv`);
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

export const ChartCardToolbar: React.FC<{
  viewMode: 'chart' | 'table';
  onToggleView: (mode: 'chart' | 'table') => void;
  title: string;
  data?: Array<Record<string, unknown>>;
}> = ({ viewMode, onToggleView, title, data = [] }) => {
  return (
    <div className="flex items-center gap-1 shrink-0">
      <div className="flex items-center bg-slate-100 p-0.5 rounded-lg">
        <button
          type="button"
          onClick={() => onToggleView('chart')}
          title="Chart view"
          className={`p-1 rounded-md transition-colors cursor-pointer ${
            viewMode === 'chart'
              ? 'bg-white text-blue-600 shadow-2xs'
              : 'text-slate-500 hover:text-slate-900'
          }`}
        >
          <BarChart3 className="w-3.5 h-3.5" />
        </button>
        <button
          type="button"
          onClick={() => onToggleView('table')}
          title="Table view"
          className={`p-1 rounded-md transition-colors cursor-pointer ${
            viewMode === 'table'
              ? 'bg-white text-blue-600 shadow-2xs'
              : 'text-slate-500 hover:text-slate-900'
          }`}
        >
          <Table2 className="w-3.5 h-3.5" />
        </button>
      </div>
      {data.length > 0 && (
        <button
          type="button"
          onClick={() => downloadRowsAsCsv(title || 'widget_data', data)}
          title="Export widget CSV"
          className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition-colors cursor-pointer"
        >
          <Download className="w-3.5 h-3.5" />
        </button>
      )}
    </div>
  );
};

export const InlineWidgetTable: React.FC<{
  data?: Array<Record<string, unknown>>;
  onRowClick?: (row: Record<string, unknown>) => void;
}> = ({ data = [], onRowClick }) => {
  if (!data || data.length === 0) {
    return (
      <div className="flex items-center justify-center h-[220px] text-xs text-slate-400 border border-dashed border-slate-200 rounded-xl">
        No records to display
      </div>
    );
  }

  const cols = Object.keys(data[0]);

  return (
    <div className="overflow-auto max-h-[245px] border border-slate-200 rounded-xl scrollbar-thin scrollbar-thumb-slate-200">
      <table className="w-full text-left border-collapse text-xs">
        <thead className="sticky top-0 bg-slate-50 border-b border-slate-200 z-10">
          <tr className="text-slate-500 font-semibold">
            {cols.map((col) => (
              <th key={col} className="py-2 px-3 font-mono whitespace-nowrap">
                {col}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {data.map((row, idx) => (
            <tr
              key={idx}
              onClick={() => onRowClick?.(row)}
              className={onRowClick ? 'hover:bg-blue-50/60 cursor-pointer' : 'hover:bg-slate-50/70'}
            >
              {cols.map((col) => {
                const val = row[col];
                const formatted =
                  typeof val === 'number' ? val.toLocaleString() : val === null || val === undefined ? 'NULL' : String(val);
                return (
                  <td key={col} className="py-1.5 px-3 text-slate-700 truncate max-w-[200px]" title={formatted}>
                    {formatted}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
};
