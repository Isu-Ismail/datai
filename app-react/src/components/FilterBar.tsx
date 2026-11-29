import React from 'react';
import { Filter, X, RotateCcw } from 'lucide-react';
import type { ActiveFilters, DashboardFilterDef } from '../services/api';

interface FilterBarProps {
  filters: DashboardFilterDef[];
  activeFilters: ActiveFilters;
  onChangeFilter: (column: string, value: string) => void;
  onClearAll: () => void;
  isFiltering?: boolean;
}

export const FilterBar: React.FC<FilterBarProps> = ({
  filters,
  activeFilters,
  onChangeFilter,
  onClearAll,
  isFiltering = false,
}) => {
  const activeEntries = Object.entries(activeFilters).filter(([, v]) => v && v.trim() !== '');
  if (filters.length === 0 && activeEntries.length === 0) {
    return null;
  }

  return (
    <div className="bg-white border border-[#E2E8F0] rounded-2xl px-4 py-2.5 shadow-2xs flex items-center justify-between gap-3 flex-wrap">
      <div className="flex items-center gap-2.5 flex-wrap">
        <div className="flex items-center gap-1.5 text-xs font-bold text-slate-600 pr-1">
          <Filter className="w-3.5 h-3.5 text-blue-600" />
          <span>Slicers</span>
          {isFiltering && (
            <span className="w-3 h-3 border-2 border-blue-600 border-t-transparent rounded-full animate-spin ml-1" />
          )}
        </div>

        {filters.map((f) => {
          const currentVal = activeFilters[f.column] || '';
          const isSet = currentVal !== '';
          return (
            <div key={f.column} className="relative">
              <select
                aria-label={`Filter by ${f.label}`}
                value={currentVal}
                onChange={(e) => onChangeFilter(f.column, e.target.value)}
                className={`text-xs font-medium rounded-lg px-2.5 py-1.5 pr-6 border transition-colors cursor-pointer focus:outline-none ${
                  isSet
                    ? 'bg-blue-50 border-blue-300 text-blue-800 font-semibold'
                    : 'bg-slate-50 border-slate-200 text-slate-700 hover:bg-slate-100'
                }`}
              >
                <option value="">All {f.label}</option>
                {f.options.map((opt) => (
                  <option key={opt} value={opt}>
                    {opt}
                  </option>
                ))}
              </select>
            </div>
          );
        })}

        {/* Active Cross-Filter Chips */}
        {activeEntries.map(([col, val]) => (
          <button
            key={`chip-${col}`}
            onClick={() => onChangeFilter(col, '')}
            title={`Remove filter ${col} = ${val}`}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-blue-600 text-white text-[11px] font-semibold hover:bg-blue-700 transition-colors cursor-pointer"
          >
            <span className="opacity-80">{col}:</span>
            <span className="max-w-[140px] truncate">{val}</span>
            <X className="w-3 h-3 shrink-0" />
          </button>
        ))}
      </div>

      {activeEntries.length > 0 && (
        <button
          onClick={onClearAll}
          className="inline-flex items-center gap-1 text-[11px] font-semibold text-slate-500 hover:text-slate-900 px-2 py-1 rounded-lg hover:bg-slate-100 transition-colors cursor-pointer shrink-0"
        >
          <RotateCcw className="w-3 h-3" />
          <span>Clear all</span>
        </button>
      )}
    </div>
  );
};
