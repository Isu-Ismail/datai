import { useEffect, useState, useCallback } from 'react';
import { HashRouter, Routes, Route, Navigate } from 'react-router-dom';
import { TopNavbar } from './components/TopNavbar';
import { EmptyStateUpload } from './components/EmptyStateUpload';
import { DashboardView } from './views/DashboardView';
import { DataView } from './views/DataView';
import { EditorView } from './views/EditorView';
import { AiAnalystPanel } from './components/AiAnalystPanel';
import {
  getDashboardSummary,
  getDashboardCharts,
  resetSession,
  pinWidgetToDashboard,
  generateAiDashboard,
} from './services/api';
import { useModal } from './context/ModalContext';
import { useDataiWebSocket } from './hooks/useDataiWebSocket';
import type { SummaryResponse, ChartsResponse, McpActivityItem } from './services/api';

export function App() {
  const { showAlert } = useModal();
  const [summary, setSummary] = useState<SummaryResponse | null>(null);
  const [charts, setCharts] = useState<ChartsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [isAiOpen, setIsAiOpen] = useState(true);
  const [mcpActivities, setMcpActivities] = useState<McpActivityItem[]>([]);

  const loadData = useCallback(async () => {
    try {
      const summaryResp = await getDashboardSummary();
      setSummary(summaryResp);

      if (summaryResp.has_data) {
        const chartsResp = await getDashboardCharts();
        setCharts(chartsResp);
      } else {
        setCharts(null);
      }
    } catch (err) {
      console.error('Failed to load dashboard data:', err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  // Single application WebSocket for real-time backend & MCP updates
  const { connected: wsConnected } = useDataiWebSocket({
    onDashboardUpdated: loadData,
    onMcpActivity: (activity) => {
      setMcpActivities((prev) => [activity, ...prev].slice(0, 30));
    },
  });

  const handleReset = async () => {
    try {
      await resetSession();
      setSummary({ has_data: false });
      setCharts(null);
    } catch (err) {
      console.error('Failed to reset session:', err);
    }
  };

  const handleDataLoaded = async () => {
    await loadData();
  };

  const handleToggleAi = () => {
    setIsAiOpen((prev) => !prev);
  };

  const handlePinWidget = async (sql: string, title: string, insight?: string) => {
    try {
      const res = await pinWidgetToDashboard({ sql, title, insight });
      if (summary?.file_name) {
        localStorage.setItem(`datai_dashboard_${summary.file_name}`, JSON.stringify(res.config));
      }
      // Re-query in-memory DuckDB and refresh dashboard components immediately without whole page reload
      await loadData();
    } catch (err: unknown) {
      console.error('Failed to pin widget to dashboard:', err);
      showAlert({
        title: 'Pin Failed',
        message: err instanceof Error ? err.message : 'Failed to pin widget to dashboard.',
        type: 'error',
      });
    }
  };

  const handleGenerateAi = async () => {
    try {
      setLoading(true);
      const res = await generateAiDashboard();
      if (summary?.file_name) {
        localStorage.setItem(`datai_dashboard_${summary.file_name}`, JSON.stringify(res.config));
      }
      await loadData();
    } catch (err: unknown) {
      console.error('Failed to generate AI dashboard:', err);
      showAlert({
        title: 'AI Generation Failed',
        message: err instanceof Error ? err.message : 'Failed to generate AI dashboard.',
        type: 'error',
      });
    } finally {
      setLoading(false);
    }
  };

  return (
    <HashRouter>
      <div className="h-screen w-screen overflow-hidden bg-[#F8F7F4] text-[#0F172A] flex flex-col font-sans antialiased selection:bg-blue-100">
        {/* Pinned Top Header Navbar */}
        <TopNavbar
          fileName={summary?.file_name}
          totalRows={summary?.total_rows_all ?? summary?.total_rows}
          tableCount={summary?.table_count ?? 1}
          quarantineRows={summary?.quarantine_rows_all ?? summary?.quarantine_rows}
          hasData={Boolean(summary?.has_data)}
          isAiOpen={isAiOpen}
          onToggleAi={handleToggleAi}
          onReset={handleReset}
        />

        {/* Main Application Viewport: Zero page scroll; left canvas scrolls independently */}
        <main className="flex-1 min-h-0 w-full overflow-hidden flex max-w-[1780px] mx-auto px-6 py-3.5 gap-5">
          {/* Left Workspace (Independently scrollable canvas) */}
          <div className="flex-1 min-h-0 h-full overflow-y-auto pr-1 scrollbar-thin scrollbar-thumb-slate-200">
            {loading ? (
              <div className="bg-white border border-[#E2E8F0] rounded-2xl p-12 shadow-2xs flex flex-col items-center justify-center min-h-[420px]">
                <div className="w-8 h-8 border-2 border-blue-600 border-t-transparent rounded-full animate-spin mb-3"></div>
                <p className="text-xs text-slate-500 font-medium">Connecting to in-memory DuckDB...</p>
              </div>
            ) : (
              <Routes>
                <Route
                  path="/"
                  element={
                    summary?.has_data ? (
                      <DashboardView
                        summary={summary}
                        charts={charts}
                        onRerun={loadData}
                        onAddWidget={() => showAlert({
                          title: 'Custom Widgets',
                          message: 'To add custom widgets to your dashboard, run any analytical query in the DuckDB Editor or ask the AI Analyst on the right, then click "Pin to dashboard.json"!',
                          type: 'info',
                        })}
                        onGenerateAi={handleGenerateAi}
                      />
                    ) : (
                      <EmptyStateUpload onDataLoaded={handleDataLoaded} />
                    )
                  }
                />
                <Route
                  path="/dashboard"
                  element={
                    summary?.has_data ? (
                      <DashboardView
                        summary={summary}
                        charts={charts}
                        onRerun={loadData}
                        onAddWidget={() => showAlert({
                          title: 'Custom Widgets',
                          message: 'To add custom widgets to your dashboard, run any analytical query in the DuckDB Editor or ask the AI Analyst on the right, then click "Pin to dashboard.json"!',
                          type: 'info',
                        })}
                        onGenerateAi={handleGenerateAi}
                      />
                    ) : (
                      <EmptyStateUpload onDataLoaded={handleDataLoaded} />
                    )
                  }
                />
                <Route
                  path="/data"
                  element={<DataView onRefreshData={loadData} />}
                />
                <Route
                  path="/quarantine"
                  element={<DataView onRefreshData={loadData} />}
                />
                <Route path="/schema" element={<DataView onRefreshData={loadData} />} />
                <Route path="/editor" element={<EditorView />} />
                <Route path="*" element={<Navigate to="/" replace />} />
              </Routes>
            )}
          </div>

          {/* Right AI Analyst Dock: 100% PINNED - NEVER MOVES OR SCROLLS WITH CANVAS */}
          <div className={`${isAiOpen ? 'w-[32%]' : 'w-12'} shrink-0 h-full flex flex-col transition-all duration-200`}>
            <AiAnalystPanel
              isOpen={isAiOpen}
              onToggleOpen={handleToggleAi}
              onPinWidget={handlePinWidget}
              wsConnected={wsConnected}
              mcpActivities={mcpActivities}
            />
          </div>
        </main>
      </div>
    </HashRouter>
  );
}

export default App;
