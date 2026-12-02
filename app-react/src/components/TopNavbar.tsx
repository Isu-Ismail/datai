import React, { useEffect, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import {
  FolderKanban,
  LogIn,
  Plus,
  RefreshCw,
  Shield,
  ShieldCheck,
  Ticket,
  Trash2,
  User,
} from 'lucide-react';
import {
  activateProfile,
  createProfile,
  deleteProfile,
  getAirlockStatus,
  getAuthStatus,
  joinProfileByInvite,
  listProfiles,
  toggleAirlock,
} from '../services/api';
import type { AuthUser, ProfileSummary } from '../services/api';
import { LoginModal } from './LoginModal';
import { NavTabs } from './navbar/NavTabs';
import { ProfileModals } from './navbar/ProfileModals';

interface TopNavbarProps {
  fileName?: string | null;
  totalRows?: number;
  tableCount?: number;
  quarantineRows?: number;
  hasData?: boolean;
  isAiOpen?: boolean;
  onToggleAi?: () => void;
  onReset?: () => void;
  onRefreshData?: () => Promise<void> | void;
}

const DEFAULT_PROFILES: ProfileSummary[] = [
  {
    id: 'memory',
    name: 'In-Memory (Temporary)',
    is_memory: true,
    is_active: true,
    tables_count: 0,
    dashboards_count: 0,
  },
];

export const TopNavbar: React.FC<TopNavbarProps> = ({
  fileName,
  totalRows = 0,
  tableCount = 1,
  quarantineRows = 0,
  hasData = false,
  onRefreshData,
}) => {
  const location = useLocation();
  const navigate = useNavigate();
  const [airlockOn, setAirlockOn] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [profiles, setProfiles] = useState<ProfileSummary[]>(DEFAULT_PROFILES);
  const [activeProfile, setActiveProfile] = useState<string>(
    () => sessionStorage.getItem('datai_active_profile') || 'memory'
  );
  const [showProfileModal, setShowProfileModal] = useState(false);
  const [showDeleteModal, setShowDeleteModal] = useState(false);
  const [deletingProfile, setDeletingProfile] = useState(false);
  const [switchingMessage, setSwitchingMessage] = useState<string | null>(null);
  const [newProfileName, setNewProfileName] = useState('');
  const [profileError, setProfileError] = useState<string | null>(null);
  const [authEnabled, setAuthEnabled] = useState(true);
  const [currentUser, setCurrentUser] = useState<AuthUser | null>(null);
  const [showLoginModal, setShowLoginModal] = useState(false);
  const [showJoinModal, setShowJoinModal] = useState(false);
  const [inviteCodeInput, setInviteCodeInput] = useState('');
  const [joinError, setJoinError] = useState<string | null>(null);
  const [joiningProfile, setJoiningProfile] = useState(false);

  const refreshAuthAndProfiles = async () => {
    try {
      const auth = await getAuthStatus();
      setAuthEnabled(Boolean(auth.auth_enabled));
      setCurrentUser(auth.user);
    } catch {
      // ignore if backend not ready
    }
    listProfiles()
      .then(async (p) => {
        if (p.profiles && p.profiles.length > 0) setProfiles(p.profiles);
        const saved = sessionStorage.getItem('datai_active_profile');
        if (saved && saved !== p.active_profile && p.profiles?.some((x) => x.id === saved)) {
          try {
            const sw = await activateProfile(saved);
            setProfiles(sw.profiles);
            setActiveProfile(sw.active_profile);
            window.location.reload();
            return;
          } catch {
            // fallback to backend active profile
          }
        }
        const resolved = p.active_profile || 'memory';
        setActiveProfile(resolved);
        sessionStorage.setItem('datai_active_profile', resolved);
      })
      .catch(() => {});
  };

  useEffect(() => {
    getAirlockStatus().then((s) => setAirlockOn(Boolean(s.enabled))).catch(() => {});
    refreshAuthAndProfiles();
  }, [hasData]);

  const clearProfileSessionKeys = () => {
    sessionStorage.removeItem('datai_data_selected_table');
    sessionStorage.removeItem('datai_visual_table');
    sessionStorage.removeItem('datai_active_filters');
    sessionStorage.removeItem('datai_visual_search');
    sessionStorage.removeItem('datai_visual_page');
    sessionStorage.removeItem('datai_ai_session_id');
    sessionStorage.removeItem('datai_ai_messages');
  };

  const handleProfileChange = async (profileId: string) => {
    const targetName = profiles.find((p) => p.id === profileId)?.name || profileId;
    try {
      setSwitchingMessage(`Switching to "${targetName}"...`);
      clearProfileSessionKeys();
      sessionStorage.setItem('datai_active_profile', profileId);
      const res = await activateProfile(profileId);
      setProfiles(res.profiles);
      setActiveProfile(res.active_profile);
      window.location.reload();
    } catch {
      setSwitchingMessage(null);
    }
  };

  const handleCreateProfile = async () => {
    if (!newProfileName.trim()) return;
    try {
      setProfileError(null);
      setSwitchingMessage(`Creating profile "${newProfileName.trim()}"...`);
      clearProfileSessionKeys();
      const res = await createProfile(newProfileName.trim());
      sessionStorage.setItem('datai_active_profile', res.active_profile);
      setProfiles(res.profiles);
      setActiveProfile(res.active_profile);
      setShowProfileModal(false);
      setNewProfileName('');
      window.location.reload();
    } catch (err) {
      setSwitchingMessage(null);
      setProfileError(err instanceof Error ? err.message : 'Failed to create profile');
    }
  };

  const handleDeleteActiveProfile = async () => {
    if (activeProfile === 'memory') return;
    try {
      setDeletingProfile(true);
      setSwitchingMessage(`Deleting profile "${activeProfile}"...`);
      clearProfileSessionKeys();
      await deleteProfile(activeProfile);
      sessionStorage.setItem('datai_active_profile', 'memory');
      setShowDeleteModal(false);
      window.location.reload();
    } catch (err) {
      setSwitchingMessage(null);
      setProfileError(err instanceof Error ? err.message : 'Failed to delete profile');
    } finally {
      setDeletingProfile(false);
    }
  };

  const handleToggleAirlock = async () => {
    try {
      const next = await toggleAirlock(!airlockOn);
      setAirlockOn(Boolean(next.enabled));
    } catch {
      // ignore
    }
  };

  const handleJoinProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!inviteCodeInput.trim()) return;
    setJoiningProfile(true);
    setJoinError(null);
    try {
      setSwitchingMessage('Joining shared profile...');
      clearProfileSessionKeys();
      const res = await joinProfileByInvite(inviteCodeInput.trim());
      sessionStorage.setItem('datai_active_profile', res.active_profile);
      setProfiles(res.profiles);
      setActiveProfile(res.active_profile);
      setShowJoinModal(false);
      setInviteCodeInput('');
      window.location.reload();
    } catch (err) {
      setSwitchingMessage(null);
      setJoinError(err instanceof Error ? err.message : 'Failed to join profile');
    } finally {
      setJoiningProfile(false);
    }
  };

  const handleInPlaceRefresh = async () => {
    if (refreshing || !onRefreshData) return;
    setRefreshing(true);
    try {
      await onRefreshData();
      getAirlockStatus().then((s) => setAirlockOn(Boolean(s.enabled))).catch(() => {});
    } finally {
      setRefreshing(false);
    }
  };

  const canCreateProfile = !authEnabled || (currentUser !== null && currentUser.profile_limit !== 0);
  const activeProfileRole = profiles.find((p) => p.id === activeProfile)?.role;
  const isReadOnlyViewer = activeProfile !== 'memory' && activeProfileRole === 'viewer';
  const dotColor = hasData ? 'bg-[#3B82F6]' : 'bg-[#94A3B8]';
  const fileText = hasData
    ? `Data: ${tableCount} · ${totalRows.toLocaleString()} rows${tableCount === 1 && fileName ? ` (${fileName})` : ''}`
    : 'No spreadsheet loaded';

  return (
    <header className="shrink-0 bg-[#F8F7F4]/95 backdrop-blur-sm border-b border-[#E2E8F0] px-6 py-2.5 transition-all z-20">
      <div className="max-w-[1780px] mx-auto flex items-center justify-between gap-4">
        <div className="flex items-center gap-3 shrink-0">
          <div className="flex items-center gap-2">
            <img src="/datai-icon.svg" alt="datai" className="w-7 h-7 shrink-0" />
            <span className="font-extrabold text-[19px] tracking-tight text-[#0F172A] leading-none">datai</span>
            <span className="bg-[#E2E8F0] text-[#475569] font-semibold text-[10px] px-2 py-0.5 rounded-full">v1.4</span>
          </div>

          <div className="bg-white border border-[#E2E8F0] rounded-full px-3 py-1.5 flex items-center gap-1.5 text-xs font-medium text-[#475569] shadow-xs">
            <FolderKanban className="w-3.5 h-3.5 text-blue-600 shrink-0" />
            <select
              value={activeProfile}
              onChange={(e) => handleProfileChange(e.target.value)}
              title="Workspace Profile (In-Memory vs Persistent DB)"
              className="bg-transparent text-xs font-semibold text-[#0F172A] focus:outline-none cursor-pointer max-w-[175px]"
            >
              {profiles.map((p) => (
                <option key={p.id} value={p.id}>{p.name}</option>
              ))}
            </select>
            {canCreateProfile && (
              <button
                type="button"
                onClick={() => { setProfileError(null); setNewProfileName(''); setShowProfileModal(true); }}
                title="Create new persistent profile"
                className="p-0.5 rounded-full hover:bg-slate-100 text-slate-500 hover:text-blue-600 cursor-pointer"
              >
                <Plus className="w-3.5 h-3.5" />
              </button>
            )}
            {currentUser && (
              <button
                type="button"
                onClick={() => { setJoinError(null); setInviteCodeInput(''); setShowJoinModal(true); }}
                title="Join a shared profile with an invite code"
                className="p-0.5 rounded-full hover:bg-slate-100 text-slate-500 hover:text-blue-600 cursor-pointer"
              >
                <Ticket className="w-3.5 h-3.5" />
              </button>
            )}
            {activeProfile !== 'memory' && (
              <button
                type="button"
                onClick={() => { setProfileError(null); setShowDeleteModal(true); }}
                title="Delete active profile"
                className="p-0.5 rounded-full hover:bg-red-50 text-slate-400 hover:text-red-600 cursor-pointer"
              >
                <Trash2 className="w-3.5 h-3.5" />
              </button>
            )}
          </div>
        </div>

        <NavTabs currentPath={location.pathname} quarantineRows={quarantineRows} />

        <div className="flex items-center gap-2 shrink-0">
          {onRefreshData && (
            <button
              type="button"
              disabled={refreshing}
              onClick={handleInPlaceRefresh}
              title="Refresh dashboard, tables & scratchpad without reloading page"
              className="bg-white border border-[#E2E8F0] hover:border-blue-300 hover:text-blue-600 rounded-full p-1.5 text-[#475569] shadow-xs cursor-pointer transition-colors disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? 'animate-spin text-blue-600' : ''}`} />
            </button>
          )}
          {hasData && (
            <button
              type="button"
              disabled={isReadOnlyViewer}
              onClick={handleToggleAirlock}
              title={isReadOnlyViewer ? 'Read-only profile access' : 'Privacy Airlock'}
              className={`rounded-full px-3 py-1.5 flex items-center gap-1.5 text-xs font-semibold border transition-colors shadow-xs ${
                isReadOnlyViewer ? 'opacity-60 cursor-not-allowed' : 'cursor-pointer'
              } ${
                airlockOn
                  ? 'bg-emerald-600 text-white border-emerald-700 hover:bg-emerald-700'
                  : 'bg-white text-[#475569] border-[#E2E8F0] hover:bg-slate-50'
              }`}
            >
              {airlockOn ? <ShieldCheck className="w-3.5 h-3.5" /> : <Shield className="w-3.5 h-3.5" />}
              <span>{airlockOn ? 'Airlock: ON' : 'Airlock: OFF'}</span>
            </button>
          )}
          <div className="bg-white border border-[#E2E8F0] rounded-full px-3.5 py-1.5 flex items-center gap-2 text-xs font-medium text-[#475569] shadow-xs">
            <span className={`w-1.5 h-1.5 rounded-full ${dotColor}`} />
            <span className="truncate max-w-[220px]">{fileText}</span>
          </div>
          {authEnabled && (
            currentUser ? (
              <button
                type="button"
                onClick={() => navigate('/settings')}
                title="Open Settings"
                className="bg-white border border-[#E2E8F0] hover:border-blue-300 rounded-full px-3 py-1.5 flex items-center gap-1.5 text-xs font-semibold text-[#0F172A] shadow-xs cursor-pointer transition-colors"
              >
                <User className="w-3.5 h-3.5 text-blue-600" />
                <span>{currentUser.username}</span>
                {currentUser.must_change_password && (
                  <span className="w-1.5 h-1.5 rounded-full bg-amber-500" title="Default password should be changed" />
                )}
              </button>
            ) : (
              <button
                type="button"
                onClick={() => setShowLoginModal(true)}
                className="bg-slate-900 hover:bg-slate-800 text-white rounded-full px-3.5 py-1.5 flex items-center gap-1.5 text-xs font-semibold shadow-xs cursor-pointer transition-colors"
              >
                <LogIn className="w-3.5 h-3.5" />
                <span>Sign In</span>
              </button>
            )
          )}
        </div>
      </div>

      <ProfileModals
        activeProfile={activeProfile}
        showProfileModal={showProfileModal}
        newProfileName={newProfileName}
        profileError={profileError}
        onCloseProfileModal={() => setShowProfileModal(false)}
        onChangeProfileName={setNewProfileName}
        onCreateProfile={handleCreateProfile}
        showDeleteModal={showDeleteModal}
        deletingProfile={deletingProfile}
        onCloseDeleteModal={() => setShowDeleteModal(false)}
        onDeleteProfile={handleDeleteActiveProfile}
        showJoinModal={showJoinModal}
        inviteCodeInput={inviteCodeInput}
        joinError={joinError}
        joiningProfile={joiningProfile}
        onCloseJoinModal={() => setShowJoinModal(false)}
        onChangeInviteCode={setInviteCodeInput}
        onJoinProfile={handleJoinProfile}
        switchingMessage={switchingMessage}
      />

      <LoginModal
        isOpen={showLoginModal}
        onClose={() => setShowLoginModal(false)}
        onSuccess={(user) => {
          setCurrentUser(user);
          setShowLoginModal(false);
          refreshAuthAndProfiles();
        }}
      />
    </header>
  );
};
