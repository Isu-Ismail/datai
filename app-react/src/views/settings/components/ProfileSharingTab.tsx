import React, { useState } from 'react';
import { Check, Copy, RefreshCw } from 'lucide-react';
import { regenerateProfileInvite, updateProfileMemberRole } from '../../../services/api';
import type { ProfileMetaResponse } from '../../../services/api';

interface ProfileSharingTabProps {
  activeProfileId: string;
  profileMeta: ProfileMetaResponse | null;
  metaLoading: boolean;
  onReloadMeta: () => Promise<void>;
  onNotice: (type: 'ok' | 'err', text: string) => void;
}

export const ProfileSharingTab: React.FC<ProfileSharingTabProps> = ({
  activeProfileId,
  profileMeta,
  metaLoading,
  onReloadMeta,
  onNotice,
}) => {
  const [copied, setCopied] = useState(false);
  const [inviteRole, setInviteRole] = useState<'viewer' | 'editor'>(
    profileMeta?.invite_role || 'viewer'
  );

  if (activeProfileId === 'memory') {
    return (
      <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50 p-6 text-center text-xs text-slate-500">
        Switch to a persistent profile to view its metadata, members, and shareable invite code.
      </div>
    );
  }

  if (metaLoading) {
    return <div className="py-8 text-center text-xs text-slate-500">Loading profile metadata...</div>;
  }

  if (!profileMeta) {
    return (
      <div className="rounded-xl border border-slate-200 p-4 text-xs text-slate-500">
        Metadata unavailable for this profile.
      </div>
    );
  }

  const canManage = profileMeta.my_role === 'admin' || profileMeta.my_role === 'owner';

  const handleCopyInvite = () => {
    navigator.clipboard?.writeText(profileMeta.invite_code);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const handleRegenerateInvite = async () => {
    try {
      await regenerateProfileInvite(activeProfileId, inviteRole);
      await onReloadMeta();
      onNotice('ok', `Invite code updated (${inviteRole} access).`);
    } catch (err) {
      onNotice('err', err instanceof Error ? err.message : 'Failed to regenerate invite code');
    }
  };

  const handleMemberRoleChange = async (userId: number, role: 'viewer' | 'editor') => {
    try {
      await updateProfileMemberRole(activeProfileId, userId, role);
      await onReloadMeta();
      onNotice('ok', `Updated member access to ${role}.`);
    } catch (err) {
      onNotice('err', err instanceof Error ? err.message : 'Failed to update member role');
    }
  };

  return (
    <div className="space-y-4">
      <div className="space-y-3 rounded-xl border border-slate-200 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h4 className="text-sm font-bold text-slate-900">{profileMeta.name}</h4>
            <p className="text-[11px] text-slate-500">
              Created by <span className="font-semibold text-slate-700">{profileMeta.created_by}</span> ·{' '}
              {profileMeta.tables_count} tables · {profileMeta.dashboards_count} dashboards · Your role:{' '}
              <span className="font-semibold uppercase text-blue-700">{profileMeta.my_role || 'viewer'}</span>
            </p>
          </div>
        </div>

        {canManage && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-blue-200 bg-blue-50 px-3 py-2.5">
            <div>
              <span className="block text-[10px] font-bold uppercase tracking-wider text-blue-700">
                Profile Invite Code ({profileMeta.invite_role === 'viewer' ? 'Read-Only Viewer' : 'Read & Edit'})
              </span>
              <code className="font-mono text-sm font-bold text-blue-950">{profileMeta.invite_code}</code>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <select
                value={inviteRole}
                onChange={(e) => setInviteRole(e.target.value as 'viewer' | 'editor')}
                className="rounded-lg border border-blue-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 focus:outline-none"
              >
                <option value="viewer">Invite as Viewer (Read-Only)</option>
                <option value="editor">Invite as Editor (Read & Edit)</option>
              </select>
              <button
                type="button"
                onClick={handleCopyInvite}
                className="inline-flex items-center gap-1 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-700"
              >
                {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                {copied ? 'Copied' : 'Copy Code'}
              </button>
              <button
                type="button"
                onClick={handleRegenerateInvite}
                className="inline-flex items-center gap-1 rounded-lg border border-blue-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-blue-700 hover:bg-blue-100"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                Apply / Rotate
              </button>
            </div>
          </div>
        )}
      </div>

      <div className="space-y-2 rounded-xl border border-slate-200 p-4">
        <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500">Members with Access</h4>
        <div className="divide-y divide-slate-100">
          {profileMeta.members.map((m) => (
            <div key={m.user_id} className="flex items-center justify-between py-2 text-xs">
              <span className="font-semibold text-slate-800">{m.username}</span>
              {canManage && m.role !== 'owner' ? (
                <select
                  value={m.role === 'viewer' ? 'viewer' : 'editor'}
                  onChange={(e) => handleMemberRoleChange(m.user_id, e.target.value as 'viewer' | 'editor')}
                  className="rounded-lg border border-slate-200 bg-white px-2 py-1 text-[11px] font-semibold text-slate-700 focus:outline-none"
                >
                  <option value="viewer">Viewer (Read-Only)</option>
                  <option value="editor">Editor (Read & Edit)</option>
                </select>
              ) : (
                <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-semibold uppercase text-slate-600">
                  {m.role}
                </span>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
