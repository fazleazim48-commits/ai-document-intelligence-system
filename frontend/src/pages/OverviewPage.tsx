import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  DollarSign,
  FileText,
  RefreshCw,
  XCircle,
} from 'lucide-react';
import { api } from '../services/api';
import type { AnalyticsResponse } from '../types';
import { StatusBadge } from '../components/StatusBadge';
import { UploadDropzone } from '../components/UploadDropzone';

export const OverviewPage: React.FC = () => {
  const [data, setData] = useState<AnalyticsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadAnalytics = async () => {
    try {
      setError(null);
      const res = await api.getAnalytics();
      setData(res);
    } catch (err: any) {
      setError(err?.response?.data?.detail || err?.message || 'Failed to load analytics.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAnalytics();
    const timer = setInterval(loadAnalytics, 6000);
    return () => clearInterval(timer);
  }, []);

  if (loading && !data) {
    return <div className="text-sm text-slate-500 py-10">Loading dashboard analytics...</div>;
  }

  if (error && !data) {
    return (
      <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-sm text-rose-700">
        {error}
      </div>
    );
  }

  const cards = [
    {
      label: 'Total Documents',
      value: data?.total_documents ?? 0,
      icon: FileText,
      color: 'text-slate-700 bg-slate-100',
    },
    {
      label: 'Successfully Processed',
      value: data?.completed_documents ?? 0,
      icon: CheckCircle2,
      color: 'text-emerald-700 bg-emerald-50',
    },
    {
      label: 'Processing / Queued',
      value: data?.processing_documents ?? 0,
      icon: Clock,
      color: 'text-blue-700 bg-blue-50',
    },
    {
      label: 'Needs Review',
      value: data?.needs_review_documents ?? 0,
      icon: AlertTriangle,
      color: 'text-amber-700 bg-amber-50',
    },
    {
      label: 'Failed Documents',
      value: data?.failed_documents ?? 0,
      icon: XCircle,
      color: 'text-rose-700 bg-rose-50',
    },
    {
      label: 'Total Invoice Amount',
      value: (data?.total_invoice_amount ?? 0).toLocaleString(undefined, {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      }),
      icon: DollarSign,
      color: 'text-indigo-700 bg-indigo-50',
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-xl font-bold text-slate-900">Executive Overview</h2>
          <p className="text-sm text-slate-500">
            Real-time document ingestion, AI extraction, and financial validation metrics.
          </p>
        </div>
        <button
          onClick={loadAnalytics}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-slate-700 bg-white border border-slate-200 rounded-lg hover:bg-slate-50"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          Refresh
        </button>
      </div>

      {/* Capability Banner */}
      {data && (
        <div className="bg-white border border-slate-200 rounded-xl px-4 py-3 flex flex-wrap items-center gap-4 text-xs text-slate-600">
          <span>
            <strong>AI Extractor:</strong>{' '}
            {data.system_capabilities.llm_configured
              ? `${data.system_capabilities.ai_provider} (${data.system_capabilities.ai_model})`
              : 'Rule-based fallback (no OPENAI_API_KEY configured)'}
          </span>
          <span>
            <strong>OCR Engine:</strong>{' '}
            {data.system_capabilities.ocr_available ? 'Tesseract OCR Ready' : 'Tesseract Unavailable'}
          </span>
          <span>
            <strong>Queue:</strong> {data.system_capabilities.queue_backend}
          </span>
          <span>
            <strong>Search:</strong>{' '}
            {data.system_capabilities.semantic_search_configured
              ? 'Semantic Hybrid + Keyword'
              : 'Keyword Search'}
          </span>
        </div>
      )}

      {/* KPI Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        {cards.map((card) => {
          const Icon = card.icon;
          return (
            <div
              key={card.label}
              className="bg-white rounded-xl border border-slate-200 p-4 shadow-sm flex items-center justify-between"
            >
              <div>
                <div className="text-xs font-medium text-slate-500">{card.label}</div>
                <div className="text-2xl font-bold text-slate-900 mt-1">{card.value}</div>
              </div>
              <div className={`w-10 h-10 rounded-lg flex items-center justify-center ${card.color}`}>
                <Icon className="w-5 h-5" />
              </div>
            </div>
          );
        })}
      </div>

      <UploadDropzone onUploadComplete={loadAnalytics} />

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Breakdown cards */}
        <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-4">
          <h3 className="text-sm font-semibold text-slate-900">Currency & File Breakdown</h3>
          <div className="space-y-2">
            <div className="text-xs font-medium text-slate-500 uppercase">Amounts by Currency</div>
            {data && Object.keys(data.currency_breakdown).length > 0 ? (
              Object.entries(data.currency_breakdown).map(([ccy, amt]) => (
                <div key={ccy} className="flex justify-between text-xs py-1 border-b border-slate-100">
                  <span className="font-semibold text-slate-700">{ccy}</span>
                  <span className="font-mono text-slate-800">{amt.toLocaleString()}</span>
                </div>
              ))
            ) : (
              <div className="text-xs text-slate-400">No invoice totals extracted yet.</div>
            )}
          </div>
          <div className="space-y-2 pt-2">
            <div className="text-xs font-medium text-slate-500 uppercase">Documents by Type</div>
            {data && Object.keys(data.file_type_breakdown).length > 0 ? (
              Object.entries(data.file_type_breakdown).map(([ext, count]) => (
                <div key={ext} className="flex justify-between text-xs py-1 border-b border-slate-100">
                  <span className="font-medium text-slate-700">{ext}</span>
                  <span className="font-semibold text-slate-900">{count}</span>
                </div>
              ))
            ) : (
              <div className="text-xs text-slate-400">No files uploaded yet.</div>
            )}
          </div>
        </div>

        {/* Recent Activity */}
        <div className="lg:col-span-2 bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-semibold text-slate-900">Recent Processing Activity</h3>
            <Link to="/history" className="text-xs font-medium text-blue-600 hover:underline">
              View All
            </Link>
          </div>
          {data && data.recent_activity.length > 0 ? (
            <div className="divide-y divide-slate-100">
              {data.recent_activity.map((act) => (
                <div key={act.id} className="py-2.5 flex items-start justify-between gap-3 text-xs">
                  <div className="min-w-0">
                    <Link
                      to={`/documents/${act.document_id}`}
                      className="font-semibold text-slate-800 hover:text-blue-600 truncate block"
                    >
                      {act.filename}
                    </Link>
                    <p className="text-slate-500 mt-0.5">{act.message}</p>
                  </div>
                  <div className="shrink-0 flex flex-col items-end gap-1">
                    <StatusBadge status={act.status} />
                    <span className="text-[11px] text-slate-400">{act.stage}</span>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="text-xs text-slate-400 py-8 text-center">
              Upload documents above to begin processing.
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
