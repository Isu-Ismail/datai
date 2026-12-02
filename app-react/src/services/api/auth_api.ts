import { BASE_URL } from './client';
import type { ProfilesListResponse } from './profiles_api';

export interface AuthUser {
  id: number;
  username: string;
  role: 'admin' | 'user';
  profile_limit: number;
  must_change_password: boolean;
  is_active: boolean;
  created_at?: string;
}

export interface AuthStatusResponse {
  auth_enabled: boolean;
  require_login?: boolean;
  user: AuthUser | null;
}

export interface ApiTokenItem {
  id: number;
  user_id?: number;
  owner_username?: string;
  label: string;
  token_prefix: string;
  scopes: string;
  allowed_profile_id: string | null;
  profile_permissions?: Record<string, 'read_only' | 'read_write' | 'full'>;
  expires_at: string | null;
  last_used_at: string | null;
  revoked_at: string | null;
  created_at: string;
  token?: string;
}

export interface UserAiKeyItem {
  id: number;
  user_id: number;
  provider: 'gemini' | 'groq' | 'openai';
  label: string;
  model_name: string | null;
  key_masked: string;
  is_default: boolean;
  created_at: string;
  updated_at: string;
}

export interface ActivityLogItem {
  id: number;
  user_id: number | null;
  username: string;
  token_id: number | null;
  token_label: string | null;
  profile_id: string;
  method: string;
  tool_name: string | null;
  status: string;
  error_message: string | null;
  duration_ms: number;
  created_at: string;
}

export interface ProfileMember {
  user_id: number;
  username: string;
  role: string;
  joined_at: string;
}

export interface ProfileMetaResponse {
  profile_id: string;
  name: string;
  owner_user_id: number;
  created_by: string;
  invite_code: string;
  invite_role?: 'viewer' | 'editor';
  my_role?: 'admin' | 'owner' | 'editor' | 'viewer';
  tables_count: number;
  dashboards_count: number;
  created_at: string;
  updated_at: string;
  members: ProfileMember[];
}

export async function getAuthStatus(): Promise<AuthStatusResponse> {
  const res = await fetch(`${BASE_URL}/auth/status`, { credentials: 'include' });
  if (!res.ok) throw new Error('Failed to fetch auth status');
  return res.json();
}

export async function login(username: string, password: string): Promise<{ session_token: string; user: AuthUser }> {
  const res = await fetch(`${BASE_URL}/auth/login`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Invalid credentials' }));
    throw new Error(err.detail || 'Invalid credentials');
  }
  return res.json();
}

export async function logout(): Promise<{ status: string }> {
  const res = await fetch(`${BASE_URL}/auth/logout`, {
    method: 'POST',
    credentials: 'include',
  });
  if (!res.ok) throw new Error('Failed to log out');
  return res.json();
}

export async function changePassword(oldPassword: string, newPassword: string): Promise<{ user: AuthUser }> {
  const res = await fetch(`${BASE_URL}/auth/change-password`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ old_password: oldPassword, new_password: newPassword }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to update password' }));
    throw new Error(err.detail || 'Failed to update password');
  }
  return res.json();
}

export async function listApiTokens(userId?: number): Promise<{ tokens: ApiTokenItem[] }> {
  const qs = userId !== undefined ? `?user_id=${encodeURIComponent(String(userId))}` : '';
  const res = await fetch(`${BASE_URL}/tokens${qs}`, { credentials: 'include' });
  if (!res.ok) throw new Error('Failed to list API tokens');
  return res.json();
}

export async function createApiToken(params: {
  label: string;
  scopes: 'read_only' | 'read_write' | 'full';
  allowed_profile_id?: string | null;
  expires_days?: number | null;
  target_user_id?: number | null;
  profile_permissions?: Record<string, 'read_only' | 'read_write' | 'full'> | null;
}): Promise<ApiTokenItem> {
  const res = await fetch(`${BASE_URL}/tokens`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to create token' }));
    throw new Error(err.detail || 'Failed to create token');
  }
  return res.json();
}

export async function rotateApiToken(tokenId: number | string): Promise<ApiTokenItem> {
  const res = await fetch(`${BASE_URL}/tokens/${encodeURIComponent(String(tokenId))}/rotate`, {
    method: 'POST',
    credentials: 'include',
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to rotate token' }));
    throw new Error(err.detail || 'Failed to rotate token');
  }
  return res.json();
}

export async function revokeApiToken(tokenId: number | string): Promise<{ status: string; token_id: number }> {
  const res = await fetch(`${BASE_URL}/tokens/${encodeURIComponent(String(tokenId))}`, {
    method: 'DELETE',
    credentials: 'include',
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to revoke token' }));
    throw new Error(err.detail || 'Failed to revoke token');
  }
  return res.json();
}

export async function clearRevokedTokenHistory(
  keepLatest = 0
): Promise<{ status: string; deleted: number; keep_latest: number }> {
  const res = await fetch(`${BASE_URL}/tokens/history?keep_latest=${encodeURIComponent(String(keepLatest))}`, {
    method: 'DELETE',
    credentials: 'include',
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to clear token history' }));
    throw new Error(err.detail || 'Failed to clear token history');
  }
  return res.json();
}

export async function listActivityLogs(params?: {
  user_id?: number;
  limit?: number;
}): Promise<{ activities: ActivityLogItem[] }> {
  const qs = new URLSearchParams();
  if (params?.user_id !== undefined) qs.set('user_id', String(params.user_id));
  if (params?.limit !== undefined) qs.set('limit', String(params.limit));
  const suffix = qs.toString() ? `?${qs.toString()}` : '';
  const res = await fetch(`${BASE_URL}/activity${suffix}`, { credentials: 'include' });
  if (!res.ok) throw new Error('Failed to load MCP activity logs');
  return res.json();
}

export async function downloadAdminBackupZip(): Promise<{ blob: Blob; filename: string }> {
  const res = await fetch(`${BASE_URL}/admin/backup`, { credentials: 'include' });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Backup download failed' }));
    throw new Error(err.detail || 'Backup download failed');
  }
  const cd = res.headers.get('Content-Disposition') || '';
  const match = cd.match(/filename="?([^";]+)"?/i);
  const filename = match ? match[1].trim() : 'datai-backup.zip';
  const blob = await res.blob();
  return { blob, filename };
}

export async function listAdminUsers(): Promise<{ users: AuthUser[] }> {
  const res = await fetch(`${BASE_URL}/admin/users`, { credentials: 'include' });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to list users' }));
    throw new Error(err.detail || 'Failed to list users');
  }
  return res.json();
}

