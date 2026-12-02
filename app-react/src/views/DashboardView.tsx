import React, { useRef, useState, useEffect } from 'react';
import { Sparkles, FileJson, Database, HelpCircle } from 'lucide-react';
import { Subheader } from '../components/Subheader';
import { FilterBar } from '../components/FilterBar';
import { KpiCards } from '../components/KpiCards';
import { InsightCard } from '../components/InsightCard';
import { RevenueByRegionCard, SegmentMixCard, MonthlyTrendCard } from '../components/Charts';
import {
  DataTableCard,
  QualityScorecard,
  RecommendationsCard,
  ProgressBreakdownCard,
  StackedBarCard,
  TreemapCard,
} from '../components/RichCards';
import {
  importDashboardConfig,
  listDashboards,
  activateDashboard,
  saveNamedDashboard,
  deleteNamedDashboard,
} from '../services/api';
import { useModal } from '../context/ModalContext';
import type {
  SummaryResponse,
  ChartsResponse,
  ActiveFilters,
  DashboardFilterDef,
  NamedDashboardItem,
} from '../services/api';

interface DashboardViewProps {
  summary: SummaryResponse | null;
  charts: ChartsResponse | null;
  availableFilters?: DashboardFilterDef[];
  activeFilters?: ActiveFilters;
  isFiltering?: boolean;
  onChangeFilter?: (column: string, value: string) => void;
  onClearFilters?: () => void;
  onRerun?: () => void;
  onAddWidget?: () => void;
  onGenerateAi?: () => void;
}

