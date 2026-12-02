import React, { useState } from 'react';
import { changePassword } from '../../../services/api';
import type { AuthUser } from '../../../services/api';

interface AccountTabProps {
  onUserUpdated: (user: AuthUser) => void;
  onNotice: (type: 'ok' | 'err', text: string) => void;
}

export const AccountTab: React.FC<AccountTabProps> = ({ onUserUpdated, onNotice }) => {
  const [oldPassword, setOldPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [pwSaving, setPwSaving] = useState(false);

  const handlePasswordChange = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!oldPassword || newPassword.length < 6) {
      onNotice('err', 'New password must be at least 6 characters.');
      return;
    }
    setPwSaving(true);
    try {
      const res = await changePassword(oldPassword, newPassword);
      onUserUpdated(res.user);
      setOldPassword('');
      setNewPassword('');
      onNotice('ok', 'Password updated successfully.');
    } catch (err) {
      onNotice('err', err instanceof Error ? err.message : 'Password update failed');
    } finally {
      setPwSaving(false);
    }
  };

  return (
    <form onSubmit={handlePasswordChange} className="max-w-xl space-y-4">
      <h2 className="text-sm font-bold text-slate-900">Change Password</h2>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div>
          <label className="mb-1 block text-xs font-semibold text-slate-600">Current Password</label>
          <input
            type="password"
            value={oldPassword}
            onChange={(e) => setOldPassword(e.target.value)}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
          />
        </div>
        <div>
          <label className="mb-1 block text-xs font-semibold text-slate-600">New Password (min 6 chars)</label>
          <input
            type="password"
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
          />
        </div>
      </div>
      <button
        type="submit"
        disabled={pwSaving || !oldPassword || newPassword.length < 6}
        className="rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
      >
        {pwSaving ? 'Updating...' : 'Update Password'}
      </button>
    </form>
  );
};
