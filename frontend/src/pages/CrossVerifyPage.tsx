import React, { useEffect, useState } from 'react';
import { GitCompare, Loader2 } from 'lucide-react';
import { api } from '../services/api';
import type { DocumentComparisonResult, DocumentSummary } from '../types';
import { StatusBadge } from '../components/StatusBadge';

export const CrossVerifyPage: React.FC = () => {
  const [docs, setDocs] = useState<DocumentSummary[]>([]);
  const [sourceId, setSourceId] = useState('');
  const [referenceIds, setReferenceIds] = useState<string[]>([]);
  const [results, setResults] = useState<DocumentComparisonResult[]>([]);
  const [history, setHistory] = useState<DocumentComparisonResult[]>([]);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    (async () => {
      try {
        const [docResp, compHist] = await Promise.all([
          api.listDocuments({ page: 1, page_size: 100 }),
          api.listComparisons(),
        ]);
        setDocs(docResp.items);
        setHistory(compHist);
      } catch (err: any) {
        setError(err?.response?.data?.detail || 'Failed to load documents for comparison.');
      }
    })();
  }, []);

  const toggleReference = (id: string) => {
    setReferenceIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const handleCompare = async () => {
    if (!sourceId || referenceIds.length === 0) return;
    setRunning(true);
    setError(null);
    try {
      const resp = await api.compareDocuments(sourceId, referenceIds);
      setResults(resp.comparisons);
      const updatedHist = await api.listComparisons();
      setHistory(updatedHist);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Comparison failed.');
    } finally {
      setRunning(false);
    }
  };

  const renderComparisonCard = (comp: DocumentComparisonResult) => (
    <div key={comp.id} className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
        <div>
          <div className="text-xs font-semibold text-blue-600 uppercase">{comp.comparison_type}</div>
          <div className="text-sm font-bold text-slate-900 mt-0.5">
            {comp.source_filename} &harr; {comp.reference_filename}
          </div>
        </div>
        <div className="flex items-center gap-3">
          <span className="text-xs font-mono text-slate-600">
            Match score: {(comp.match_score * 100).toFixed(0)}%
          </span>
          <StatusBadge status={comp.verification_status} />
        </div>
      </div>

      {comp.matched_records.length === 0 ? (
        <div className="text-xs text-slate-500 bg-slate-50 p-3 rounded-lg">
          {String(comp.summary?.reason || 'No matching records found with sufficient evidence.')}
        </div>
      ) : (
        <div className="space-y-3">
          {comp.matched_records.map((rec, idx) => (
            <div key={idx} className="border border-slate-200 rounded-lg p-3 space-y-2 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-slate-800">
                  Invoice {rec.invoice_number || 'N/A'} — {rec.supplier_name || 'Unknown Supplier'}
                </span>
                <div className="flex items-center gap-2">
                  <span className="text-slate-500 font-mono">
                    Evidence: {(rec.match_confidence * 100).toFixed(0)}%
                  </span>
                  <StatusBadge status={rec.status} />
                </div>
              </div>

              {rec.matched_fields.length > 0 && (
                <div className="bg-emerald-50/70 border border-emerald-100 rounded p-2">
                  <span className="font-semibold text-emerald-800">Matching Fields: </span>
                  <span className="text-emerald-700">
                    {rec.matched_fields
                      .map((f) => `${f}=${String(rec.matching_values[f])}`)
                      .join(', ')}
                  </span>
                </div>
              )}

              {rec.conflicting_values.length > 0 && (
                <div className="bg-rose-50/70 border border-rose-100 rounded p-2 space-y-1">
                  <div className="font-semibold text-rose-800">Conflicting Values:</div>
                  {rec.conflicting_values.map((c, ci) => (
                    <div key={ci} className="text-rose-700">
                      • <strong>{c.field_name}</strong>: source=
                      <code>{String(c.source_value ?? 'null')}</code> vs reference=
                      <code>{String(c.reference_value ?? 'null')}</code>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-bold text-slate-900">Cross-Document Verification</h2>
        <p className="text-sm text-slate-500">
          Compare PDF-to-PDF, PDF-to-Excel, and PDF-to-CSV records to detect discrepancies before payment approval.
        </p>
      </div>

      {error && (
        <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-700">
          {error}
        </div>
      )}

      <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm grid grid-cols-1 md:grid-cols-2 gap-6">
        <div>
          <label className="block text-xs font-semibold text-slate-700 mb-2">
            1. Select Source Document
          </label>
          <select
            value={sourceId}
            onChange={(e) => setSourceId(e.target.value)}
            className="w-full px-3 py-2 text-xs border border-slate-200 rounded-lg bg-white"
          >
            <option value="">-- Choose source document --</option>
            {docs.map((d) => (
              <option key={d.id} value={d.id}>
                {d.original_filename} ({d.file_extension.toUpperCase()} — {d.invoice_number || 'no inv#'})
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="block text-xs font-semibold text-slate-700 mb-2">
            2. Select Reference Document(s) (PDF, Excel, CSV)
          </label>
          <div className="max-h-44 overflow-y-auto border border-slate-200 rounded-lg divide-y divide-slate-100">
            {docs
              .filter((d) => d.id !== sourceId)
              .map((d) => (
                <label
                  key={d.id}
                  className="flex items-center gap-2.5 px-3 py-2 text-xs hover:bg-slate-50 cursor-pointer"
                >
                  <input
                    type="checkbox"
                    checked={referenceIds.includes(d.id)}
                    onChange={() => toggleReference(d.id)}
                    className="rounded border-slate-300 text-blue-600"
                  />
                  <span className="font-medium text-slate-800 truncate">{d.original_filename}</span>
                  <span className="ml-auto text-slate-400 shrink-0">
                    {d.file_extension.toUpperCase()}
                  </span>
                </label>
              ))}
          </div>
        </div>

        <div className="md:col-span-2 flex justify-end">
          <button
            onClick={handleCompare}
            disabled={!sourceId || referenceIds.length === 0 || running}
            className="inline-flex items-center gap-2 px-4 py-2 bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold rounded-lg disabled:opacity-50"
          >
            {running ? <Loader2 className="w-4 h-4 animate-spin" /> : <GitCompare className="w-4 h-4" />}
            Run Cross-Document Verification
          </button>
        </div>
      </div>

      {results.length > 0 && (
        <div className="space-y-4">
          <h3 className="text-sm font-bold text-slate-900">Latest Verification Report</h3>
          {results.map(renderComparisonCard)}
        </div>
      )}

      {history.length > 0 && (
        <div className="space-y-4">
          <h3 className="text-sm font-bold text-slate-900">Recent Verification History</h3>
          {history.slice(0, 6).map(renderComparisonCard)}
        </div>
      )}
    </div>
  );
};
