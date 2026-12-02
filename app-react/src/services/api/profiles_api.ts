import { BASE_URL } from './client';
import type { TableSummary } from './data_api';

export interface ProfileSummary {
  id: string;
  name: string;
  is_memory: boolean;
  is_active: boolean;
  tables_count: number;
  dashboards_count: number;
  updated_at?: string | null;
  role?: 'admin' | 'owner' | 'editor' | 'viewer';
}

export interface ProfilesListResponse {
  active_profile: string;
  profiles: ProfileSummary[];
}

export type { TableSummary };

export async function listProfiles(): Promise<ProfilesListResponse> {
  const res = await fetch(`${BASE_URL}/profiles`, { credentials: 'include' });
  if (!res.ok) throw new Error('Failed to list profiles');
  return res.json();
}

export async function createProfile(name: string): Promise<ProfilesListResponse> {
  const res = await fetch(`${BASE_URL}/profiles`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to create profile' }));
    throw new Error(err.detail || 'Failed to create profile');
  }
  return res.json();
}

export async function activateProfile(profileId: string): Promise<ProfilesListResponse> {
  const res = await fetch(`${BASE_URL}/profiles/${encodeURIComponent(profileId)}/activate`, {
    method: 'POST',
    credentials: 'include',
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to switch profile' }));
    throw new Error(err.detail || 'Failed to switch profile');
  }
  return res.json();
}

export async function deleteProfile(profileId: string): Promise<ProfilesListResponse> {
  const res = await fetch(`${BASE_URL}/profiles/${encodeURIComponent(profileId)}`, {
    method: 'DELETE',
    credentials: 'include',
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to delete profile' }));
    throw new Error(err.detail || 'Failed to delete profile');
  }
  return res.json();
}
