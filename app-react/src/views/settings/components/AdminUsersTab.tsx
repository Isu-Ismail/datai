import React, { useState } from 'react';
import { UserPlus } from 'lucide-react';
import { assignUserToProfile, createAdminUser, updateAdminUser } from '../../../services/api';
import type { AuthUser, ProfileSummary } from '../../../services/api';

interface AdminUsersTabProps {
  currentUser: AuthUser;
  adminUsers: AuthUser[];
  persistentProfiles: ProfileSummary[];
  onReloadUsers: () => Promise<void>;
  onNotice: (type: 'ok' | 'err', text: string) => void;
}

export const AdminUsersTab: React.FC<AdminUsersTabProps> = ({
  currentUser,
  adminUsers,
  persistentProfiles,
  onReloadUsers,
  onNotice,
}) => {
  const [newUsername, setNewUsername] = useState('');
  const [newUserPassword, setNewUserPassword] = useState('');
  const [newUserRole, setNewUserRole] = useState<'user' | 'admin'>('user');
  const [newUserLimit, setNewUserLimit] = useState<string>('3');
  const [assignProfileId, setAssignProfileId] = useState<string>('');
  const [assignUserId, setAssignUserId] = useState<string>('');
  const [assignRole, setAssignRole] = useState<'editor' | 'viewer'>('editor');

  const handleCreateUser = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newUsername.trim() || newUserPassword.length < 6) {
      onNotice('err', 'Username and password (min 6 chars) are required.');
      return;
    }
    const parsedLimit = Number.parseInt(newUserLimit, 10);
    if (Number.isNaN(parsedLimit) || parsedLimit < -1) {
      onNotice('err', 'Profile limit must be -1 (unlimited), 0 (blocked), or >= 1.');
      return;
    }
    try {
      await createAdminUser({
        username: newUsername.trim(),
        password: newUserPassword,
        role: newUserRole,
        profile_limit: parsedLimit,
      });
      setNewUsername('');
      setNewUserPassword('');
      await onReloadUsers();
      onNotice('ok', 'User created.');
    } catch (err) {
      onNotice('err', err instanceof Error ? err.message : 'Failed to create user');
    }
  };

  const handleUpdateUserLimit = async (target: AuthUser, limitVal: number) => {
    try {
      await updateAdminUser(target.id, { profile_limit: limitVal });
      await onReloadUsers();
      onNotice('ok', `Updated profile limit for ${target.username}.`);
    } catch (err) {
      onNotice('err', err instanceof Error ? err.message : 'Failed to update user');
    }
  };

  const handleToggleUserActive = async (target: AuthUser) => {
    try {
      await updateAdminUser(target.id, { is_active: !target.is_active });
      await onReloadUsers();
      onNotice('ok', `${target.username} is now ${!target.is_active ? 'active' : 'disabled'}.`);
    } catch (err) {
      onNotice('err', err instanceof Error ? err.message : 'Failed to update user status');
    }
  };

  const handleAssignUser = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!assignProfileId || !assignUserId) return;
    try {
      await assignUserToProfile({
        profile_id: assignProfileId,
        user_id: Number(assignUserId),
        role: assignRole,
      });
      onNotice('ok', 'User assigned to profile.');
    } catch (err) {
      onNotice('err', err instanceof Error ? err.message : 'Failed to assign user');
    }
  };

  return (
    <div className="space-y-5">
      <form onSubmit={handleCreateUser} className="space-y-3 rounded-xl border border-slate-200 p-4">
        <h4 className="text-sm font-bold text-slate-800">Create User or Admin</h4>
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-4">
          <input
            type="text"
            placeholder="Username"
            value={newUsername}
            onChange={(e) => setNewUsername(e.target.value)}
            className="rounded-lg border border-slate-300 px-3 py-2 text-xs focus:border-blue-500 focus:outline-none"
          />
          <input
            type="password"
            placeholder="Password (min 6)"
            value={newUserPassword}
            onChange={(e) => setNewUserPassword(e.target.value)}
            className="rounded-lg border border-slate-300 px-3 py-2 text-xs focus:border-blue-500 focus:outline-none"
          />
          <select
            value={newUserRole}
            onChange={(e) => setNewUserRole(e.target.value as 'user' | 'admin')}
            className="rounded-lg border border-slate-300 px-3 py-2 text-xs focus:border-blue-500 focus:outline-none"
          >
            <option value="user">User</option>
            <option value="admin">Admin</option>
          </select>
          <input
            type="number"
            min={-1}
            placeholder="Profile limit (-1, 0, N)"
            value={newUserLimit}
            onChange={(e) => setNewUserLimit(e.target.value)}
            className="rounded-lg border border-slate-300 px-3 py-2 text-xs focus:border-blue-500 focus:outline-none"
          />
        </div>
        <div className="flex items-center justify-between text-[11px] text-slate-500">
          <span>Limit: -1 = unlimited, 0 = cannot create profiles, N = max profiles</span>
          <button
            type="submit"
            className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-blue-700"
          >
            <UserPlus className="h-3.5 w-3.5" />
            Add User
          </button>
        </div>
      </form>

      <div className="divide-y divide-slate-100 rounded-xl border border-slate-200">
        {adminUsers.map((u) => (
          <div key={u.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5">
            <div>
              <div className="flex items-center gap-2">
                <span className="text-xs font-bold text-slate-800">{u.username}</span>
                <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-slate-600">
                  {u.role}
                </span>
                {!u.is_active && (
                  <span className="rounded bg-rose-50 px-1.5 py-0.5 text-[10px] font-semibold text-rose-600">
                    Disabled
                  </span>
                )}
              </div>
              <p className="text-[11px] text-slate-400">
                Profile limit:{' '}
                {u.profile_limit === -1 ? 'Unlimited' : u.profile_limit === 0 ? '0 (Blocked)' : u.profile_limit}
              </p>
            </div>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => handleUpdateUserLimit(u, 0)}
                className="rounded border border-slate-200 px-2 py-1 text-[11px] font-semibold text-slate-600 hover:bg-slate-50"
              >
                Set 0
              </button>
              <button
                type="button"
                onClick={() => handleUpdateUserLimit(u, 3)}
                className="rounded border border-slate-200 px-2 py-1 text-[11px] font-semibold text-slate-600 hover:bg-slate-50"
              >
                Set 3
              </button>
              <button
                type="button"
                onClick={() => handleUpdateUserLimit(u, -1)}
                className="rounded border border-slate-200 px-2 py-1 text-[11px] font-semibold text-slate-600 hover:bg-slate-50"
              >
                Unlimited
              </button>
              {u.username !== currentUser.username && (
                <button
                  type="button"
                  onClick={() => handleToggleUserActive(u)}
                  className="rounded border border-rose-200 px-2 py-1 text-[11px] font-semibold text-rose-600 hover:bg-rose-50"
                >
                  {u.is_active ? 'Disable' : 'Enable'}
                </button>
              )}
            </div>
          </div>
        ))}
      </div>

      {persistentProfiles.length > 0 && adminUsers.length > 0 && (
        <form onSubmit={handleAssignUser} className="space-y-3 rounded-xl border border-slate-200 p-4">
          <h4 className="text-sm font-bold text-slate-800">Assign User to Profile</h4>
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
            <select
              value={assignProfileId}
              onChange={(e) => setAssignProfileId(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-xs focus:border-blue-500 focus:outline-none"
            >
              <option value="">Select Profile...</option>
              {persistentProfiles.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
            <select
              value={assignUserId}
              onChange={(e) => setAssignUserId(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-xs focus:border-blue-500 focus:outline-none"
            >
              <option value="">Select User...</option>
              {adminUsers.map((u) => (
                <option key={u.id} value={String(u.id)}>
                  {u.username}
                </option>
              ))}
            </select>
            <select
              value={assignRole}
              onChange={(e) => setAssignRole(e.target.value as 'editor' | 'viewer')}
              className="rounded-lg border border-slate-300 px-3 py-2 text-xs focus:border-blue-500 focus:outline-none"
            >
              <option value="editor">Editor (Read & Edit)</option>
              <option value="viewer">Viewer (Read-Only)</option>
            </select>
          </div>
          <div className="flex justify-end">
            <button
              type="submit"
              disabled={!assignProfileId || !assignUserId}
              className="rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
            >
              Assign Access
            </button>
          </div>
        </form>
      )}
    </div>
  );
};
