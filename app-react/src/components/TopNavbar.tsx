import React, { useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import {
  LayoutDashboard,
  Database,
  Terminal,
  Download,
  RotateCcw,
  Shield,
  ShieldCheck,
} from 'lucide-react';
import { getExportUrl, getAirlockStatus, toggleAirlock } from '../services/api';

interface TopNavbarProps {
  fileName?: string | null;
  totalRows?: number;
  tableCount?: number;
  quarantineRows?: number;
  hasData?: boolean;
  isAiOpen?: boolean;
  onToggleAi?: () => void;
  onReset?: () => void;
}

export const TopNavbar: React.FC<TopNavbarProps> = ({
  fileName,
  totalRows = 0,
  tableCount = 1,
  quarantineRows = 0,
  hasData = false,
  onReset,
}) => {
  const location = useLocation();
  const currentPath = location.pathname;
  const [airlockOn, setAirlockOn] = useState(false);

  useEffect(() => {
    getAirlockStatus()
      .then((s) => setAirlockOn(Boolean(s.enabled)))
      .catch(() => {});
  }, [hasData]);

  const handleToggleAirlock = async () => {
    try {
      const next = await toggleAirlock(!airlockOn);
      setAirlockOn(Boolean(next.enabled));
    } catch {
      // ignore if backend not ready
    }
  };

  const isActive = (path: string) => {
    if (path === '/dashboard' && (currentPath === '/' || currentPath === '/dashboard')) return true;
    return currentPath === path;
  };

  const dotColor = hasData ? 'bg-[#3B82F6]' : 'bg-[#94A3B8]';
  const fileText = hasData
    ? `Data: ${tableCount} · ${totalRows.toLocaleString()} rows${tableCount === 1 && fileName ? ` (${fileName})` : ''}`
    : 'No spreadsheet loaded';

  return (
    <header className="shrink-0 bg-[#F8F7F4]/95 backdrop-blur-sm border-b border-[#E2E8F0] px-6 py-2.5 transition-all z-20">
      <div className="max-w-[1780px] mx-auto flex items-center justify-between gap-4">
        {/* Left: Brand Logo & File Badge */}
        <div className="flex items-center gap-3 shrink-0">
          <div className="flex items-center gap-2">
            <img src="/datai-icon.svg" alt="datai" className="w-7 h-7 shrink-0" />
            <span className="font-extrabold text-[19px] tracking-tight text-[#0F172A] leading-none">
              datai
            </span>
            <span className="bg-[#E2E8F0] text-[#475569] font-semibold text-[10px] px-2 py-0.5 rounded-full">
              v1.4
            </span>
          </div>

          <div className="bg-white border border-[#E2E8F0] rounded-full px-3.5 py-1.5 flex items-center gap-2 text-xs font-medium text-[#475569] shadow-xs">
            <span className={`w-1.5 h-1.5 rounded-full ${dotColor}`}></span>
            <span className="truncate max-w-[280px]">{fileText}</span>
          </div>
        </div>

        {/* Center: Dark Segmented Tabs matching dahsboard.png */}
        <nav className="bg-[#1E293B] p-1 rounded-full flex items-center gap-1 shadow-sm shrink-0">
          <Link
            to="/dashboard"
            className={`flex items-center gap-1.5 px-4 py-1.5 rounded-full text-xs font-semibold transition-colors ${
              isActive('/dashboard')
                ? 'bg-[#2563EB] text-white shadow-xs'
                : 'text-[#CBD5E1] hover:text-white'
            }`}
          >
            <LayoutDashboard className="w-3.5 h-3.5" />
            <span>Dashboard</span>
          </Link>

          <Link
            to="/data"
            className={`flex items-center gap-1.5 px-4 py-1.5 rounded-full text-xs font-semibold transition-colors ${
              isActive('/data') || isActive('/quarantine') || isActive('/schema')
                ? 'bg-[#2563EB] text-white shadow-xs'
                : 'text-[#CBD5E1] hover:text-white'
            }`}
          >
            <Database className="w-3.5 h-3.5" />
            <span>Data</span>
            {quarantineRows > 0 && (
              <span className="bg-[#FEF2F2] text-[#DC2626] font-bold text-[10px] px-1.5 py-0.2 rounded-full border border-[#FECACA]">
                {quarantineRows}
              </span>
            )}
          </Link>

          <Link
            to="/editor"
            className={`flex items-center gap-1.5 px-4 py-1.5 rounded-full text-xs font-semibold transition-colors ${
              isActive('/editor')
                ? 'bg-[#2563EB] text-white shadow-xs'
                : 'text-[#CBD5E1] hover:text-white'
            }`}
          >
            <Terminal className="w-3.5 h-3.5" />
            <span>Editor</span>
          </Link>
        </nav>

        {/* Right: Airlock Toggle + Unified Feeder + Export Pill */}
        <div className="flex items-center gap-2.5 shrink-0">
          {hasData && (
            <button
              type="button"
              onClick={handleToggleAirlock}
              title="Privacy Airlock: Mask PII for AI & MCP agents while keeping local charts real"
              className={`rounded-full px-3 py-1.5 flex items-center gap-1.5 text-xs font-semibold border transition-colors cursor-pointer shadow-xs ${
                airlockOn
                  ? 'bg-emerald-600 text-white border-emerald-700 hover:bg-emerald-700'
                  : 'bg-white text-[#475569] border-[#E2E8F0] hover:bg-slate-50'
              }`}
            >
              {airlockOn ? <ShieldCheck className="w-3.5 h-3.5" /> : <Shield className="w-3.5 h-3.5" />}
              <span>{airlockOn ? 'Airlock: ON' : 'Airlock: OFF'}</span>
            </button>
          )}
          <div className="bg-white border border-[#E2E8F0] rounded-full p-1 pl-3.5 flex items-center gap-2.5 shadow-xs">
            <span className="text-[#64748B] text-xs font-medium">50-row feeder</span>

            {hasData ? (
              <a
                href={getExportUrl()}
                download
                className="bg-[#2563EB] hover:bg-[#1D4ED8] text-white text-xs font-semibold px-3.5 py-1.5 rounded-full flex items-center gap-1.5 transition-colors shadow-2xs"
              >
                <Download className="w-3.5 h-3.5" />
                <span>Export CSV</span>
              </a>
            ) : (
              <button
                onClick={onReset}
                title="Reset state"
                className="bg-slate-100 hover:bg-slate-200 text-[#475569] text-xs font-semibold px-3 py-1.5 rounded-full flex items-center gap-1 transition-colors cursor-pointer"
              >
                <RotateCcw className="w-3.5 h-3.5" />
                <span>Reset</span>
              </button>
            )}
          </div>
        </div>
      </div>
    </header>
  );
};
