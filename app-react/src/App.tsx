import { useEffect, useState, useCallback } from 'react';
import { HashRouter, Routes, Route, Navigate } from 'react-router-dom';
import { TopNavbar } from './components/TopNavbar';
import { EmptyStateUpload } from './components/EmptyStateUpload';
import { DashboardView } from './views/DashboardView';
import { DataView } from './views/DataView';
import { EditorView } from './views/EditorView';
import { ScratchpadView } from './views/ScratchpadView';
import { SettingsView } from './views/settings/SettingsView';
import { AiAnalystPanel } from './components/AiAnalystPanel';
import { LoginScreen } from './components/LoginScreen';
import {
  getAuthStatus,
  getDashboardSummary,
  getDashboardCharts,
  getDashboardFilters,
  resetSession,
  pinWidgetToDashboard,
  generateAiDashboard,
} from './services/api';
import { useModal } from './context/ModalContext';
import { useDataiWebSocket } from './hooks/useDataiWebSocket';
import type {
  AuthUser,
  SummaryResponse,
  ChartsResponse,
  McpActivityItem,
  ActiveFilters,
  DashboardFilterDef,
} from './services/api';

export function App() {
  const { showAlert } = useModal();
  const [authChecked, setAuthChecked] = useState(false);
  const [requireLogin, setRequireLogin] = useState(true);
  const [authUser, setAuthUser] = useState<AuthUser | null>(null);
  const [summary, setSummary] = useState<SummaryResponse | null>(null);
  const [charts, setCharts] = useState<ChartsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [isAiOpen, setIsAiOpen] = useState<boolean>(() => {
    const saved = sessionStorage.getItem('datai_ai_dock_open');
    return saved === null ? true : saved === 'true';
  });
  const [mcpActivities, setMcpActivities] = useState<McpActivityItem[]>([]);
  const [activeFilters, setActiveFilters] = useState<ActiveFilters>(() => {
    try {
      const raw = sessionStorage.getItem('datai_active_filters');
      return raw ? JSON.parse(raw) : {};
    } catch {
      return {};
    }
  });
  const [availableFilters, setAvailableFilters] = useState<DashboardFilterDef[]>([]);
  const [isFiltering, setIsFiltering] = useState(false);
  const [refreshNonce, setRefreshNonce] = useState(0);

  const loadData = useCallback(async (filtersOverride?: ActiveFilters) => {
    const effectiveFilters = filtersOverride !== undefined ? filtersOverride : activeFilters;
    try {
      const summaryResp = await getDashboardSummary(effectiveFilters);
      setSummary(summaryResp);

      if (summaryResp.has_data) {
        const [chartsResp, filtersResp] = await Promise.all([
          getDashboardCharts(effectiveFilters),
          getDashboardFilters(),
        ]);
        setCharts(chartsResp);
        setAvailableFilters(filtersResp.filters || []);
      } else {
        setCharts(null);
        setAvailableFilters([]);
      }
    } catch (err) {
      console.error('Failed to load dashboard data:', err);
    } finally {
      setLoading(false);
    }
  }, [activeFilters]);

  const isAuthorized = authChecked && (!requireLogin || (authUser !== null && !authUser.must_change_password));

  useEffect(() => {
    let active = true;
    getAuthStatus()
      .then((res) => {
        if (!active) return;
        setRequireLogin(Boolean(res.require_login ?? res.auth_enabled));
        setAuthUser(res.user);
      })
      .catch(() => {
        if (!active) return;
        setRequireLogin(true);
        setAuthUser(null);
      })
      .finally(() => {
        if (active) setAuthChecked(true);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (isAuthorized) {
      loadData();
    }
  }, [isAuthorized, loadData]);

  const handleFilterChange = async (column: string, value: string) => {
    const nextFilters = { ...activeFilters };
    if (!value || value.trim() === '') {
      delete nextFilters[column];
    } else {
      nextFilters[column] = value;
    }
    setActiveFilters(nextFilters);
    sessionStorage.setItem('datai_active_filters', JSON.stringify(nextFilters));
    setIsFiltering(true);
    try {
      await loadData(nextFilters);
    } finally {
      setIsFiltering(false);
    }
  };

  const handleClearFilters = async () => {
    setActiveFilters({});
    sessionStorage.removeItem('datai_active_filters');
    setIsFiltering(true);
    try {
      await loadData({});
    } finally {
      setIsFiltering(false);
    }
  };

  // Single application WebSocket for real-time backend & MCP updates
  const { connected: wsConnected } = useDataiWebSocket({
    enabled: isAuthorized,
    onDashboardUpdated: () => loadData(),
    onMcpActivity: (activity) => {
      setMcpActivities((prev) => [activity, ...prev].slice(0, 30));
    },
  });

  const handleReset = async () => {
    try {
      await resetSession();
      setSummary({ has_data: false });
      setCharts(null);
      setActiveFilters({});
      setAvailableFilters([]);
    } catch (err) {
      console.error('Failed to reset session:', err);
    }
  };

  const handleDataLoaded = async () => {
    await loadData();
  };

  const handleToggleAi = () => {
    setIsAiOpen((prev) => {
      const next = !prev;
      sessionStorage.setItem('datai_ai_dock_open', String(next));
      return next;
    });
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

  if (!authChecked) {
    return (
      <div className="min-h-screen w-screen bg-[#F8F7F4] flex items-center justify-center">
        <div className="flex flex-col items-center gap-3">
          <div className="w-8 h-8 border-2 border-blue-600 border-t-transparent rounded-full animate-spin" />
          <p className="text-xs font-medium text-slate-500">Checking session...</p>
        </div>
      </div>
    );
  }

  if (requireLogin && (!authUser || authUser.must_change_password)) {
    return (
      <LoginScreen
        initialUser={authUser}
        onAuthenticated={(user) => setAuthUser(user)}
        onLoggedOut={() => setAuthUser(null)}
      />
    );
  }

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
          onRefreshData={async () => {
            setRefreshNonce((n) => n + 1);
            await loadData();
          }}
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
                        availableFilters={availableFilters}
                        activeFilters={activeFilters}
                        isFiltering={isFiltering}
                        onChangeFilter={handleFilterChange}
                        onClearFilters={handleClearFilters}
                        onRerun={() => loadData()}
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
                        availableFilters={availableFilters}
                        activeFilters={activeFilters}
                        isFiltering={isFiltering}
                        onChangeFilter={handleFilterChange}
                        onClearFilters={handleClearFilters}
                        onRerun={() => loadData()}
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
                <Route path="/scratchpad" element={<ScratchpadView refreshNonce={refreshNonce} />} />
                <Route path="/settings" element={<SettingsView />} />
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
