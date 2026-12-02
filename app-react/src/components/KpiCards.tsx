import React from 'react';
import { Link } from 'react-router-dom';
import {
  Building2,
  Users,
  DollarSign,
  Percent,
  AlertTriangle,
  TrendingUp,
  MapPin,
  Layers,
  Sparkles,
  School,
  ArrowUpRight,
  ArrowDownRight,
  Package,
  ShieldCheck,
  CheckCircle2,
} from 'lucide-react';
import type { MetricCardData } from '../services/api';

interface KpiCardsProps {
  metrics?: MetricCardData[];
}

function getCardIcon(icon?: string, id: string = '', isQuar: boolean = false) {
  if (isQuar) return <AlertTriangle className="w-3.5 h-3.5 text-red-600" />;
  const lowerId = id.toLowerCase();
  const lowerIcon = (icon || '').toLowerCase();

  if (lowerIcon === 'school' || lowerId.includes('school')) {
    return <School className="w-3.5 h-3.5 text-blue-600" />;
  }
  if (
    lowerIcon === 'building' ||
    lowerIcon === 'institution' ||
    lowerId.includes('institution') ||
    lowerId.includes('college') ||
    lowerId.includes('academy')
  ) {
    return <Building2 className="w-3.5 h-3.5 text-blue-600" />;
  }
  if (lowerIcon === 'users' || lowerIcon === 'people' || lowerId.includes('contact') || lowerId.includes('user')) {
    return <Users className="w-3.5 h-3.5 text-indigo-600" />;
  }
  if (lowerIcon === 'dollar' || lowerIcon === 'revenue' || lowerId.includes('revenue') || lowerId.includes('order')) {
    return <DollarSign className="w-3.5 h-3.5 text-emerald-600" />;
  }
  if (lowerIcon === 'percent' || lowerIcon === 'rate' || lowerId.includes('rate') || lowerId.includes('pass')) {
    return <Percent className="w-3.5 h-3.5 text-amber-600" />;
  }
  if (
    lowerIcon === 'location' ||
    lowerIcon === 'district' ||
    lowerIcon === 'state' ||
    lowerId.includes('district') ||
    lowerId.includes('state') ||
    lowerId.includes('region')
  ) {
    return <MapPin className="w-3.5 h-3.5 text-purple-600" />;
  }
  if (lowerIcon === 'trending' || lowerIcon === 'growth') {
    return <TrendingUp className="w-3.5 h-3.5 text-blue-600" />;
  }
  if (lowerIcon === 'package' || lowerIcon === 'product' || lowerId.includes('product') || lowerId.includes('catalog')) {
    return <Package className="w-3.5 h-3.5 text-blue-600" />;
  }
  if (lowerIcon === 'shield' || lowerIcon === 'security' || lowerId.includes('compliance')) {
    return <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />;
  }
  if (lowerIcon === 'check' || lowerId.includes('valid') || lowerId.includes('active')) {
    return <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />;
  }
  if (lowerId.includes('pin') || lowerId.includes('ai')) {
    return <Sparkles className="w-3.5 h-3.5 text-indigo-500" />;
  }
  return <Layers className="w-3.5 h-3.5 text-slate-500" />;
}

export const KpiCards: React.FC<KpiCardsProps> = ({ metrics = [] }) => {
  if (!metrics || metrics.length === 0) return null;

  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-3.5 mb-4">
      {metrics.map((card) => {
        const isQuar = card.is_quarantine || card.id === 'quarantine';
        let formattedValue: React.ReactNode = card.value;

        if (typeof card.value === 'number') {
          if (card.unit === '$' || (!card.unit && (card.id.includes('revenue') || card.id.includes('rev')))) {
            formattedValue = `$${Math.round(card.value).toLocaleString('en-US')}`;
          } else if (card.unit === '$avg' || (!card.unit && card.id.includes('avg'))) {
            formattedValue = `$${card.value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
          } else if (card.unit === '%') {
            formattedValue = `${card.value}%`;
          } else if (card.unit === '₹') {
            formattedValue = `₹${Math.round(card.value).toLocaleString('en-IN')}`;
          } else if (isQuar) {
            formattedValue = `${card.value.toLocaleString()} rows`;
          } else if (card.unit) {
            formattedValue = `${card.value.toLocaleString()} ${card.unit}`;
          } else {
            formattedValue = card.value.toLocaleString();
          }
        } else if (isQuar && typeof card.value === 'string' && !card.value.includes('rows')) {
          formattedValue = `${card.value} rows`;
        } else if (card.unit && typeof card.value === 'string' && !card.value.includes(card.unit)) {
          formattedValue = `${card.value} ${card.unit}`;
        }

        return (
          <div
            key={card.id}
            className="bg-white border border-[#E2E8F0] rounded-xl p-3.5 shadow-2xs flex flex-col justify-between hover:border-[#CBD5E1] transition-colors"
          >
            <div className="flex items-center justify-between gap-2 mb-2">
              <div className="flex items-center gap-1.5 min-w-0">
                <div className="w-6 h-6 rounded-md bg-slate-50 border border-slate-100 flex items-center justify-center shrink-0">
                  {getCardIcon(card.icon, card.id, isQuar)}
                </div>
                <span className="text-xs font-semibold text-[#475569] truncate" title={card.title}>
                  {card.title}
                </span>
              </div>

              {isQuar ? (
                <span className="bg-[#FEF2F2] border border-[#FECACA] text-[#DC2626] font-bold text-[10px] px-1.5 py-0.5 rounded-full shrink-0">
                  Flag 0
                </span>
              ) : card.delta ? (() => {
                const isDown = card.delta.trim().startsWith('-') || card.delta.includes('▼');
                return (
                  <span
                    className={`inline-flex items-center gap-0.5 font-bold text-[10px] px-1.5 py-0.5 rounded-full shrink-0 border ${
                      isDown
                        ? 'bg-rose-50 border-rose-200 text-rose-700'
                        : 'bg-[#ECFDF5] border-[#A7F3D0] text-[#059669]'
                    }`}
                  >
                    {isDown ? <ArrowDownRight className="w-3 h-3" /> : <ArrowUpRight className="w-3 h-3" />}
                    <span>{card.delta.replace(/^[▲▼]\s*/, '')}</span>
                  </span>
                );
              })() : null}
            </div>

            <div className="text-2xl font-extrabold text-[#0F172A] tracking-tight mb-1">
              {formattedValue}
            </div>

            <div className="text-[11px] text-[#64748B] font-medium truncate">
              {isQuar ? (
                <Link
                  to="/quarantine"
                  className="text-[#2563EB] hover:text-[#1D4ED8] font-semibold flex items-center gap-1"
                >
                  {card.subtext || 'Review Queue →'}
                </Link>
              ) : (
                card.subtext
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
};
