import React, { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  Archive,
  KeyRound,
  LogIn,
  LogOut,
  Shield,
  Sparkles,
  UserCheck,
  Users,
} from 'lucide-react';
import {
  getAuthStatus,
  getProfileMeta,
  listActivityLogs,
  listAdminUsers,
  listApiTokens,
  listMyAiKeys,
  listProfiles,
  logout,
} from '../../services/api';
import type {
  ActivityLogItem,
  ApiTokenItem,
  AuthUser,
  ProfileMetaResponse,
  ProfileSummary,
  UserAiKeyItem,
} from '../../services/api';
import { LoginModal } from '../../components/LoginModal';
import { AccountTab } from './components/AccountTab';
import { AiKeysTab } from './components/AiKeysTab';
import { TokensTab } from './components/TokensTab';
import { ActivityTab } from './components/ActivityTab';
import { ProfileSharingTab } from './components/ProfileSharingTab';
import { AdminUsersTab } from './components/AdminUsersTab';
import { BackupTab } from './components/BackupTab';

type SettingsTab = 'account' | 'ai_keys' | 'tokens' | 'activity' | 'sharing' | 'admin' | 'backup';

export const SettingsView: React.FC = () => {
  const [authEnabled, setAuthEnabled] = useState(true);
  const [user, setUser] = useState<AuthUser | null>(null);
  const [loadingAuth, setLoadingAuth] = useState(true);
  const [showLoginModal, setShowLoginModal] = useState(false);

  const [profiles, setProfiles] = useState<ProfileSummary[]>([]);
  const [activeProfileId, setActiveProfileId] = useState<string>('memory');
  const [activeTab, setActiveTab] = useState<SettingsTab>('account');
  const [notice, setNotice] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  const [tokens, setTokens] = useState<ApiTokenItem[]>([]);
  const [aiKeys, setAiKeys] = useState<UserAiKeyItem[]>([]);
  const [activities, setActivities] = useState<ActivityLogItem[]>([]);
  const [activityUserFilter, setActivityUserFilter] = useState<string>('');
  const [activityLoading, setActivityLoading] = useState(false);
  const [profileMeta, setProfileMeta] = useState<ProfileMetaResponse | null>(null);
  const [metaLoading, setMetaLoading] = useState(false);
  const [adminUsers, setAdminUsers] = useState<AuthUser[]>([]);

  const flash = useCallback((type: 'ok' | 'err', text: string) => setNotice({ type, text }), []);

  const bootstrap = useCallback(async () => {
    setLoadingAuth(true);
    try {
      const [auth, profs] = await Promise.all([getAuthStatus(), listProfiles()]);
      setAuthEnabled(Boolean(auth.auth_enabled));
      setUser(auth.user);
      setProfiles(profs.profiles || []);
      setActiveProfileId(profs.active_profile || 'memory');
      if (auth.user?.must_change_password) setActiveTab('account');
      if (auth.user?.role === 'admin') {
        const uRes = await listAdminUsers().catch(() => ({ users: [] }));
        setAdminUsers(uRes.users);
      }
    } catch {
      // ignore
    } finally {
      setLoadingAuth(false);
    }
  }, []);

  useEffect(() => {
    bootstrap();
  }, [bootstrap]);

  const loadTokens = useCallback(async () => {
    if (!user) return;
    try {
      const res = await listApiTokens();
      setTokens(res.tokens);
    } catch (err) {
      flash('err', err instanceof Error ? err.message : 'Failed to load tokens');
    }
  }, [user, flash]);

  const loadAiKeys = useCallback(async () => {
    if (!user) return;
    try {
      const res = await listMyAiKeys();
      setAiKeys(res.keys);
    } catch (err) {
      flash('err', err instanceof Error ? err.message : 'Failed to load AI keys');
    }
  }, [user, flash]);

  const loadActivities = useCallback(async () => {
    if (!user) return;
    setActivityLoading(true);
    try {
      const uid = user.role === 'admin' && activityUserFilter ? Number(activityUserFilter) : undefined;
      const res = await listActivityLogs({ user_id: uid, limit: 200 });
      setActivities(res.activities);
    } catch (err) {
      flash('err', err instanceof Error ? err.message : 'Failed to load activity');
    } finally {
      setActivityLoading(false);
    }
  }, [user, activityUserFilter, flash]);

  const loadProfileMeta = useCallback(async () => {
    if (!user || !activeProfileId || activeProfileId === 'memory') {
      setProfileMeta(null);
      return;
    }
    setMetaLoading(true);
    try {
      setProfileMeta(await getProfileMeta(activeProfileId));
    } catch {
      setProfileMeta(null);
    } finally {
      setMetaLoading(false);
    }
  }, [user, activeProfileId]);

  const loadAdminUsers = useCallback(async () => {
    if (!user || user.role !== 'admin') return;
    try {
      const res = await listAdminUsers();
      setAdminUsers(res.users);
    } catch (err) {
      flash('err', err instanceof Error ? err.message : 'Failed to load users');
    }
  }, [user, flash]);

  useEffect(() => {
    if (!user) return;
    setNotice(null);
    if (activeTab === 'ai_keys') loadAiKeys();
    if (activeTab === 'tokens') {
      loadTokens();
      if (user.role === 'admin') loadAdminUsers();
    }
    if (activeTab === 'activity') {
      loadActivities();
      if (user.role === 'admin') loadAdminUsers();
    }
    if (activeTab === 'sharing') loadProfileMeta();
    if (activeTab === 'admin') loadAdminUsers();
  }, [user, activeTab, loadAiKeys, loadTokens, loadActivities, loadProfileMeta, loadAdminUsers]);

  const handleLogout = async () => {
    await logout();
    sessionStorage.setItem('datai_active_profile', 'memory');
    window.location.href = '#/';
    window.location.reload();
  };

  if (loadingAuth) {
    return <div className="flex h-full items-center justify-center text-sm text-slate-500">Loading settings...</div>;
  }

  if (authEnabled && !user) {
    return (
      <div className="mx-auto flex h-full max-w-xl flex-col items-center justify-center p-6 text-center">
        <div className="space-y-4 rounded-2xl border border-slate-200 bg-white p-8 shadow-sm">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-blue-50 text-blue-600">
            <Shield className="h-6 w-6" />
          </div>
          <h2 className="text-lg font-bold text-slate-900">Sign In Required</h2>
          <p className="text-xs leading-relaxed text-slate-500">
            Sign in to view your account settings, assigned MCP Bearer tokens, MCP call activity, and shared company profiles.
          </p>
          <button
            type="button"
            onClick={() => setShowLoginModal(true)}
            className="inline-flex cursor-pointer items-center gap-2 rounded-xl bg-blue-600 px-5 py-2.5 text-xs font-semibold text-white hover:bg-blue-700"
          >
            <LogIn className="h-4 w-4" />
            Sign In
          </button>
        </div>
        <LoginModal
          isOpen={showLoginModal}
          onClose={() => setShowLoginModal(false)}
          onSuccess={() => {
            setShowLoginModal(false);
            window.location.reload();
          }}
        />
      </div>
    );
  }

  if (!user) {
    return (
      <div className="mx-auto max-w-3xl p-6">
        <div className="rounded-2xl border border-slate-200 bg-white p-6 text-sm text-slate-600">
          Authentication is currently disabled (`DATAI_AUTH_ENABLED=false`). Enable authentication in `.env` to manage users, MCP tokens, and activity logs.
        </div>
      </div>
    );
  }

  const persistentProfiles = profiles.filter((p) => !p.is_memory);

  return (
    <div className="h-full overflow-y-auto p-6">
      <div className="mx-auto max-w-5xl space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
          <div className="flex items-center gap-3.5">
            <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-slate-900 text-sm font-bold uppercase text-white">
              {user.username.slice(0, 2)}
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-lg font-bold text-slate-900">{user.username}</h1>
                <span className="rounded-full bg-blue-50 px-2.5 py-0.5 text-[11px] font-bold uppercase text-blue-700">
                  {user.role}
                </span>
                <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-semibold text-slate-600">
                  {user.profile_limit === -1
                    ? 'Unlimited Profiles'
                    : user.profile_limit === 0
                    ? 'Profiles Blocked (0)'
                    : `Profile Limit: ${user.profile_limit}`}
                </span>
              </div>
              <p className="text-xs text-slate-500">Workspace Settings, MCP Tokens, Activity Audit & Data Backups</p>
            </div>
          </div>

          <button
            type="button"
            onClick={handleLogout}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-rose-200 bg-white px-3.5 py-2 text-xs font-semibold text-rose-600 hover:bg-rose-50"
          >
            <LogOut className="h-3.5 w-3.5" />
            Log Out
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-1.5 rounded-2xl border border-slate-200 bg-white p-1.5 shadow-xs">
          {[
            { id: 'account' as SettingsTab, label: 'Account', icon: Shield },
            { id: 'ai_keys' as SettingsTab, label: 'AI Keys', icon: Sparkles },
            { id: 'tokens' as SettingsTab, label: 'API Keys & MCP', icon: KeyRound },
            { id: 'activity' as SettingsTab, label: 'MCP Activity', icon: Activity },
            { id: 'sharing' as SettingsTab, label: 'Profile Sharing', icon: Users },
            ...(user.role === 'admin'
              ? [
                  { id: 'admin' as SettingsTab, label: 'Users & Limits', icon: UserCheck },
                  { id: 'backup' as SettingsTab, label: 'Backup', icon: Archive },
                ]
              : []),
          ].map((tab) => {
            const Icon = tab.icon;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveTab(tab.id)}
                className={`inline-flex cursor-pointer items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
                  activeTab === tab.id ? 'bg-slate-900 text-white shadow-xs' : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {tab.label}
              </button>
            );
          })}
        </div>

        {user.must_change_password && (
          <div className="flex items-center gap-2.5 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs font-medium text-amber-800">
            <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600" />
            <span>You are using the initial password. Please update your password below for security.</span>
          </div>
        )}

        {notice && (
          <div
            className={`rounded-xl border px-4 py-3 text-xs font-medium ${
              notice.type === 'ok' ? 'border-emerald-200 bg-emerald-50 text-emerald-800' : 'border-rose-200 bg-rose-50 text-rose-700'
            }`}
          >
            {notice.text}
          </div>
        )}

        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
          {activeTab === 'account' && <AccountTab onUserUpdated={setUser} onNotice={flash} />}
          {activeTab === 'ai_keys' && (
            <AiKeysTab aiKeys={aiKeys} onReloadKeys={loadAiKeys} onNotice={flash} />
          )}
          {activeTab === 'tokens' && (
            <TokensTab
              user={user}
              tokens={tokens}
              adminUsers={adminUsers}
              persistentProfiles={persistentProfiles}
              onReloadTokens={loadTokens}
              onNotice={flash}
            />
          )}
          {activeTab === 'activity' && (
            <ActivityTab
              user={user}
              activities={activities}
              adminUsers={adminUsers}
              activityUserFilter={activityUserFilter}
              activityLoading={activityLoading}
              onFilterChange={setActivityUserFilter}
              onRefresh={loadActivities}
            />
          )}
          {activeTab === 'sharing' && (
            <ProfileSharingTab
              activeProfileId={activeProfileId}
              profileMeta={profileMeta}
              metaLoading={metaLoading}
              onReloadMeta={loadProfileMeta}
              onNotice={flash}
            />
          )}
          {activeTab === 'admin' && user.role === 'admin' && (
            <AdminUsersTab
              currentUser={user}
              adminUsers={adminUsers}
              persistentProfiles={persistentProfiles}
              onReloadUsers={loadAdminUsers}
              onNotice={flash}
            />
          )}
          {activeTab === 'backup' && user.role === 'admin' && <BackupTab onNotice={flash} />}
        </div>
      </div>
    </div>
  );
};
