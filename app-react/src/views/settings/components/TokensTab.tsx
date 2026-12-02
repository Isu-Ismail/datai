import React, { useState } from 'react';
import { Check, Copy, KeyRound, RefreshCw, Trash2 } from 'lucide-react';
import {
  clearRevokedTokenHistory,
  createApiToken,
  revokeApiToken,
  rotateApiToken,
} from '../../../services/api';
import type { ApiTokenItem, AuthUser, ProfileSummary } from '../../../services/api';

type TokenScope = 'read_only' | 'read_write' | 'full';
type ProfilePermChoice = 'none' | TokenScope;

interface TokensTabProps {
  user: AuthUser;
  tokens: ApiTokenItem[];
  adminUsers: AuthUser[];
  persistentProfiles: ProfileSummary[];
  onReloadTokens: () => Promise<void>;
  onNotice: (type: 'ok' | 'err', text: string) => void;
}

export const TokensTab: React.FC<TokensTabProps> = ({
  user,
  tokens,
  adminUsers,
  persistentProfiles,
  onReloadTokens,
  onNotice,
}) => {
  const [tokenLabel, setTokenLabel] = useState('');
  const [tokenScope, setTokenScope] = useState<TokenScope>('read_only');
  const [tokenProfileId, setTokenProfileId] = useState<string>('');
  const [tokenTargetUserId, setTokenTargetUserId] = useState<string>(String(user.id));
  const [perProfilePerms, setPerProfilePerms] = useState<Record<string, ProfilePermChoice>>({});
  const [useMatrix, setUseMatrix] = useState(false);
  const [revealedToken, setRevealedToken] = useState<string | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [tokenBusy, setTokenBusy] = useState(false);

  const copyText = (key: string, text: string) => {
    navigator.clipboard?.writeText(text);
    setCopiedId(key);
    setTimeout(() => setCopiedId((prev) => (prev === key ? null : prev)), 2000);
  };

  const handleCreateToken = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!tokenLabel.trim()) return;
    setTokenBusy(true);
    try {
      const matrixPayload: Record<string, TokenScope> = {};
      if (useMatrix) {
        for (const [pid, perm] of Object.entries(perProfilePerms)) {
          if (perm !== 'none') matrixPayload[pid] = perm;
        }
      }
      const created = await createApiToken({
        label: tokenLabel.trim(),
        scopes: tokenScope,
        allowed_profile_id: useMatrix ? null : tokenProfileId || null,
        target_user_id: tokenTargetUserId ? Number(tokenTargetUserId) : user.id,
        profile_permissions: useMatrix && Object.keys(matrixPayload).length > 0 ? matrixPayload : null,
      });
      setTokenLabel('');
      if (created.token) setRevealedToken(created.token);
      await onReloadTokens();
      onNotice('ok', 'API / MCP token created. Share it securely — it will not be shown again.');
    } catch (err) {
      onNotice('err', err instanceof Error ? err.message : 'Failed to create token');
    } finally {
      setTokenBusy(false);
    }
  };

  const handleRotateToken = async (tokenId: number) => {
    setTokenBusy(true);
    try {
      const rotated = await rotateApiToken(tokenId);
      if (rotated.token) setRevealedToken(rotated.token);
      await onReloadTokens();
      onNotice('ok', 'Token rotated. Previous secret is now invalid.');
    } catch (err) {
      onNotice('err', err instanceof Error ? err.message : 'Failed to rotate token');
    } finally {
      setTokenBusy(false);
    }
  };

  const handleRevokeToken = async (tokenId: number) => {
    setTokenBusy(true);
    try {
      await revokeApiToken(tokenId);
      await onReloadTokens();
      onNotice('ok', 'Token revoked.');
    } catch (err) {
      onNotice('err', err instanceof Error ? err.message : 'Failed to revoke token');
    } finally {
      setTokenBusy(false);
    }
  };

  const revokedCount = tokens.filter((t) => Boolean(t.revoked_at)).length;

  const handleClearRevokedHistory = async (keepLatest: number) => {
    setTokenBusy(true);
    try {
      const res = await clearRevokedTokenHistory(keepLatest);
      await onReloadTokens();
      onNotice(
        'ok',
        keepLatest > 0
          ? `Trimmed ${res.deleted} old revoked token(s); kept latest ${keepLatest}.`
          : `Cleared ${res.deleted} revoked token(s) from history.`
      );
    } catch (err) {
      onNotice('err', err instanceof Error ? err.message : 'Failed to clear token history');
    } finally {
      setTokenBusy(false);
    }
  };

  const mcpSnippet = revealedToken
    ? JSON.stringify(
        {
          mcpServers: {
            datai: {
              serverUrl: `${window.location.origin}/mcp`,
              headers: {
                Authorization: `Bearer ${revealedToken}`,
              },
            },
          },
        },
        null,
        2
      )
    : '';

  return (
    <div className="space-y-5">
      {revealedToken && (
        <div className="space-y-2 rounded-xl border border-emerald-300 bg-emerald-50 p-4">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold text-emerald-900">
              New Bearer Token (copy now — shown once):
            </span>
            <button
              type="button"
              onClick={() => copyText('token', revealedToken)}
              className="inline-flex items-center gap-1 rounded-md bg-emerald-700 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-emerald-800"
            >
              {copiedId === 'token' ? <Check className="h-3 w-3" /> : <Copy className="h-3 w-3" />}
              {copiedId === 'token' ? 'Copied' : 'Copy Token'}
            </button>
          </div>
          <code className="block break-all rounded-lg border border-emerald-200 bg-white px-3 py-2 font-mono text-xs text-slate-900">
            {revealedToken}
          </code>
          <div className="pt-1">
            <div className="mb-1 flex items-center justify-between">
              <span className="text-[11px] font-semibold text-emerald-900">mcp_config.json snippet:</span>
              <button
                type="button"
                onClick={() => copyText('mcp', mcpSnippet)}
                className="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-800 hover:underline"
              >
                {copiedId === 'mcp' ? <Check className="h-3 w-3" /> : <Copy className="h-3 w-3" />}
                {copiedId === 'mcp' ? 'Copied JSON' : 'Copy JSON'}
              </button>
            </div>
            <pre className="overflow-x-auto rounded-lg bg-slate-900 p-3 text-[11px] text-emerald-300">
              {mcpSnippet}
            </pre>
          </div>
        </div>
      )}

      {user.role === 'admin' ? (
        <form onSubmit={handleCreateToken} className="space-y-3 rounded-xl border border-slate-200 bg-slate-50/50 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-bold text-slate-800">Generate API / MCP Key for a User</h3>
            {persistentProfiles.length > 0 && (
              <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs font-semibold text-slate-600">
                <input
                  type="checkbox"
                  checked={useMatrix}
                  onChange={(e) => setUseMatrix(e.target.checked)}
                  className="rounded border-slate-300"
                />
                Configure per-profile permissions
              </label>
            )}
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
            <select
              value={tokenTargetUserId}
              onChange={(e) => setTokenTargetUserId(e.target.value)}
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs focus:border-blue-500 focus:outline-none"
            >
              {adminUsers.map((u) => (
                <option key={u.id} value={String(u.id)}>
                  User: {u.username} ({u.role})
                </option>
              ))}
            </select>
            <input
              type="text"
              placeholder="Label (e.g. Claude Desktop)"
              value={tokenLabel}
              onChange={(e) => setTokenLabel(e.target.value)}
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs focus:border-blue-500 focus:outline-none"
            />
            <select
              value={tokenScope}
              onChange={(e) => setTokenScope(e.target.value as TokenScope)}
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs focus:border-blue-500 focus:outline-none"
            >
              <option value="read_only">read_only (Read & Dashboards)</option>
              <option value="read_write">read_write (Edit & Materialize)</option>
              <option value="full">full (All Permissions)</option>
            </select>
            {!useMatrix && (
              <select
                value={tokenProfileId}
                onChange={(e) => setTokenProfileId(e.target.value)}
                className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs focus:border-blue-500 focus:outline-none"
              >
                <option value="">All User-Accessible Profiles</option>
                {persistentProfiles.map((p) => (
                  <option key={p.id} value={p.id}>
                    Pin to: {p.name}
                  </option>
                ))}
              </select>
            )}
          </div>

          {useMatrix && persistentProfiles.length > 0 && (
            <div className="space-y-2 rounded-lg border border-slate-200 bg-white p-3">
              <p className="text-[11px] font-semibold text-slate-600">
                Per-Profile Permissions (assign different rights per profile on this single key):
              </p>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {persistentProfiles.map((p) => (
                  <div key={p.id} className="flex items-center justify-between gap-2 rounded-md border border-slate-100 px-2.5 py-1.5 text-xs">
                    <span className="truncate font-semibold text-slate-700">{p.name}</span>
                    <select
                      value={perProfilePerms[p.id] || 'none'}
                      onChange={(e) =>
                        setPerProfilePerms((prev) => ({
                          ...prev,
                          [p.id]: e.target.value as ProfilePermChoice,
                        }))
                      }
                      className="rounded border border-slate-200 bg-slate-50 px-2 py-1 text-[11px] font-semibold text-slate-700"
                    >
                      <option value="none">No Access</option>
                      <option value="read_only">read_only</option>
                      <option value="read_write">read_write</option>
                      <option value="full">full</option>
                    </select>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={tokenBusy || !tokenLabel.trim()}
              className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
            >
              <KeyRound className="h-3.5 w-3.5" />
              Generate Token
            </button>
          </div>
        </form>
      ) : (
        <div className="rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 text-xs text-slate-600">
          Only administrators can generate, rotate, or revoke MCP Bearer tokens. Below are the tokens assigned to your account.
        </div>
      )}

      <div className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500">
            {user.role === 'admin' ? 'All Issued Tokens' : 'Your Assigned Tokens'}
          </h4>
          {user.role === 'admin' && revokedCount > 0 && (
            <div className="flex items-center gap-1.5">
              {revokedCount > 10 && (
                <button
                  type="button"
                  disabled={tokenBusy}
                  onClick={() => handleClearRevokedHistory(10)}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-50 cursor-pointer"
                >
                  Keep Latest 10
                </button>
              )}
              <button
                type="button"
                disabled={tokenBusy}
                onClick={() => handleClearRevokedHistory(0)}
                className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-rose-600 hover:bg-rose-50 disabled:opacity-50 cursor-pointer"
              >
                <Trash2 className="h-3 w-3" />
                Clear History ({revokedCount})
              </button>
            </div>
          )}
        </div>
        {tokens.length === 0 ? (
          <p className="rounded-xl border border-dashed border-slate-200 py-6 text-center text-xs text-slate-400">
            No API / MCP tokens issued yet.
          </p>
        ) : (
          <div className="divide-y divide-slate-100 rounded-xl border border-slate-200">
            {tokens.map((t) => {
              const revoked = Boolean(t.revoked_at);
              const permsEntries = Object.entries(t.profile_permissions || {});
              return (
                <div key={t.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs font-bold text-slate-800">{t.label}</span>
                      {t.owner_username && (
                        <span className="rounded bg-slate-900 px-1.5 py-0.5 text-[10px] font-semibold text-white">
                          @{t.owner_username}
                        </span>
                      )}
                      <code className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] text-slate-600">
                        {t.token_prefix}...
                      </code>
                      <span className="rounded bg-blue-50 px-1.5 py-0.5 text-[10px] font-semibold text-blue-700">
                        {t.scopes}
                      </span>
                      {t.allowed_profile_id && (
                        <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-600">
                          profile: {t.allowed_profile_id}
                        </span>
                      )}
                      {permsEntries.map(([pid, perm]) => (
                        <span key={pid} className="rounded bg-indigo-50 px-1.5 py-0.5 text-[10px] font-semibold text-indigo-700">
                          {pid}: {perm}
                        </span>
                      ))}
                      {revoked && (
                        <span className="rounded bg-rose-50 px-1.5 py-0.5 text-[10px] font-semibold text-rose-600">
                          Revoked
                        </span>
                      )}
                    </div>
                    <p className="mt-0.5 text-[11px] text-slate-400">
                      Created {t.created_at.slice(0, 10)}
                      {t.last_used_at ? ` · Last used ${t.last_used_at.slice(0, 10)}` : ' · Never used'}
                    </p>
                  </div>
                  {user.role === 'admin' && !revoked && (
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        disabled={tokenBusy}
                        onClick={() => handleRotateToken(t.id)}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-50"
                      >
                        <RefreshCw className="h-3 w-3" />
                        Rotate
                      </button>
                      <button
                        type="button"
                        disabled={tokenBusy}
                        onClick={() => handleRevokeToken(t.id)}
                        className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-rose-600 hover:bg-rose-50"
                      >
                        <Trash2 className="h-3 w-3" />
                        Revoke
                      </button>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
};
