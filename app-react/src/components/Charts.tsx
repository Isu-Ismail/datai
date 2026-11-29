import React, { useState } from 'react';
import {
  ResponsiveContainer,
  XAxis,
  YAxis,
  Tooltip,
  Cell,
  PieChart,
  Pie,
  LineChart,
  Line,
  CartesianGrid,
} from 'recharts';
import { ChartCardToolbar, InlineWidgetTable } from './ChartCardActions';

export function extractLabelAndValue(row: Record<string, unknown>): { label: string; value: number } {
  if (!row || typeof row !== 'object') return { label: 'Item', value: 0 };
  
  const entries = Object.entries(row);
  if (entries.length === 0) return { label: 'Item', value: 0 };

  // 1. Find numeric value key (avoiding postal codes or IDs as metrics)
  let valueKey = entries.find(([k, v]) => typeof v === 'number' && !k.toLowerCase().includes('pincode') && !k.toLowerCase().includes('zip') && !k.toLowerCase().includes('_id') && k.toLowerCase() !== 'id')?.[0];
  if (!valueKey) {
    valueKey = entries.find(([k]) => ['count', 'total', 'revenue', 'sum', 'avg', 'val', 'records', 'institutions'].some(sub => k.toLowerCase().includes(sub)))?.[0];
  }
  if (!valueKey) {
    valueKey = entries.find(([_, v]) => typeof v === 'number')?.[0] || entries[entries.length - 1][0];
  }

  // 2. Find categorical label key
  let labelKey = entries.find(([k]) => k !== valueKey && !['__is_valid_audit', 'id'].includes(k))?.[0];
  if (!labelKey) {
    labelKey = entries[0][0];
  }

  const rawLabel = row[labelKey];
  const label = rawLabel !== null && rawLabel !== undefined && String(rawLabel).trim() !== '' ? String(rawLabel) : 'Unspecified';
  const rawVal = row[valueKey];
  const value = typeof rawVal === 'number' ? rawVal : Number(rawVal) || 0;

  return { label, value };
}

export interface TrendData {
  month_label: string;
  revenue: number;
}

const COLOR_PALETTE = [
  '#2563EB', '#0F172A', '#38BDF8', '#475569', '#6366F1',
  '#10B981', '#F59E0B', '#8B5CF6', '#EC4899', '#64748B'
];

