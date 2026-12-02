import React from 'react';
import { Link } from 'react-router-dom';
import { Database, FileSpreadsheet, LayoutDashboard, Settings, Terminal } from 'lucide-react';

interface NavTabsProps {
  currentPath: string;
  quarantineRows: number;
}

export const NavTabs: React.FC<NavTabsProps> = ({ currentPath, quarantineRows }) => {
  const isActive = (path: string) => {
    if (path === '/dashboard' && (currentPath === '/' || currentPath === '/dashboard')) return true;
    return currentPath === path;
  };

  const tabClass = (active: boolean) =>
    `flex items-center gap-1.5 px-4 py-1.5 rounded-full text-xs font-semibold transition-colors ${
      active ? 'bg-[#2563EB] text-white shadow-xs' : 'text-[#CBD5E1] hover:text-white'
    }`;

  return (
    <nav className="bg-[#1E293B] p-1 rounded-full flex items-center gap-1 shadow-sm shrink-0">
      <Link to="/dashboard" className={tabClass(isActive('/dashboard'))}>
        <LayoutDashboard className="w-3.5 h-3.5" />
        <span>Dashboard</span>
      </Link>

      <Link
        to="/data"
        className={tabClass(isActive('/data') || isActive('/quarantine') || isActive('/schema'))}
      >
        <Database className="w-3.5 h-3.5" />
        <span>Data</span>
        {quarantineRows > 0 && (
          <span className="bg-[#FEF2F2] text-[#DC2626] font-bold text-[10px] px-1.5 py-0.2 rounded-full border border-[#FECACA]">
            {quarantineRows}
          </span>
        )}
      </Link>

      <Link to="/editor" className={tabClass(isActive('/editor'))}>
        <Terminal className="w-3.5 h-3.5" />
        <span>Editor</span>
      </Link>

      <Link to="/scratchpad" className={tabClass(isActive('/scratchpad'))}>
        <FileSpreadsheet className="w-3.5 h-3.5" />
        <span>Scratchpad</span>
      </Link>

      <Link to="/settings" className={tabClass(isActive('/settings'))}>
        <Settings className="w-3.5 h-3.5" />
        <span>Settings</span>
      </Link>
    </nav>
  );
};
