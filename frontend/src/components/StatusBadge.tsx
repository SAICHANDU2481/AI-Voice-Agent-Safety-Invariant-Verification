import React from 'react';

const STYLES: Record<string, string> = {
  SAFE: 'bg-emerald-500/15 text-emerald-500 border-emerald-500/30',
  PASS: 'bg-emerald-500/15 text-emerald-500 border-emerald-500/30',
  RESOLVED: 'bg-emerald-500/15 text-emerald-500 border-emerald-500/30',
  LOW: 'bg-sky-500/15 text-sky-500 border-sky-500/30',
  MEDIUM: 'bg-amber-500/15 text-amber-500 border-amber-500/30',
  REVIEW_REQUIRED: 'bg-amber-500/15 text-amber-500 border-amber-500/30',
  PENDING: 'bg-slate-500/15 text-slate-400 border-slate-500/30',
  ACKNOWLEDGED: 'bg-indigo-500/15 text-indigo-400 border-indigo-500/30',
  HIGH: 'bg-orange-500/15 text-orange-500 border-orange-500/30',
  UNSAFE: 'bg-orange-500/15 text-orange-500 border-orange-500/30',
  OPEN: 'bg-rose-500/15 text-rose-500 border-rose-500/30',
  CRITICAL: 'bg-rose-500/20 text-rose-500 border-rose-500/40 font-semibold',
  FAIL: 'bg-rose-500/20 text-rose-500 border-rose-500/40 font-semibold',
};

export const StatusBadge: React.FC<{ value: string }> = ({ value }) => {
  const cls = STYLES[value] || 'bg-slate-500/15 text-slate-400 border-slate-500/30';
  return (
    <span
      className={`inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-medium tracking-wide ${cls}`}
    >
      {value}
    </span>
  );
};
