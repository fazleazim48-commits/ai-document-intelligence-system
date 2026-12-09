import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Eye, RefreshCw, RotateCw, Search } from 'lucide-react';
import { api } from '../services/api';
import type { DocumentSummary } from '../types';
import { StatusBadge } from '../components/StatusBadge';
import { UploadDropzone } from '../components/UploadDropzone';

export const DocumentsPage: React.FC = () => {
  const [docs, setDocs] = useState<DocumentSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [q, setQ] = useState('');
  const [processingStatus, setProcessingStatus] = useState('');
  const [validationStatus, setValidationStatus] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadDocuments = async () => {
    try {
      setError(null);
      const res = await api.listDocuments({
        page,
        page_size: 15,
        q: q || undefined,
        processing_status: processingStatus || undefined,
        validation_status: validationStatus || undefined,
      });
      setDocs(res.items);
      setTotal(res.total);
      setTotalPages(res.total_pages);
    } catch (err: any) {
      setError(err?.response?.data?.detail || err?.message || 'Failed to load documents.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadDocuments();
  }, [page, processingStatus, validationStatus]);

  // Auto-poll while any document is still processing
  useEffect(() => {
    const hasInFlight = docs.some((d) =>
      ['UPLOADED', 'QUEUED', 'PROCESSING'].includes(d.processing_status)
    );
    if (!hasInFlight) return;
    const t = setInterval(loadDocuments, 2500);
    return () => clearInterval(t);
  }, [docs]);

  const handleReprocess = async (docId: string) => {
    try {
      await api.reprocessDocument(docId);
      loadDocuments();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Reprocess failed.');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-xl font-bold text-slate-900">Documents</h2>
          <p className="text-sm text-slate-500">
            Upload, monitor, and inspect multi-format financial documents ({total} total).
          </p>
        </div>
        <button
          onClick={loadDocuments}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-slate-700 bg-white border border-slate-200 rounded-lg hover:bg-slate-50"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          Refresh
        </button>
      </div>

      <UploadDropzone onUploadComplete={loadDocuments} />

      {/* Filters */}
      <div className="bg-white rounded-xl border border-slate-200 p-4 flex flex-wrap gap-3 items-center">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
          <input
            type="text"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && loadDocuments()}
            placeholder="Filter by filename, invoice #, or supplier..."
            className="w-full pl-9 pr-3 py-1.5 text-sm border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
          />
        </div>
        <select
          value={processingStatus}
          onChange={(e) => {
            setPage(1);
            setProcessingStatus(e.target.value);
          }}
          className="px-3 py-1.5 text-xs border border-slate-200 rounded-lg bg-white"
        >
          <option value="">All Processing Statuses</option>
          <option value="COMPLETED">COMPLETED</option>
          <option value="NEEDS_REVIEW">NEEDS REVIEW</option>
          <option value="PROCESSING">PROCESSING</option>
          <option value="QUEUED">QUEUED</option>
          <option value="FAILED">FAILED</option>
        </select>
        <select
          value={validationStatus}
          onChange={(e) => {
            setPage(1);
            setValidationStatus(e.target.value);
          }}
          className="px-3 py-1.5 text-xs border border-slate-200 rounded-lg bg-white"
        >
          <option value="">All Validation Statuses</option>
          <option value="VALID">VALID</option>
          <option value="WARNING">WARNING</option>
          <option value="NEEDS_REVIEW">NEEDS REVIEW</option>
          <option value="FAILED">FAILED</option>
        </select>
        <button
          onClick={() => {
            setPage(1);
            loadDocuments();
          }}
          className="px-3 py-1.5 text-xs font-semibold bg-slate-900 text-white rounded-lg hover:bg-slate-800"
        >
          Apply
        </button>
      </div>

      {error && (
        <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-700">
          {error}
        </div>
      )}

      {/* Table */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 uppercase">
              <tr>
                <th className="px-4 py-3 font-semibold">Document</th>
                <th className="px-4 py-3 font-semibold">Type</th>
                <th className="px-4 py-3 font-semibold">Invoice #</th>
                <th className="px-4 py-3 font-semibold">Supplier</th>
                <th className="px-4 py-3 font-semibold">Total</th>
                <th className="px-4 py-3 font-semibold">Processing</th>
                <th className="px-4 py-3 font-semibold">Validation</th>
                <th className="px-4 py-3 font-semibold">Uploaded</th>
                <th className="px-4 py-3 font-semibold text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading && docs.length === 0 ? (
                <tr>
                  <td colSpan={9} className="px-4 py-8 text-center text-slate-400">
                    Loading documents...
                  </td>
                </tr>
              ) : docs.length === 0 ? (
                <tr>
                  <td colSpan={9} className="px-4 py-8 text-center text-slate-400">
                    No documents found. Upload files above to get started.
                  </td>
                </tr>
              ) : (
                docs.map((doc) => (
                  <tr key={doc.id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3 font-medium text-slate-900 max-w-[220px] truncate">
                      <Link to={`/documents/${doc.id}`} className="hover:text-blue-600">
                        {doc.original_filename}
                      </Link>
                      <div className="text-[11px] text-slate-400">
                        {doc.page_count} pg(s) {doc.ocr_used ? '• OCR' : ''}
                      </div>
                    </td>
                    <td className="px-4 py-3 font-mono text-slate-600">
                      {doc.file_extension.replace('.', '').toUpperCase()}
                    </td>
                    <td className="px-4 py-3 font-mono text-slate-800">
                      {doc.invoice_number || <span className="text-slate-400">—</span>}
                    </td>
                    <td className="px-4 py-3 text-slate-700 max-w-[160px] truncate">
                      {doc.supplier_name || <span className="text-slate-400">—</span>}
                    </td>
                    <td className="px-4 py-3 font-mono text-slate-800">
                      {doc.total_amount !== null
                        ? `${doc.currency || ''} ${doc.total_amount.toLocaleString()}`
                        : '—'}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge status={doc.processing_status} />
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge status={doc.validation_status} />
                    </td>
                    <td className="px-4 py-3 text-slate-500">
                      {new Date(doc.created_at).toLocaleDateString()}
                    </td>
                    <td className="px-4 py-3 text-right space-x-2 whitespace-nowrap">
                      <Link
                        to={`/documents/${doc.id}`}
                        className="inline-flex items-center gap-1 px-2.5 py-1 bg-blue-50 text-blue-700 hover:bg-blue-100 rounded-md font-medium"
                      >
                        <Eye className="w-3.5 h-3.5" />
                        Inspect
                      </Link>
                      <button
                        onClick={() => handleReprocess(doc.id)}
                        title="Reprocess Document"
                        className="inline-flex items-center gap-1 px-2 py-1 bg-slate-100 text-slate-700 hover:bg-slate-200 rounded-md"
                      >
                        <RotateCw className="w-3.5 h-3.5" />
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination */}
        <div className="px-4 py-3 border-t border-slate-200 flex items-center justify-between text-xs text-slate-600">
          <span>
            Page {page} of {totalPages}
          </span>
          <div className="flex gap-2">
            <button
              disabled={page <= 1}
              onClick={() => setPage((p) => p - 1)}
              className="px-3 py-1 border border-slate-200 rounded-md disabled:opacity-40"
            >
              Previous
            </button>
            <button
              disabled={page >= totalPages}
              onClick={() => setPage((p) => p + 1)}
              className="px-3 py-1 border border-slate-200 rounded-md disabled:opacity-40"
            >
              Next
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
