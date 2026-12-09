import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../services/api';
import type { ValidationIssue } from '../types';
import { StatusBadge } from '../components/StatusBadge';

export const ValidationCenterPage: React.FC = () => {
  const [issues, setIssues] = useState<ValidationIssue[]>([]);
  const [severity, setSeverity] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadIssues = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.listValidationIssues({ severity: severity || undefined });
      setIssues(data);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to load validation issues.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadIssues();
  }, [severity]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-slate-900">Validation Center</h2>
          <p className="text-sm text-slate-500">
            Review deterministic financial rule violations, duplicates, and low-confidence extractions.
          </p>
        </div>
        <select
          value={severity}
          onChange={(e) => setSeverity(e.target.value)}
          className="px-3 py-1.5 text-xs border border-slate-200 rounded-lg bg-white"
        >
          <option value="">All Severities</option>
          <option value="CRITICAL">CRITICAL</option>
          <option value="ERROR">ERROR</option>
          <option value="WARNING">WARNING</option>
        </select>
      </div>

      {error && (
        <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-700">
          {error}
        </div>
      )}

      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        <table className="w-full text-left text-xs">
          <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 uppercase">
            <tr>
              <th className="px-4 py-3 font-semibold">Severity</th>
              <th className="px-4 py-3 font-semibold">Error Code</th>
              <th className="px-4 py-3 font-semibold">Document / Invoice</th>
              <th className="px-4 py-3 font-semibold">Field</th>
              <th className="px-4 py-3 font-semibold">Expected vs Actual</th>
              <th className="px-4 py-3 font-semibold">Description</th>
              <th className="px-4 py-3 font-semibold text-right">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {loading ? (
              <tr>
                <td colSpan={7} className="px-4 py-8 text-center text-slate-400">
                  Loading validation findings...
                </td>
              </tr>
            ) : issues.length === 0 ? (
              <tr>
                <td colSpan={7} className="px-4 py-8 text-center text-slate-400">
                  No validation errors or warnings found.
                </td>
              </tr>
            ) : (
              issues.map((issue) => (
                <tr key={issue.id} className="hover:bg-slate-50">
                  <td className="px-4 py-3">
                    <StatusBadge status={issue.severity} />
                  </td>
                  <td className="px-4 py-3 font-mono font-semibold text-slate-800">
                    {issue.error_code}
                  </td>
                  <td className="px-4 py-3">
                    <div className="font-medium text-slate-800">{issue.original_filename}</div>
                    <div className="text-[11px] text-slate-400">
                      {issue.invoice_number || 'No Inv#'} • {issue.supplier_name || 'No Supplier'}
                    </div>
                  </td>
                  <td className="px-4 py-3 font-mono text-slate-600">{issue.field_name}</td>
                  <td className="px-4 py-3 font-mono">
                    <span className="text-emerald-700">{issue.expected_value || '—'}</span>
                    {' / '}
                    <span className="text-rose-700">{issue.actual_value || '—'}</span>
                  </td>
                  <td className="px-4 py-3 text-slate-600 max-w-xs">{issue.description}</td>
                  <td className="px-4 py-3 text-right">
                    <Link
                      to={`/documents/${issue.document_id}`}
                      className="px-2.5 py-1 bg-blue-50 text-blue-700 hover:bg-blue-100 rounded-md font-medium"
                    >
                      Review & Fix
                    </Link>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
};
