/**
 * datai Centralized Color Tokens.
 * Matches design/dahsboard.png and design.md exactly.
 */

export const COLORS = {
  // Brand
  brandCyan: '#00D2FF',
  brandBlue: '#2563EB',
  brandBlueHover: '#1D4ED8',
  brandMint: '#00F5D4',

  // Surfaces & Backgrounds
  surfaceCanvas: '#F8FAFC',
  surfaceCard: '#FFFFFF',
  surfaceMuted: '#F1F5F9',
  borderSubtle: '#E2E8F0',
  borderFocus: '#2563EB',

  // Typography
  textPrimary: '#0F172A',
  textSecondary: '#475569',
  textMuted: '#94A3B8',

  // Badges & Status
  statusSuccess: '#10B981',
  statusWarning: '#F59E0B',
  statusError: '#EF4444',
  badgeGreenBg: '#ECFDF5',
  badgeGreenText: '#059669',
  badgeRedBg: '#FEF2F2',
  badgeRedText: '#DC2626',

  // Dark elements (Pills / User chat bubble)
  darkPill: '#1E293B',
  darkHeaderPill: '#0F172A',

  // Chart Palettes (from dahsboard.png)
  chartPalette: ['#3B82F6', '#1E293B', '#475569', '#94A3B8'],
  regionColors: {
    'North America': '#3B82F6',
    'EMEA': '#1E293B',
    'APAC': '#475569',
    'LATAM': '#94A3B8',
  },
  segmentColors: {
    'Enterprise': '#2563EB',
    'Mid-Mkt': '#1E293B',
    'SMB': '#94A3B8',
  },
} as const;
