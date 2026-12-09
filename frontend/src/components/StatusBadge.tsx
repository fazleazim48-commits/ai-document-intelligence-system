import React from 'react';

const STATUS_STYLES: Record<string, string> = {
  COMPLETED: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  VALID: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  VERIFIED: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  MATCHED: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  PROCESSING: 'bg-blue-50 text-blue-700 border-blue-200',
  QUEUED: 'bg-sky-50 text-sky-700 border-sky-200',
  UPLOADED: 'bg-slate-100 text-slate-700 border-slate-200',
  PENDING: 'bg-slate-100 text-slate-600 border-slate-200',
  WARNING: 'bg-amber-50 text-amber-700 border-amber-200',
  NEEDS_REVIEW: 'bg-amber-50 text-amber-800 border-amber-200',
  DISCREPANCY_FOUND: 'bg-rose-50 text-rose-700 border-rose-200',
  CONFLICT: 'bg-rose-50 text-rose-700 border-rose-200',
  ERROR: 'bg-rose-50 text-rose-700 border-rose-200',
  FAILED: 'bg-rose-50 text-rose-700 border-rose-200',
  CRITICAL: 'bg-red-100 text-red-800 border-red-300',
  INSUFFICIENT_EVIDENCE: 'bg-slate-100 text-slate-600 border-slate-300',
};

export const StatusBadge: React.FC<{ status: string }> = ({ status }) => {
  const cls = STATUS_STYLES[status] || 'bg-slate-100 text-slate-700 border-slate-200';
  return (
    <span
      className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium border ${cls}`}
    >
      {status.replace(/_/g, ' ')}
    </span>
  );
};
