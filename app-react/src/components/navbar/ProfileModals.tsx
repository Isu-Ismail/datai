import React from 'react';
import { createPortal } from 'react-dom';
import { FolderKanban, Loader2, Trash2, X } from 'lucide-react';

interface ProfileModalsProps {
  activeProfile: string;
  showProfileModal: boolean;
  newProfileName: string;
  profileError: string | null;
  onCloseProfileModal: () => void;
  onChangeProfileName: (v: string) => void;
  onCreateProfile: () => void;
  showDeleteModal: boolean;
  deletingProfile: boolean;
  onCloseDeleteModal: () => void;
  onDeleteProfile: () => void;
  showJoinModal: boolean;
  inviteCodeInput: string;
  joinError: string | null;
  joiningProfile: boolean;
  onCloseJoinModal: () => void;
  onChangeInviteCode: (v: string) => void;
  onJoinProfile: (e: React.FormEvent) => void;
  switchingMessage: string | null;
}

export const ProfileModals: React.FC<ProfileModalsProps> = ({
  activeProfile,
  showProfileModal,
  newProfileName,
  profileError,
  onCloseProfileModal,
  onChangeProfileName,
  onCreateProfile,
  showDeleteModal,
  deletingProfile,
  onCloseDeleteModal,
  onDeleteProfile,
  showJoinModal,
  inviteCodeInput,
  joinError,
  joiningProfile,
  onCloseJoinModal,
  onChangeInviteCode,
  onJoinProfile,
  switchingMessage,
}) => (
  <>
    {showProfileModal &&
      createPortal(
        <div
          className="fixed inset-0 z-50 bg-slate-900/60 backdrop-blur-xs flex items-center justify-center p-4"
          onClick={onCloseProfileModal}
        >
          <div
            className="bg-white border border-slate-200 rounded-2xl shadow-2xl w-full max-w-sm overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-5 py-3.5 border-b border-slate-100 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <FolderKanban className="w-4 h-4 text-blue-600" />
                <h2 className="text-sm font-bold text-slate-900">Create Persistent Profile</h2>
              </div>
              <button
                type="button"
                onClick={onCloseProfileModal}
                className="p-1 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="p-5 space-y-3">
              <p className="text-xs text-slate-500">
                Creates a dedicated <code className="font-mono text-slate-700">profiles/&lt;name&gt;/data.db</code> workspace so tables, images, Airlock rules, and dashboards persist across restarts.
              </p>
              <input
                type="text"
                value={newProfileName}
                onChange={(e) => onChangeProfileName(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && onCreateProfile()}
                placeholder="e.g. Acme Procurement 2026"
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs text-slate-900 focus:outline-none focus:border-blue-500"
                autoFocus
              />
              {profileError && <div className="text-xs text-red-600 font-medium">{profileError}</div>}
              <div className="flex items-center justify-end gap-2 pt-1">
                <button
                  type="button"
                  onClick={onCloseProfileModal}
                  className="px-3.5 py-1.5 rounded-lg border border-slate-200 text-xs font-semibold text-slate-600 hover:bg-slate-50 cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  disabled={!newProfileName.trim()}
                  onClick={onCreateProfile}
                  className="px-4 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-40 text-white text-xs font-semibold cursor-pointer"
                >
                  Create Profile
                </button>
              </div>
            </div>
          </div>
        </div>,
        document.body
      )}

    {showDeleteModal &&
      createPortal(
        <div
          className="fixed inset-0 z-50 bg-slate-900/60 backdrop-blur-xs flex items-center justify-center p-4"
          onClick={onCloseDeleteModal}
        >
          <div
            className="bg-white border border-slate-200 rounded-2xl shadow-2xl w-full max-w-sm overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-5 py-3.5 border-b border-slate-100 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Trash2 className="w-4 h-4 text-red-600" />
                <h2 className="text-sm font-bold text-slate-900">Delete Profile</h2>
              </div>
              <button
                type="button"
                onClick={onCloseDeleteModal}
                className="p-1 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="p-5 space-y-3">
              <p className="text-xs text-slate-600 leading-relaxed">
                Are you sure you want to permanently delete profile{' '}
                <code className="font-mono font-bold text-red-700">{activeProfile}</code>?
                This removes its entire folder (<code className="font-mono">data.db</code>, <code className="font-mono">sources/</code>, <code className="font-mono">assets/</code>, and saved dashboards).
              </p>
              {profileError && <div className="text-xs text-red-600 font-medium">{profileError}</div>}
              <div className="flex items-center justify-end gap-2 pt-1">
                <button
                  type="button"
                  onClick={onCloseDeleteModal}
                  className="px-3.5 py-1.5 rounded-lg border border-slate-200 text-xs font-semibold text-slate-600 hover:bg-slate-50 cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  disabled={deletingProfile}
                  onClick={onDeleteProfile}
                  className="px-4 py-1.5 rounded-lg bg-red-600 hover:bg-red-700 disabled:opacity-40 text-white text-xs font-semibold cursor-pointer"
                >
                  {deletingProfile ? 'Deleting...' : 'Delete Profile'}
                </button>
              </div>
            </div>
          </div>
        </div>,
        document.body
      )}

    {switchingMessage &&
      createPortal(
        <div className="fixed inset-0 z-[60] bg-slate-900/50 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white border border-slate-200 rounded-2xl shadow-2xl px-6 py-5 flex items-center gap-3.5 max-w-sm w-full">
            <div className="w-9 h-9 rounded-xl bg-blue-50 text-blue-600 flex items-center justify-center shrink-0">
              <Loader2 className="w-5 h-5 animate-spin" />
            </div>
            <div>
              <div className="text-sm font-bold text-slate-900">{switchingMessage}</div>
              <div className="text-xs text-slate-500 mt-0.5">Syncing DuckDB workspace &amp; reloading view...</div>
            </div>
          </div>
        </div>,
        document.body
      )}

    {showJoinModal &&
      createPortal(
        <div
          className="fixed inset-0 z-50 bg-slate-900/60 backdrop-blur-xs flex items-center justify-center p-4"
          onClick={onCloseJoinModal}
        >
          <div
            className="bg-white border border-slate-200 rounded-2xl shadow-2xl w-full max-w-sm overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between">
              <h3 className="text-sm font-bold text-slate-900">Join Shared Profile</h3>
              <button
                type="button"
                onClick={onCloseJoinModal}
                className="p-1 rounded-lg hover:bg-slate-100 text-slate-400"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <form onSubmit={onJoinProfile} className="p-5 space-y-3">
              <p className="text-xs text-slate-500">
                Enter an invite code shared by a workspace owner or admin to gain access to their profile.
              </p>
              <input
                type="text"
                autoFocus
                value={inviteCodeInput}
                onChange={(e) => onChangeInviteCode(e.target.value)}
                placeholder="Paste invite code..."
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono focus:border-blue-500 focus:outline-none"
              />
              {joinError && <p className="text-xs font-medium text-rose-600">{joinError}</p>}
              <div className="flex justify-end gap-2 pt-1">
                <button
                  type="button"
                  onClick={onCloseJoinModal}
                  className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-semibold text-slate-600 hover:bg-slate-50"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={joiningProfile || !inviteCodeInput.trim()}
                  className="rounded-lg bg-blue-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
                >
                  {joiningProfile ? 'Joining...' : 'Join Profile'}
                </button>
              </div>
            </form>
          </div>
        </div>,
        document.body
      )}
  </>
);