export const DashboardView: React.FC<DashboardViewProps> = ({
  summary,
  charts,
  availableFilters = [],
  activeFilters = {},
  isFiltering = false,
  onChangeFilter,
  onClearFilters,
  onRerun,
  onGenerateAi,
}) => {
  const toggleCrossFilter = (col: string | undefined, value: string) => {
    if (!col || !onChangeFilter) return;
    const nextVal = activeFilters[col] === value ? '' : value;
    onChangeFilter(col, nextVal);
  };
  const { showAlert } = useModal();
  const jsonFileInputRef = useRef<HTMLInputElement>(null);
  const [importingJson, setImportingJson] = useState(false);
  const [generatingAi, setGeneratingAi] = useState(false);
  const [dashboards, setDashboards] = useState<NamedDashboardItem[]>([]);
  const [activeDashboardId, setActiveDashboardId] = useState<string>('default');

  useEffect(() => {
    listDashboards()
      .then((res) => {
        setDashboards(res.dashboards || []);
        setActiveDashboardId(res.active_dashboard_id || 'default');
      })
      .catch(() => {});
  }, [summary?.title, summary?.is_empty_dashboard]);

  const handleSwitchDashboard = async (dashId: string) => {
    try {
      const res = await activateDashboard(dashId);
      setDashboards(res.dashboards);
      setActiveDashboardId(res.active_dashboard_id);
      if (onRerun) onRerun();
    } catch {
      // ignore
    }
  };

  const handleSaveNewDashboard = async (name: string) => {
    try {
      const res = await saveNamedDashboard(name);
      setDashboards(res.dashboards);
      setActiveDashboardId(res.active_dashboard_id);
      if (onRerun) onRerun();
    } catch {
      // ignore
    }
  };

  const handleDeleteNamedDashboard = async (dashId: string) => {
    try {
      const res = await deleteNamedDashboard(dashId);
      setDashboards(res.dashboards);
      setActiveDashboardId(res.active_dashboard_id);
      if (onRerun) onRerun();
    } catch {
      // ignore
    }
  };

  const chartTitles = charts?.titles || {};
  const hasMetrics = summary?.metrics && summary.metrics.length > 0;
  const hasRegionChart = charts?.revenue_by_region && charts.revenue_by_region.length > 0;
  const hasSegmentChart = charts?.segment_mix && charts.segment_mix.length > 0;
  const hasTrendChart = charts?.monthly_trend && charts.monthly_trend.length > 0;
  const hasExtraCharts = charts?.extra_charts && charts.extra_charts.length > 0;

  const isDashboardEmpty =
    summary?.is_empty_dashboard ||
    (!hasMetrics && !hasRegionChart && !hasSegmentChart && !hasTrendChart && !hasExtraCharts);

  const handleJsonUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    setImportingJson(true);
    try {
      const text = await file.text();
      const config = JSON.parse(text);
      await importDashboardConfig(config);
      if (onRerun) {
        onRerun();
      }
    } catch (err: unknown) {
      showAlert({
        title: 'Invalid Dashboard JSON',
        message: err instanceof Error ? err.message : 'The uploaded JSON file is malformed.',
        type: 'error',
      });
    } finally {
      setImportingJson(false);
      if (jsonFileInputRef.current) {
        jsonFileInputRef.current.value = '';
      }
    }
  };

  const handleAiGenerateClick = async () => {
    if (!onGenerateAi) return;
    setGeneratingAi(true);
    try {
      await onGenerateAi();
    } finally {
      setGeneratingAi(false);
    }
  };

  const tableCount = summary?.table_count ?? 1;
  const cleanAll = summary?.clean_rows_all ?? summary?.clean_rows ?? 0;

  return (
    <div className="flex flex-col gap-3.5">
      {/* Subheader: Two rows with header banner, divider, and action toolbar */}
      <Subheader
        title={summary?.title || 'datai Dashboard'}
        cleanCount={cleanAll}
        latencyMs={11}
        fileName={summary?.file_name}
        dashboards={dashboards}
        activeDashboardId={activeDashboardId}
        isDashboardEmpty={Boolean(isDashboardEmpty)}
        onRerun={onRerun}
        onDashboardImported={onRerun}
        onClearDashboard={onRerun}
        onSwitchDashboard={handleSwitchDashboard}
        onSaveNamedDashboard={handleSaveNewDashboard}
        onDeleteNamedDashboard={handleDeleteNamedDashboard}
      />

      {/* Hidden file input for Upload dashboard.json card */}
      <input
        ref={jsonFileInputRef}
        type="file"
        accept=".json"
        className="hidden"
        onChange={handleJsonUpload}
      />

      {/* When cleared to empty state, render clean canvas with file info & 2 primary options */}
      {isDashboardEmpty ? (
        <div className="flex flex-col gap-4 my-2">
          {/* Active File Banner */}
          <div className="bg-white border border-[#E2E8F0] rounded-2xl p-5 shadow-2xs flex items-center justify-between flex-wrap gap-4">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-blue-50 border border-blue-100 flex items-center justify-center text-blue-600 shadow-2xs">
                <Database className="w-5 h-5" />
              </div>
              <div>
                <div className="flex items-center gap-2">
                  <h2 className="text-sm font-bold text-slate-900">
                    {tableCount > 1
                      ? `${tableCount} Data Sources Cleaned`
                      : summary?.file_name || '1 Data Source Cleaned'}
                  </h2>
                  <span className="bg-emerald-50 border border-emerald-200 text-emerald-700 text-[10px] font-semibold px-2 py-0.5 rounded-full inline-flex items-center gap-1">
                    <span className="w-1.5 h-1.5 rounded-full bg-emerald-500"></span>
                    Verified Clean
                  </span>
                </div>
                <p className="text-xs text-slate-500 mt-0.5">
                  {cleanAll.toLocaleString()} clean records across {tableCount} {tableCount === 1 ? 'table' : 'tables'} ready in DuckDB memory
                </p>
              </div>
            </div>

            <div className="flex items-center gap-2">
              <span className="text-xs font-semibold text-slate-400">Empty Analytical Canvas</span>
            </div>
          </div>

          {/* Two Primary Action Cards: Upload dashboard.json vs Generate with AI */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {/* Card 1: Upload dashboard.json */}
            <div className="bg-white border border-[#E2E8F0] hover:border-blue-300 rounded-2xl p-6 shadow-2xs flex flex-col justify-between transition-all group">
              <div>
                <div className="w-12 h-12 rounded-xl bg-blue-50 border border-blue-100 flex items-center justify-center text-blue-600 mb-4 group-hover:scale-105 transition-transform shadow-2xs">
                  <FileJson className="w-6 h-6" />
                </div>
                <h3 className="text-base font-bold text-slate-900 mb-1">
                  Upload dashboard.json
                </h3>
                <p className="text-xs text-slate-500 leading-relaxed mb-6">
                  Load a custom dashboard JSON layout with pre-defined SQL queries, metric cards, unit labels, and interactive chart components.
                </p>
              </div>

              <button
                onClick={() => jsonFileInputRef.current?.click()}
                disabled={importingJson}
                className="w-full bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold py-2.5 px-4 rounded-xl flex items-center justify-center gap-2 transition-colors cursor-pointer shadow-xs disabled:opacity-50"
              >
                <FileJson className="w-4 h-4 text-blue-400" />
                <span>{importingJson ? 'Importing JSON...' : 'Upload dashboard.json'}</span>
              </button>
            </div>

            {/* Card 2: Generate with AI */}
            <div className="bg-white border border-[#E2E8F0] hover:border-indigo-300 rounded-2xl p-6 shadow-2xs flex flex-col justify-between transition-all group">
              <div>
                <div className="w-12 h-12 rounded-xl bg-indigo-50 border border-indigo-100 flex items-center justify-center text-indigo-600 mb-4 group-hover:scale-105 transition-transform shadow-2xs">
                  <Sparkles className="w-6 h-6" />
                </div>
                <h3 className="text-base font-bold text-slate-900 mb-1 flex items-center gap-2">
                  <span>Generate with AI</span>
                  <span className="text-[10px] font-bold bg-indigo-50 border border-indigo-100 text-indigo-600 px-2 py-0.5 rounded-full">
                    Google Gemini
                  </span>
                </h3>
                <p className="text-xs text-slate-500 leading-relaxed mb-6">
                  Automatically analyze columns, detect key groupings (like district, village, and contact), and generate smart KPI cards and charts in one click.
                </p>
              </div>

              <button
                onClick={handleAiGenerateClick}
                disabled={generatingAi}
                className="w-full bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold py-2.5 px-4 rounded-xl flex items-center justify-center gap-2 transition-colors cursor-pointer shadow-xs disabled:opacity-50"
              >
                <Sparkles className="w-4 h-4 text-indigo-200 animate-pulse" />
                <span>{generatingAi ? 'Analyzing & Generating...' : 'Generate Dashboard with AI'}</span>
              </button>
            </div>
          </div>

          {/* Bottom Guide: Pin from AI Analyst */}
          <div className="bg-[#F8FAFC] border border-dashed border-slate-200 rounded-2xl p-5 text-center flex flex-col items-center justify-center">
            <div className="flex items-center gap-2 text-xs font-semibold text-slate-700 mb-1">
              <HelpCircle className="w-4 h-4 text-blue-600" />
              <span>Or build your canvas query-by-query</span>
            </div>
            <p className="text-xs text-slate-500 max-w-lg leading-relaxed">
              Ask questions to the <strong className="text-slate-700">datai AI Analyst</strong> in the right panel. Any query results can be added immediately to your dashboard by clicking <code className="bg-blue-50 text-blue-600 px-1.5 py-0.5 rounded font-mono text-[11px]">Pin to dashboard.json</code>.
            </p>
          </div>
        </div>
      ) : (
        <>
          {/* Global Slicer & Cross-Filter Bar */}
          {onChangeFilter && onClearFilters && (
            <FilterBar
              filters={availableFilters}
              activeFilters={activeFilters}
              onChangeFilter={onChangeFilter}
              onClearAll={onClearFilters}
              isFiltering={isFiltering}
            />
          )}

          {/* Executive Narrative Insight Card */}
          {summary?.insights && (
            <InsightCard
              insights={summary.insights}
              fileName={summary.file_name}
              cleanRows={summary.clean_rows}
              quarantineRows={summary.quarantine_rows}
            />
          )}

          {/* KPI Metric Cards */}
          {hasMetrics && <KpiCards metrics={summary?.metrics} />}

          {/* Two side-by-side analytical cards: Revenue by Region (bar) + Segment Mix (donut) */}
          {(hasRegionChart || hasSegmentChart) && (
            <div className="grid grid-cols-12 gap-3.5">
              {hasRegionChart && (
                <div className={hasSegmentChart ? "col-span-7" : "col-span-12"}>
                  <RevenueByRegionCard
                    title={chartTitles['revenue_by_region'] || "Revenue by Region"}
                    subtitle={chartTitles['revenue_by_region'] ? "custom · bar_chart" : "comp_1 · bar_chart"}
                    badge={summary?.title ? "Active" : "Q3 2026"}
                    data={charts?.revenue_by_region}
                    activeFilterValue={
                      charts?.filter_columns?.['revenue_by_region']
                        ? activeFilters[charts.filter_columns['revenue_by_region']]
                        : undefined
                    }
                    onSelectFilter={
                      charts?.filter_columns?.['revenue_by_region']
                        ? (v) => toggleCrossFilter(charts.filter_columns!['revenue_by_region'], v)
                        : undefined
                    }
                  />
                </div>
              )}
              {hasSegmentChart && (
                <div className={hasRegionChart ? "col-span-5" : "col-span-12"}>
                  <SegmentMixCard
                    title={chartTitles['segment_mix'] || "Segment Mix"}
                    subtitle={chartTitles['segment_mix'] ? "custom · pie_chart" : "comp_2 · pie_chart"}
                    data={charts?.segment_mix}
                    activeFilterValue={
                      charts?.filter_columns?.['segment_mix']
                        ? activeFilters[charts.filter_columns['segment_mix']]
                        : undefined
                    }
                    onSelectFilter={
                      charts?.filter_columns?.['segment_mix']
                        ? (v) => toggleCrossFilter(charts.filter_columns!['segment_mix'], v)
                        : undefined
                    }
                  />
                </div>
              )}
            </div>
          )}

          {/* Full width chart: Trend */}
          {hasTrendChart && (
            <div>
              <MonthlyTrendCard
                title={chartTitles['monthly_trend'] || "Monthly Clean Revenue Trend"}
                subtitle={chartTitles['monthly_trend'] ? "custom · trend_distribution" : "comp_3 · line_chart · WHERE __is_valid_audit = 1"}
                data={charts?.monthly_trend}
              />
            </div>
          )}

          {/* Pinned Extra AI Charts Grid */}
          {hasExtraCharts && (
            <div className="grid grid-cols-12 gap-3.5 mt-1">
              {charts!.extra_charts!.map((ec) => {
                const isFullWidth =
                  ec.col_span === 12 ||
                  ['table', 'quality_card', 'recommendations'].includes(ec.type);
                const colSpanClass = isFullWidth
                  ? 'col-span-12'
                  : 'col-span-12 lg:col-span-6';

                return (
                  <div key={ec.id} className={colSpanClass}>
                    {ec.type === 'table' ? (
                      <DataTableCard
                        title={ec.title}
                        subtitle="interactive · data_table"
                        data={ec.data}
                        columns={ec.columns}
                        highlightNulls={ec.highlight_nulls}
                      />
                    ) : ec.type === 'quality_card' ? (
                      <QualityScorecard
                        title={ec.title}
                        subtitle="completeness · audit_scorecard"
                        items={ec.items}
                        data={ec.data}
                      />
                    ) : ec.type === 'recommendations' ? (
                      <RecommendationsCard
                        title={ec.title}
                        subtitle="next_steps · action_plan"
                        items={ec.items}
                        data={ec.data}
                      />
                    ) : ec.type === 'progress' ? (
                      <ProgressBreakdownCard
                        title={ec.title}
                        subtitle="coverage · progress_breakdown"
                        data={ec.data}
                        activeFilterValue={ec.filter_column ? activeFilters[ec.filter_column] : undefined}
                        onSelectFilter={
                          ec.filter_column ? (v) => toggleCrossFilter(ec.filter_column, v) : undefined
                        }
                      />
                    ) : ec.type === 'stacked_bar' ? (
                      <StackedBarCard
                        title={ec.title}
                        subtitle="multi_series · stacked_bar"
                        data={ec.data}
                      />
                    ) : ec.type === 'treemap' ? (
                      <TreemapCard
                        title={ec.title}
                        subtitle="hierarchy · treemap"
                        data={ec.data}
                      />
                    ) : ec.type === 'donut' ? (
                      <SegmentMixCard
                        title={ec.title}
                        subtitle="pinned · pie_chart"
                        data={ec.data}
                        activeFilterValue={ec.filter_column ? activeFilters[ec.filter_column] : undefined}
                        onSelectFilter={
                          ec.filter_column ? (v) => toggleCrossFilter(ec.filter_column, v) : undefined
                        }
                      />
                    ) : (
                      <RevenueByRegionCard
                        title={ec.title}
                        subtitle={ec.type === 'horizontal_bar' ? 'pinned · horizontal_bar' : 'pinned · bar_chart'}
                        badge="AI Pinned"
                        data={ec.data}
                        activeFilterValue={ec.filter_column ? activeFilters[ec.filter_column] : undefined}
                        onSelectFilter={
                          ec.filter_column ? (v) => toggleCrossFilter(ec.filter_column, v) : undefined
                        }
                      />
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </>
      )}
    </div>
  );
};