export const RevenueByRegionCard: React.FC<{
  title?: string;
  subtitle?: string;
  badge?: string;
  data?: Array<Record<string, unknown>>;
  activeFilterValue?: string;
  onSelectFilter?: (value: string) => void;
}> = ({
  title = 'Distribution Breakdown',
  subtitle = 'bar_chart',
  badge = 'Active',
  data = [],
  activeFilterValue,
  onSelectFilter,
}) => {
  const [limit, setLimit] = useState<number | 'all'>(10);
  const [viewMode, setViewMode] = useState<'chart' | 'table'>('chart');

  // Normalize dynamic records
  const normalized = data.map((d) => extractLabelAndValue(d));
  const displayedData = limit === 'all' ? normalized : normalized.slice(0, limit);
  const maxVal = Math.max(...displayedData.map((d) => d.value || 0), 1);

  const isCurrency = subtitle.toLowerCase().includes('revenue') || title.toLowerCase().includes('revenue') || title.toLowerCase().includes('sales');

  return (
    <div className="bg-white border border-[#E2E8F0] rounded-2xl p-5 shadow-2xs flex flex-col justify-between min-h-[340px]">
      {/* Header with Title, Top N Filter Switcher & Chart/Table Toggle */}
      <div className="flex items-center justify-between gap-3 mb-3 shrink-0 flex-wrap">
        <div className="min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <h2 className="text-sm font-bold text-[#0F172A] truncate">{title}</h2>
            <span className="bg-[#F1F5F9] text-[#475569] text-[10px] font-semibold px-2 py-0.5 rounded-full shrink-0">
              {badge}
            </span>
          </div>
          <p className="text-[11px] text-[#94A3B8] truncate mt-0.5">{subtitle}</p>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {viewMode === 'chart' && (
            <div className="flex items-center gap-1 bg-slate-100 p-0.5 rounded-lg text-[10px] font-semibold text-slate-600 shrink-0">
              <button
                onClick={() => setLimit(5)}
                className={`px-2 py-0.5 rounded-md transition-colors cursor-pointer ${limit === 5 ? 'bg-white text-blue-600 shadow-2xs font-bold' : 'hover:text-slate-900'}`}
              >
                Top 5
              </button>
              <button
                onClick={() => setLimit(10)}
                className={`px-2 py-0.5 rounded-md transition-colors cursor-pointer ${limit === 10 ? 'bg-white text-blue-600 shadow-2xs font-bold' : 'hover:text-slate-900'}`}
              >
                Top 10
              </button>
              {normalized.length > 10 && (
                <button
                  onClick={() => setLimit('all')}
                  className={`px-2 py-0.5 rounded-md transition-colors cursor-pointer ${limit === 'all' ? 'bg-white text-blue-600 shadow-2xs font-bold' : 'hover:text-slate-900'}`}
                >
                  All ({normalized.length})
                </button>
              )}
            </div>
          )}
          <ChartCardToolbar
            viewMode={viewMode}
            onToggleView={setViewMode}
            title={title}
            data={data}
          />
        </div>
      </div>

      {/* Body: Chart or Inline Table */}
      {viewMode === 'table' ? (
        <div className="flex-1">
          <InlineWidgetTable
            data={data}
            onRowClick={onSelectFilter ? (r) => onSelectFilter(extractLabelAndValue(r).label) : undefined}
          />
        </div>
      ) : (
        <div className="flex-1 max-h-[260px] overflow-y-auto pr-2 space-y-2.5 scrollbar-thin scrollbar-thumb-slate-200">
          {displayedData.length === 0 ? (
            <div className="flex items-center justify-center h-full text-xs text-slate-400">
              No records to display
            </div>
          ) : (
            displayedData.map((item, index) => {
              const widthPct = Math.max(6, Math.min(100, Math.round((item.value / maxVal) * 100)));
              const color = COLOR_PALETTE[index % COLOR_PALETTE.length];
              const formattedVal = isCurrency
                ? `$${item.value.toLocaleString()}`
                : item.value.toLocaleString();
              const isSelected = activeFilterValue === item.label;

              return (
                <div
                  key={`${item.label}-${index}`}
                  onClick={() => onSelectFilter?.(item.label)}
                  title={onSelectFilter ? `Click to filter by ${item.label}` : item.label}
                  className={`flex items-center gap-3 group py-0.5 px-1.5 -mx-1.5 rounded-lg transition-colors ${
                    onSelectFilter ? 'cursor-pointer hover:bg-slate-50' : ''
                  } ${isSelected ? 'bg-blue-50/70 ring-1 ring-blue-400' : ''}`}
                >
                  <span className={`w-32 text-xs font-semibold truncate shrink-0 transition-colors ${isSelected ? 'text-blue-700' : 'text-slate-700 group-hover:text-blue-600'}`} title={item.label}>
                    {item.label}
                  </span>
                  <div className="flex-1 flex items-center gap-3">
                    <div className="flex-1 flex items-center bg-slate-50 rounded-md overflow-hidden p-0.5">
                      <div
                        style={{
                          width: `${widthPct}%`,
                          backgroundColor: color,
                        }}
                        className="h-5 rounded-md transition-all duration-500 shadow-2xs"
                      />
                    </div>
                    <span className="text-xs font-bold text-slate-600 font-mono shrink-0 text-right min-w-[50px]">
                      {formattedVal}
                    </span>
                  </div>
                </div>
              );
            })
          )}
        </div>
      )}
    </div>
  );
};

export const SegmentMixCard: React.FC<{
  title?: string;
  subtitle?: string;
  data?: Array<Record<string, unknown>>;
  activeFilterValue?: string;
  onSelectFilter?: (value: string) => void;
}> = ({
  title = 'Segment Mix',
  subtitle = 'pie_chart',
  data = [],
  activeFilterValue,
  onSelectFilter,
}) => {
  const [viewMode, setViewMode] = useState<'chart' | 'table'>('chart');
  const normalized = data.map((d) => extractLabelAndValue(d));
  const totalCount = normalized.reduce((acc, curr) => acc + (curr.value || 0), 0) || 1;
  const topItem = normalized[0]?.label || 'Primary';
  const topPct = Math.round(((normalized[0]?.value || 0) / totalCount) * 100);

  return (
    <div className="bg-white border border-[#E2E8F0] rounded-2xl p-5 shadow-2xs flex flex-col justify-between min-h-[340px]">
      <div className="flex items-start justify-between gap-2 mb-2 shrink-0">
        <div className="min-w-0">
          <h2 className="text-sm font-bold text-[#0F172A] truncate">{title}</h2>
          <p className="text-[11px] text-[#94A3B8] truncate mt-0.5">{subtitle}</p>
        </div>
        <ChartCardToolbar
          viewMode={viewMode}
          onToggleView={setViewMode}
          title={title}
          data={data}
        />
      </div>

      {viewMode === 'table' ? (
        <div className="flex-1">
          <InlineWidgetTable
            data={data}
            onRowClick={onSelectFilter ? (r) => onSelectFilter(extractLabelAndValue(r).label) : undefined}
          />
        </div>
      ) : (
        <>
          <div className="h-[190px] w-full relative flex items-center justify-center my-1">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={normalized}
                  dataKey="value"
                  nameKey="label"
                  cx="50%"
                  cy="50%"
                  innerRadius={54}
                  outerRadius={78}
                  stroke="#FFFFFF"
                  strokeWidth={3}
                  onClick={(_entry, index) => {
                    const lbl = normalized[index]?.label;
                    if (onSelectFilter && lbl) {
                      onSelectFilter(lbl);
                    }
                  }}
                  style={{ cursor: onSelectFilter ? 'pointer' : 'default' }}
                >
                  {normalized.map((item, index) => (
                    <Cell
                      key={`donut-${index}`}
                      fill={COLOR_PALETTE[index % COLOR_PALETTE.length]}
                      opacity={activeFilterValue && activeFilterValue !== item.label ? 0.45 : 1}
                    />
                  ))}
                </Pie>
                <Tooltip
                  formatter={(val: any, name: any) => [`${Number(val).toLocaleString()} records`, name]}
                  contentStyle={{
                    backgroundColor: '#FFFFFF',
                    borderRadius: '8px',
                    border: '1px solid #E2E8F0',
                    fontSize: '12px',
                    boxShadow: '0 4px 6px -1px rgba(0, 0, 0, 0.1)',
                  }}
                />
              </PieChart>
            </ResponsiveContainer>

            {/* Center label */}
            <div className="absolute inset-0 flex flex-col items-center justify-center pointer-events-none">
              <span className="text-xl font-extrabold text-[#0F172A] leading-tight">
                {topPct}%
              </span>
              <span className="text-[11px] text-[#64748B] font-medium truncate max-w-[95px] px-1 text-center" title={topItem}>
                {topItem}
              </span>
            </div>
          </div>

          {/* Dynamic legend */}
          <div className="flex items-center justify-center gap-3 text-[11px] text-[#475569] font-medium shrink-0 flex-wrap pt-1 border-t border-slate-100">
            {normalized.slice(0, 4).map((item, idx) => {
              const pct = Math.round((item.value / totalCount) * 100);
              const isSelected = activeFilterValue === item.label;
              return (
                <button
                  type="button"
                  key={`${item.label}-${idx}`}
                  onClick={() => onSelectFilter?.(item.label)}
                  className={`flex items-center gap-1.5 px-1.5 py-0.5 rounded-md transition-colors ${
                    onSelectFilter ? 'cursor-pointer hover:bg-slate-100' : ''
                  } ${isSelected ? 'bg-blue-50 text-blue-700 ring-1 ring-blue-300' : ''}`}
                  title={item.label}
                >
                  <span
                    className="w-2.5 h-2.5 rounded-full shrink-0"
                    style={{ backgroundColor: COLOR_PALETTE[idx % COLOR_PALETTE.length] }}
                  ></span>
                  <span className="truncate max-w-[85px]">{item.label}</span>
                  <span className="font-bold text-slate-700 font-mono">{pct}%</span>
                </button>
              );
            })}
          </div>
        </>
      )}
    </div>
  );
};

export const MonthlyTrendCard: React.FC<{
  title?: string;
  subtitle?: string;
  data?: TrendData[];
}> = ({
  title = 'Monthly Clean Revenue Trend',
  subtitle = 'comp_3 · line_chart · WHERE __is_valid_audit = 1',
  data = [
    { month_label: 'Apr', revenue: 118500 },
    { month_label: 'May', revenue: 148200 },
    { month_label: 'Jun', revenue: 133400 },
    { month_label: 'Jul', revenue: 192700 },
    { month_label: 'Aug', revenue: 237200 },
    { month_label: 'Sep', revenue: 296500 },
    { month_label: 'Oct', revenue: 356400 },
  ],
}) => {
  const [viewMode, setViewMode] = useState<'chart' | 'table'>('chart');
  const trendRows: Array<Record<string, unknown>> = data.map((d) => ({ ...d }));

  return (
    <div className="bg-white border border-[#E2E8F0] rounded-xl p-4 shadow-2xs mt-3.5">
      <div className="flex items-start justify-between gap-2 mb-2">
        <div>
          <h2 className="text-sm font-bold text-[#0F172A]">{title}</h2>
          <p className="text-[11px] text-[#94A3B8]">{subtitle}</p>
        </div>
        <ChartCardToolbar
          viewMode={viewMode}
          onToggleView={setViewMode}
          title={title}
          data={trendRows}
        />
      </div>

      {viewMode === 'table' ? (
        <InlineWidgetTable data={trendRows} />
      ) : (
        <div className="h-[180px] w-full">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={data} margin={{ top: 15, right: 25, left: 25, bottom: 5 }}>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#F1F5F9" />
              <XAxis
                dataKey="month_label"
                axisLine={false}
                tickLine={false}
                tick={{ fill: '#64748B', fontSize: 11, fontWeight: 500 }}
                padding={{ left: 20, right: 20 }}
              />
              <YAxis hide={true} domain={['dataMin - 1000', 'dataMax + 1000']} />
              <Tooltip
                formatter={(val: any) => [
                  Number(val) >= 1000 ? `$${Number(val).toLocaleString()}` : Number(val).toLocaleString(),
                  'Volume / Revenue',
                ]}
                contentStyle={{
                  backgroundColor: '#FFFFFF',
                  borderRadius: '8px',
                  border: '1px solid #E2E8F0',
                  fontSize: '12px',
                  boxShadow: '0 2px 4px rgba(0,0,0,0.05)',
                }}
              />
              <Line
                type="monotone"
                dataKey="revenue"
                stroke="#2563EB"
                strokeWidth={2.5}
                dot={{ r: 4, fill: '#2563EB', stroke: '#FFFFFF', strokeWidth: 2 }}
                activeDot={{ r: 6, fill: '#1D4ED8' }}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
};
