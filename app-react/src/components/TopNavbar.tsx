import React from 'react';
import { Link, useLocation } from 'react-router-dom';
import {
  LayoutDashboard,
  Database,
  Terminal,
  Download,
  RotateCcw,
} from 'lucide-react';
import { getExportUrl } from '../services/api';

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
        {/* Left: Brand Pill & File Badge */}
        <div className="flex items-center gap-3 shrink-0">
          <div className="bg-[#0F172A] text-white rounded-full px-3.5 py-1.5 flex items-center gap-2 shadow-sm">
            <span className="font-extrabold text-[15px] tracking-tight text-white flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded-full bg-gradient-to-tr from-[#00D2FF] to-[#3A7BD5] inline-block animate-pulse"></span>
              datai
            </span>
            <span className="bg-[#1E293B] text-[#94A3B8] font-semibold text-[10px] px-1.5 py-0.5 rounded-full">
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

        {/* Right: Unified Feeder + Export Pill */}
        <div className="flex items-center gap-3 shrink-0">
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
