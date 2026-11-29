import React, { useState } from 'react';
import {
  Search,
  Table,
  ShieldCheck,
  Lightbulb,
  ArrowUpRight,
  Download,
} from 'lucide-react';
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
  Legend,
  Treemap,
} from 'recharts';
import { extractLabelAndValue } from './Charts';
import { ChartCardToolbar, InlineWidgetTable, downloadRowsAsCsv } from './ChartCardActions';

const PALETTE = [
  '#2563EB', '#0F172A', '#10B981', '#F59E0B', '#6366F1',
  '#38BDF8', '#8B5CF6', '#EC4899', '#64748B',
];

/* -------------------------------------------------------------------------- */
/* 1. Interactive Searchable Data Table Card (type: 'table')                  */
/* -------------------------------------------------------------------------- */
export const DataTableCard: React.FC<{
  title: string;
  subtitle?: string;
  data?: Array<Record<string, unknown>>;
  columns?: string[];
  highlightNulls?: boolean;
}> = ({
  title,
  subtitle = 'table',
  data = [],
  columns,
  highlightNulls = true,
}) => {
  const [search, setSearch] = useState('');

  const derivedCols =
    columns && columns.length > 0
      ? columns
      : data.length > 0
      ? Object.keys(data[0])
      : [];

  const filtered = data.filter((row) => {
    if (!search.trim()) return true;
    const q = search.toLowerCase();
    return Object.values(row).some((v) => String(v ?? '').toLowerCase().includes(q));
  });

  return (
    <div className="bg-white border border-[#E2E8F0] rounded-2xl p-5 shadow-2xs flex flex-col gap-3">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="w-8 h-8 rounded-xl bg-blue-50 border border-blue-100 flex items-center justify-center text-blue-600 shrink-0">
            <Table className="w-4 h-4" />
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <h2 className="text-sm font-bold text-[#0F172A] truncate">{title}</h2>
              <span className="bg-slate-100 text-slate-600 text-[10px] font-semibold px-2 py-0.5 rounded-full shrink-0">
                {filtered.length} {filtered.length === 1 ? 'row' : 'rows'}
              </span>
            </div>
            <p className="text-[11px] text-[#94A3B8] truncate">{subtitle}</p>
          </div>
        </div>

        <div className="flex items-center gap-2 w-full sm:w-auto">
          <div className="relative flex-1 sm:w-56">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2 pointer-events-none" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Filter records..."
              className="w-full pl-8 pr-3 py-1.5 text-xs bg-slate-50 border border-slate-200 rounded-lg focus:outline-none focus:bg-white focus:border-blue-400"
            />
          </div>
          {filtered.length > 0 && (
            <button
              type="button"
              onClick={() => downloadRowsAsCsv(title || 'table_export', filtered)}
              title="Export filtered table CSV"
              className="p-1.5 rounded-lg border border-slate-200 text-slate-500 hover:text-slate-800 hover:bg-slate-50 transition-colors cursor-pointer shrink-0"
            >
              <Download className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      </div>

      {derivedCols.length === 0 || filtered.length === 0 ? (
        <div className="py-10 text-center text-xs text-slate-400 border border-dashed border-slate-200 rounded-xl">
          No matching records found
        </div>
      ) : (
        <div className="overflow-auto max-h-[320px] border border-slate-200 rounded-xl scrollbar-thin scrollbar-thumb-slate-200">
          <table className="w-full text-left border-collapse text-xs">
            <thead className="sticky top-0 bg-slate-50 border-b border-slate-200 z-10">
              <tr className="text-slate-500 font-semibold">
                <th className="py-2.5 px-3 w-10">#</th>
                {derivedCols.map((col) => (
                  <th key={col} className="py-2.5 px-3 font-mono whitespace-nowrap">
                    {col}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {filtered.map((row, idx) => (
                <tr key={idx} className="hover:bg-slate-50/70">
                  <td className="py-2 px-3 font-mono text-slate-400">{idx + 1}</td>
                  {derivedCols.map((col) => {
                    const val = row[col];
                    const isNull = val === null || val === undefined || val === '';
                    return (
                      <td key={col} className="py-2 px-3 text-slate-700 max-w-[240px] truncate" title={isNull ? 'NULL' : String(val)}>
                        {isNull ? (
                          <span
                            className={`text-[10px] font-mono px-1.5 py-0.5 rounded ${
                              highlightNulls
                                ? 'bg-amber-50 text-amber-700 border border-amber-200 font-semibold'
                                : 'text-slate-300'
                            }`}
                          >
                            NULL
                          </span>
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
        </div>
      )}
    </div>
  );
};

/* -------------------------------------------------------------------------- */
/* 2. Data Quality & Completeness Scorecard (type: 'quality_card')            */
/* -------------------------------------------------------------------------- */
export const QualityScorecard: React.FC<{
  title: string;
  subtitle?: string;
  items?: Array<Record<string, unknown>>;
  data?: Array<Record<string, unknown>>;
}> = ({ title, subtitle = 'quality_card', items, data = [] }) => {
  const rows = items && items.length > 0 ? items : data;

  return (
    <div className="bg-white border border-[#E2E8F0] rounded-2xl p-5 shadow-2xs flex flex-col gap-3">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-xl bg-emerald-50 border border-emerald-100 flex items-center justify-center text-emerald-600 shrink-0">
            <ShieldCheck className="w-4 h-4" />
          </div>
          <div>
            <h2 className="text-sm font-bold text-[#0F172A]">{title}</h2>
            <p className="text-[11px] text-[#94A3B8]">{subtitle}</p>
          </div>
        </div>
        <span className="bg-emerald-50 border border-emerald-200 text-emerald-700 text-[10px] font-semibold px-2.5 py-0.5 rounded-full">
          {rows.length} fields audited
        </span>
      </div>

      <div className="max-h-[260px] overflow-y-auto pr-1 space-y-2.5 scrollbar-thin scrollbar-thumb-slate-200">
        {rows.map((r, idx) => {
          const colName = String(r.column || r.name || r.field || `Field ${idx + 1}`);
          const pct = Number(r.completeness ?? r.pct ?? r.percentage ?? 100);
          const nullCount = r.null_count !== undefined ? Number(r.null_count) : null;
          const totalRows = r.total_rows !== undefined ? Number(r.total_rows) : null;
          const note = r.note ? String(r.note) : null;

          const barColor =
            pct >= 99 ? 'bg-emerald-500' : pct >= 70 ? 'bg-blue-500' : 'bg-amber-500';

          return (
            <div key={colName} className="bg-slate-50/70 border border-slate-100 rounded-xl p-2.5 px-3">
              <div className="flex items-center justify-between text-xs mb-1.5">
                <div className="flex items-center gap-2 min-w-0">
                  <span className="font-mono font-bold text-slate-800 truncate">{colName}</span>
                  {r.dtype ? (
                    <span className="text-[10px] font-mono text-slate-400">{String(r.dtype)}</span>
                  ) : null}
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  {nullCount !== null && (
                    <span className="text-[10px] text-slate-500">
                      {nullCount} {totalRows ? `/ ${totalRows}` : ''} nulls
                    </span>
                  )}
                  <span className="font-mono font-bold text-slate-700">{pct}%</span>
                </div>
              </div>
              <div className="w-full h-2 bg-slate-200/70 rounded-full overflow-hidden">
                <div
                  style={{ width: `${Math.max(2, Math.min(100, pct))}%` }}
                  className={`h-full rounded-full transition-all duration-500 ${barColor}`}
                />
              </div>
              {note && <p className="text-[11px] text-amber-700 mt-1">{note}</p>}
            </div>
          );
        })}
      </div>
    </div>
  );
};

/* -------------------------------------------------------------------------- */
/* 3. Actionable Recommendations Card (type: 'recommendations')               */
/* -------------------------------------------------------------------------- */
export const RecommendationsCard: React.FC<{
  title: string;
  subtitle?: string;
  items?: Array<Record<string, unknown>>;
  data?: Array<Record<string, unknown>>;
}> = ({ title, subtitle = 'recommendations', items, data = [] }) => {
  const rows = items && items.length > 0 ? items : data;

  return (
    <div className="bg-white border border-[#E2E8F0] rounded-2xl p-5 shadow-2xs flex flex-col gap-3">
      <div className="flex items-center gap-2.5">
        <div className="w-8 h-8 rounded-xl bg-amber-50 border border-amber-100 flex items-center justify-center text-amber-600 shrink-0">
          <Lightbulb className="w-4 h-4" />
        </div>
        <div>
          <h2 className="text-sm font-bold text-[#0F172A]">{title}</h2>
          <p className="text-[11px] text-[#94A3B8]">{subtitle}</p>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
        {rows.map((item, idx) => {
          const itemTitle = String(item.title || item.action || `Action ${idx + 1}`);
          const desc = String(item.description || item.detail || '');
          const priority = String(item.priority || 'Medium');
          const impact = item.impact ? String(item.impact) : null;

          const badgeClass =
            priority.toLowerCase() === 'high'
              ? 'bg-red-50 text-red-700 border-red-200'
              : priority.toLowerCase() === 'low'
              ? 'bg-slate-100 text-slate-600 border-slate-200'
              : 'bg-amber-50 text-amber-700 border-amber-200';

          return (
            <div
              key={idx}
              className="bg-slate-50/70 border border-slate-200/80 rounded-xl p-3.5 flex flex-col justify-between gap-2"
            >
              <div>
                <div className="flex items-center justify-between gap-2 mb-1">
                  <span className="text-xs font-bold text-slate-900">{itemTitle}</span>
                  <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full border shrink-0 ${badgeClass}`}>
                    {priority}
                  </span>
                </div>
                {desc && <p className="text-xs text-slate-600 leading-relaxed">{desc}</p>}
              </div>

              {impact && (
                <div className="flex items-center gap-1 text-[11px] font-semibold text-blue-600 pt-1 border-t border-slate-200/60">
                  <ArrowUpRight className="w-3.5 h-3.5 shrink-0" />
                  <span>{impact}</span>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
};

/* -------------------------------------------------------------------------- */
/* 4. Progress / Coverage Breakdown Card (type: 'progress')                   */
/* -------------------------------------------------------------------------- */
export const ProgressBreakdownCard: React.FC<{
  title: string;
  subtitle?: string;
  data?: Array<Record<string, unknown>>;
  activeFilterValue?: string;
  onSelectFilter?: (value: string) => void;
}> = ({ title, subtitle = 'progress', data = [], activeFilterValue, onSelectFilter }) => {
  const [viewMode, setViewMode] = useState<'chart' | 'table'>('chart');
  const normalized = data.map((d) => extractLabelAndValue(d));
  const total = normalized.reduce((acc, cur) => acc + cur.value, 0) || 1;

  return (
    <div className="bg-white border border-[#E2E8F0] rounded-2xl p-5 shadow-2xs flex flex-col justify-between min-h-[260px] gap-4">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <h2 className="text-sm font-bold text-[#0F172A] truncate">{title}</h2>
          <p className="text-[11px] text-[#94A3B8] truncate">{subtitle}</p>
        </div>
        <ChartCardToolbar viewMode={viewMode} onToggleView={setViewMode} title={title} data={data} />
      </div>

      {viewMode === 'table' ? (
        <InlineWidgetTable
          data={data}
          onRowClick={onSelectFilter ? (r) => onSelectFilter(extractLabelAndValue(r).label) : undefined}
        />
      ) : (
        <>
          {/* Segmented Bar */}
          <div className="w-full h-4 rounded-full overflow-hidden flex bg-slate-100 p-0.5 gap-0.5">
            {normalized.map((item, idx) => {
              const pct = (item.value / total) * 100;
              if (pct <= 0) return null;
              return (
                <div
                  key={`${item.label}-${idx}`}
                  onClick={() => onSelectFilter?.(item.label)}
                  style={{ width: `${pct}%`, backgroundColor: PALETTE[idx % PALETTE.length] }}
                  className={`h-full first:rounded-l-full last:rounded-r-full transition-all duration-500 ${
                    onSelectFilter ? 'cursor-pointer hover:opacity-85' : ''
                  }`}
                  title={`${item.label}: ${item.value.toLocaleString()} (${Math.round(pct)}%)`}
                />
              );
            })}
          </div>

          {/* Breakdown Rows */}
          <div className="space-y-2 flex-1">
            {normalized.map((item, idx) => {
              const pct = Math.round((item.value / total) * 100);
              const isSelected = activeFilterValue === item.label;
              return (
                <div
                  key={`${item.label}-${idx}`}
                  onClick={() => onSelectFilter?.(item.label)}
                  className={`flex items-center justify-between text-xs py-1 px-1.5 -mx-1.5 rounded-lg transition-colors ${
                    onSelectFilter ? 'cursor-pointer hover:bg-slate-50' : ''
                  } ${isSelected ? 'bg-blue-50/70 ring-1 ring-blue-400' : ''}`}
                >
                  <div className="flex items-center gap-2 min-w-0">
                    <span
                      className="w-2.5 h-2.5 rounded-full shrink-0"
                      style={{ backgroundColor: PALETTE[idx % PALETTE.length] }}
                    />
                    <span className="font-semibold text-slate-700 truncate">{item.label}</span>
                  </div>
                  <div className="flex items-center gap-2 shrink-0 font-mono">
                    <span className="text-slate-500">{item.value.toLocaleString()}</span>
                    <span className="font-bold text-slate-900 w-10 text-right">{pct}%</span>
                  </div>
                </div>
              );
            })}
          </div>
        </>
      )}
    </div>
  );
};

/* -------------------------------------------------------------------------- */
/* 5. Stacked Bar Chart Card (type: 'stacked_bar')                            */
/* -------------------------------------------------------------------------- */
export const StackedBarCard: React.FC<{
  title: string;
  subtitle?: string;
  data?: Array<Record<string, unknown>>;
}> = ({ title, subtitle = 'stacked_bar', data = [] }) => {
  const [viewMode, setViewMode] = useState<'chart' | 'table'>('chart');
  const keys = data.length > 0 ? Object.keys(data[0]) : [];
  const categoryKey =
    keys.find((k) => typeof data[0]?.[k] === 'string') || keys[0] || 'category';
  const seriesKeys = keys.filter(
    (k) => k !== categoryKey && typeof data[0]?.[k] === 'number'
  );

  return (
    <div className="bg-white border border-[#E2E8F0] rounded-2xl p-5 shadow-2xs flex flex-col justify-between min-h-[340px]">
      <div className="flex items-start justify-between gap-2 mb-2">
        <div className="min-w-0">
          <h2 className="text-sm font-bold text-[#0F172A] truncate">{title}</h2>
          <p className="text-[11px] text-[#94A3B8] truncate">{subtitle}</p>
        </div>
        <ChartCardToolbar viewMode={viewMode} onToggleView={setViewMode} title={title} data={data} />
      </div>

      {viewMode === 'table' ? (
        <div className="flex-1">
          <InlineWidgetTable data={data} />
        </div>
      ) : (
        <div className="h-[240px] w-full">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data.slice(0, 12)} margin={{ top: 10, right: 15, left: 0, bottom: 10 }}>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#F1F5F9" />
              <XAxis
                dataKey={categoryKey}
                axisLine={false}
                tickLine={false}
                tick={{ fill: '#64748B', fontSize: 11 }}
              />
              <YAxis axisLine={false} tickLine={false} tick={{ fill: '#94A3B8', fontSize: 11 }} />
              <Tooltip
                contentStyle={{
                  backgroundColor: '#FFFFFF',
                  borderRadius: '8px',
                  border: '1px solid #E2E8F0',
                  fontSize: '12px',
                }}
              />
              <Legend wrapperStyle={{ fontSize: '11px' }} />
              {seriesKeys.map((sk, idx) => (
                <Bar
                  key={sk}
                  dataKey={sk}
                  stackId="a"
                  fill={PALETTE[idx % PALETTE.length]}
                  radius={idx === seriesKeys.length - 1 ? [4, 4, 0, 0] : [0, 0, 0, 0]}
                />
              ))}
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
};

/* -------------------------------------------------------------------------- */
/* 6. Treemap Concentration Card (type: 'treemap')                            */
/* -------------------------------------------------------------------------- */
const CustomTreemapCell: React.FC<{
  x?: number;
  y?: number;
  width?: number;
  height?: number;
  index?: number;
  name?: string;
  value?: number;
}> = ({ x = 0, y = 0, width = 0, height = 0, index = 0, name = '', value = 0 }) => {
  const fill = PALETTE[index % PALETTE.length];
  return (
    <g>
      <rect
        x={x}
        y={y}
        width={width}
        height={height}
        style={{ fill, stroke: '#FFFFFF', strokeWidth: 2 }}
        rx={6}
      />
      {width > 55 && height > 34 && (
        <>
          <text
            x={x + 8}
            y={y + 18}
            fill="#FFFFFF"
            fontSize={11}
            fontWeight={700}
          >
            {String(name).slice(0, Math.floor(width / 7))}
          </text>
          <text
            x={x + 8}
            y={y + 33}
            fill="rgba(255,255,255,0.85)"
            fontSize={10}
            fontWeight={600}
          >
            {Number(value).toLocaleString()}
          </text>
        </>
      )}
    </g>
  );
};

export const TreemapCard: React.FC<{
  title: string;
  subtitle?: string;
  data?: Array<Record<string, unknown>>;
}> = ({ title, subtitle = 'treemap', data = [] }) => {
  const [viewMode, setViewMode] = useState<'chart' | 'table'>('chart');
  const treeData = data.slice(0, 15).map((d) => {
    const { label, value } = extractLabelAndValue(d);
    return { name: label, size: Math.max(1, value), value };
  });

  return (
    <div className="bg-white border border-[#E2E8F0] rounded-2xl p-5 shadow-2xs flex flex-col justify-between min-h-[340px]">
      <div className="flex items-start justify-between gap-2 mb-2">
        <div className="min-w-0">
          <h2 className="text-sm font-bold text-[#0F172A] truncate">{title}</h2>
          <p className="text-[11px] text-[#94A3B8] truncate">{subtitle}</p>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <ChartCardToolbar viewMode={viewMode} onToggleView={setViewMode} title={title} data={data} />
        </div>
      </div>

      {viewMode === 'table' ? (
        <div className="flex-1">
          <InlineWidgetTable data={data} />
        </div>
      ) : (
        <div className="h-[240px] w-full">
          <ResponsiveContainer width="100%" height="100%">
            <Treemap
              data={treeData}
              dataKey="size"
              nameKey="name"
              content={<CustomTreemapCell />}
            >
              <Tooltip
                formatter={(val: unknown) => [Number(val).toLocaleString(), 'Count']}
                contentStyle={{
                  backgroundColor: '#FFFFFF',
                  borderRadius: '8px',
                  border: '1px solid #E2E8F0',
                  fontSize: '12px',
                }}
              />
            </Treemap>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
};
