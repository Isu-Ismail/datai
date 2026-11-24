import React from 'react';
import { Sparkles, TrendingUp, AlertCircle, CheckCircle2, MapPin, Layers } from 'lucide-react';

export interface DashboardInsights {
  summary?: string;
  key_findings?: string[];
  quality_notes?: string;
  anomalies?: string[];
  provider?: string;
}

interface InsightCardProps {
  insights?: DashboardInsights;
  fileName?: string;
  cleanRows?: number;
  quarantineRows?: number;
}

export const InsightCard: React.FC<InsightCardProps> = ({
  insights,
  cleanRows = 0,
  quarantineRows = 0,
}) => {
  if (!insights || (!insights.summary && (!insights.key_findings || insights.key_findings.length === 0))) {
    return null;
  }

  const defaultFindings = [
    `Analyzed ${(cleanRows || 0).toLocaleString()} clean records loaded into RAM.`,
    `Data quality compliance at 100% with ${quarantineRows} quarantined rows.`,
  ];

  const findings = insights.key_findings && insights.key_findings.length > 0
    ? insights.key_findings
    : defaultFindings;

  return (
    <div className="bg-gradient-to-br from-white via-slate-50/50 to-blue-50/20 border border-slate-200/90 rounded-2xl p-5 shadow-2xs mb-1 transition-all">
      {/* Top Header */}
      <div className="flex items-center gap-2.5 mb-3">
        <div className="w-8 h-8 rounded-xl bg-indigo-50 border border-indigo-100 flex items-center justify-center text-indigo-600 shadow-2xs">
          <Sparkles className="w-4 h-4" />
        </div>
        <h2 className="text-sm font-bold text-slate-900 tracking-tight">
          Executive Data Intelligence
        </h2>
      </div>

      {/* Narrative Summary */}
      {insights.summary && (
        <p className="text-xs text-slate-700 leading-relaxed font-normal mb-3.5 bg-white/70 border border-slate-100 rounded-xl p-3 shadow-2xs">
          {insights.summary}
        </p>
      )}

      {/* Key Findings Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
        {findings.map((item, idx) => {
          let Icon = TrendingUp;
          let iconColor = 'text-blue-600';
          let bgColor = 'bg-blue-50/60';

          if (item.toLowerCase().includes('district') || item.toLowerCase().includes('location') || item.toLowerCase().includes('village')) {
            Icon = MapPin;
            iconColor = 'text-indigo-600';
            bgColor = 'bg-indigo-50/60';
          } else if (item.toLowerCase().includes('quarantine') || item.toLowerCase().includes('missing') || item.toLowerCase().includes('gap') || item.toLowerCase().includes('0')) {
            Icon = AlertCircle;
            iconColor = 'text-amber-600';
            bgColor = 'bg-amber-50/60';
          } else if (item.toLowerCase().includes('verified') || item.toLowerCase().includes('clean') || item.toLowerCase().includes('pass')) {
            Icon = CheckCircle2;
            iconColor = 'text-emerald-600';
            bgColor = 'bg-emerald-50/60';
          } else {
            Icon = Layers;
            iconColor = 'text-slate-600';
            bgColor = 'bg-slate-100/60';
          }

          return (
            <div
              key={idx}
              className="flex items-start gap-2.5 bg-white border border-slate-200/70 rounded-xl p-3 shadow-2xs hover:border-slate-300 transition-colors"
            >
              <div className={`w-6 h-6 rounded-lg ${bgColor} flex items-center justify-center shrink-0 mt-0.5`}>
                <Icon className={`w-3.5 h-3.5 ${iconColor}`} />
              </div>
              <p className="text-xs text-slate-700 leading-snug font-medium">
                {item}
              </p>
            </div>
          );
        })}
      </div>

      {/* Data Quality & Actionable Notes footer */}
      {insights.quality_notes && (
        <div className="mt-3 pt-2.5 border-t border-slate-100 flex items-center gap-2 text-[11px] text-slate-500">
          <AlertCircle className="w-3.5 h-3.5 text-slate-400 shrink-0" />
          <span className="truncate">{insights.quality_notes}</span>
        </div>
      )}
    </div>
  );
};