export async function createAdminUser(params: {
  username: string;
  password: string;
  role: 'admin' | 'user';
  profile_limit: number;
}): Promise<{ user: AuthUser }> {
  const res = await fetch(`${BASE_URL}/admin/users`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to create user' }));
    throw new Error(err.detail || 'Failed to create user');
  }
  return res.json();
}

export async function updateAdminUser(
  userId: number | string,
  params: { role?: 'admin' | 'user'; profile_limit?: number; is_active?: boolean }
): Promise<{ user: AuthUser }> {
  const res = await fetch(`${BASE_URL}/admin/users/${encodeURIComponent(String(userId))}`, {
    method: 'PATCH',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to update user' }));
    throw new Error(err.detail || 'Failed to update user');
  }
  return res.json();
}

export async function assignUserToProfile(params: {
  profile_id: string;
  user_id: number;
  role: 'editor' | 'viewer';
}): Promise<{ status: string; meta: ProfileMetaResponse }> {
  const res = await fetch(`${BASE_URL}/admin/profiles/assign`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to assign user' }));
    throw new Error(err.detail || 'Failed to assign user');
  }
  return res.json();
}

export async function getProfileMeta(profileId: string): Promise<ProfileMetaResponse> {
  const res = await fetch(`${BASE_URL}/profiles/${encodeURIComponent(profileId)}/meta`, {
    credentials: 'include',
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to fetch profile metadata' }));
    throw new Error(err.detail || 'Failed to fetch profile metadata');
  }
  return res.json();
}

export async function regenerateProfileInvite(
  profileId: string,
  inviteRole: 'viewer' | 'editor' = 'editor'
): Promise<{ profile_id: string; invite_code: string; invite_role: string }> {
  const res = await fetch(`${BASE_URL}/profiles/${encodeURIComponent(profileId)}/invite`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ invite_role: inviteRole }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to regenerate invite code' }));
    throw new Error(err.detail || 'Failed to regenerate invite code');
  }
  return res.json();
}

export async function updateProfileMemberRole(
  profileId: string,
  userId: number,
  role: 'viewer' | 'editor'
): Promise<{ status: string; meta: ProfileMetaResponse }> {
  const res = await fetch(
    `${BASE_URL}/profiles/${encodeURIComponent(profileId)}/members/${encodeURIComponent(String(userId))}`,
    {
      method: 'PATCH',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ role }),
    }
  );
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to update member role' }));
    throw new Error(err.detail || 'Failed to update member role');
  }
  return res.json();
}

export async function joinProfileByInvite(inviteCode: string): Promise<ProfilesListResponse> {
  const res = await fetch(`${BASE_URL}/profiles/join`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ invite_code: inviteCode }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Invalid invite code' }));
    throw new Error(err.detail || 'Invalid invite code');
  }
  return res.json();
}

export async function listMyAiKeys(): Promise<{ keys: UserAiKeyItem[] }> {
  const res = await fetch(`${BASE_URL}/ai-keys`, { credentials: 'include' });
  if (!res.ok) throw new Error('Failed to load AI keys');
  return res.json();
}

export async function addMyAiKey(params: {
  provider: 'gemini' | 'groq' | 'openai';
  api_key: string;
  label?: string;
  model_name?: string;
  is_default?: boolean;
}): Promise<{ key: UserAiKeyItem }> {
  const res = await fetch(`${BASE_URL}/ai-keys`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to save AI key' }));
    throw new Error(err.detail || 'Failed to save AI key');
  }
  return res.json();
}

export async function setDefaultMyAiKey(keyId: number): Promise<{ status: string }> {
  const res = await fetch(`${BASE_URL}/ai-keys/${encodeURIComponent(String(keyId))}/default`, {
    method: 'POST',
    credentials: 'include',
  });
  if (!res.ok) throw new Error('Failed to set default AI key');
  return res.json();
}

export async function deleteMyAiKey(keyId: number): Promise<{ status: string; key_id: number }> {
  const res = await fetch(`${BASE_URL}/ai-keys/${encodeURIComponent(String(keyId))}`, {
    method: 'DELETE',
    credentials: 'include',
  });
  if (!res.ok) throw new Error('Failed to delete AI key');
  return res.json();
}
