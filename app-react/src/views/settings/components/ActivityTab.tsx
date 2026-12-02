import React from 'react';
import { RefreshCw } from 'lucide-react';
import type { ActivityLogItem, AuthUser } from '../../../services/api';

interface ActivityTabProps {
  user: AuthUser;
  activities: ActivityLogItem[];
  adminUsers: AuthUser[];
  activityUserFilter: string;
  activityLoading: boolean;
  onFilterChange: (userId: string) => void;
  onRefresh: () => void;
}

export const ActivityTab: React.FC<ActivityTabProps> = ({
  user,
  activities,
  adminUsers,
  activityUserFilter,
  activityLoading,
  onFilterChange,
  onRefresh,
}) => {
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-sm font-bold text-slate-900">MCP Call Activity</h3>
          <p className="text-[11px] text-slate-500">
            All MCP calls are recorded in real time; a daily cleanup job retains the latest 500 activities per user.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {user.role === 'admin' && adminUsers.length > 0 && (
            <select
              value={activityUserFilter}
              onChange={(e) => onFilterChange(e.target.value)}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs focus:border-blue-500 focus:outline-none"
            >
              <option value="">All Users</option>
              {adminUsers.map((u) => (
                <option key={u.id} value={String(u.id)}>
                  {u.username}
                </option>
              ))}
            </select>
          )}
          <button
            type="button"
            onClick={onRefresh}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
        </div>
      </div>

      {activityLoading ? (
        <div className="py-8 text-center text-xs text-slate-500">Loading activity...</div>
      ) : activities.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-200 py-8 text-center text-xs text-slate-400">
          No MCP calls recorded yet.
        </div>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-slate-200">
          <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
            <thead className="bg-slate-50 text-[11px] font-bold uppercase text-slate-500">
              <tr>
                <th className="px-3 py-2.5">Time (UTC)</th>
                <th className="px-3 py-2.5">User</th>
                <th className="px-3 py-2.5">Method / Tool</th>
                <th className="px-3 py-2.5">Profile</th>
                <th className="px-3 py-2.5">Token</th>
                <th className="px-3 py-2.5">Status</th>
                <th className="px-3 py-2.5 text-right">Latency</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {activities.map((a) => (
                <tr key={a.id} className="hover:bg-slate-50/70">
                  <td className="whitespace-nowrap px-3 py-2 font-mono text-[11px] text-slate-500">
                    {a.created_at.replace('T', ' ').slice(0, 19)}
                  </td>
                  <td className="px-3 py-2 font-semibold text-slate-800">{a.username}</td>
                  <td className="px-3 py-2">
                    <span className="font-mono text-[11px] text-slate-900">
                      {a.tool_name || a.method}
                    </span>
                  </td>
                  <td className="px-3 py-2 text-slate-600">{a.profile_id}</td>
                  <td className="px-3 py-2 text-slate-500">{a.token_label || '-'}</td>
                  <td className="px-3 py-2">
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                        a.status === 'ok'
                          ? 'bg-emerald-50 text-emerald-700'
                          : 'bg-rose-50 text-rose-700'
                      }`}
                    >
                      {a.status}
                    </span>
                  </td>
                  <td className="px-3 py-2 text-right font-mono text-[11px] text-slate-500">
                    {a.duration_ms} ms
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
