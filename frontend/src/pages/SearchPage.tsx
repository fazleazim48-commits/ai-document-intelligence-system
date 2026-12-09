import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Search as SearchIcon, Sparkles } from 'lucide-react';
import { api } from '../services/api';
import type { SearchResponse } from '../types';
import { StatusBadge } from '../components/StatusBadge';

export const SearchPage: React.FC = () => {
  const [query, setQuery] = useState('');
  const [mode, setMode] = useState<'keyword' | 'semantic'>('keyword');
  const [supplier, setSupplier] = useState('');
  const [currency, setCurrency] = useState('');
  const [validationStatus, setValidationStatus] = useState('');
  const [fileType, setFileType] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [minAmount, setMinAmount] = useState('');
  const [maxAmount, setMaxAmount] = useState('');

  const [response, setResponse] = useState<SearchResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const runSearch = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const res = await api.search({
        q: query || undefined,
        mode,
        supplier: supplier || undefined,
        currency: currency || undefined,
        validation_status: validationStatus || undefined,
        file_type: fileType || undefined,
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
        min_amount: minAmount || undefined,
        max_amount: maxAmount || undefined,
      });
      setResponse(res);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Search failed.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    runSearch();
  }, []);

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-bold text-slate-900">Search & Discovery</h2>
        <p className="text-sm text-slate-500">
          Keyword search, advanced financial filters, and natural-language query support.
        </p>
      </div>

      <form
        onSubmit={runSearch}
        className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-4"
      >
        <div className="flex flex-wrap gap-3">
          <div className="relative flex-1 min-w-[260px]">
            <SearchIcon className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder='Search invoice #, supplier, or try: "Find invoices from ABC Limited above 1000 BDT"'
              className="w-full pl-9 pr-3 py-2 text-sm border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
          </div>
          <div className="flex rounded-lg border border-slate-200 overflow-hidden text-xs font-medium">
            <button
              type="button"
              onClick={() => setMode('keyword')}
              className={`px-3 py-2 ${
                mode === 'keyword' ? 'bg-slate-900 text-white' : 'bg-white text-slate-600'
              }`}
            >
              Keyword Search
            </button>
            <button
              type="button"
              onClick={() => setMode('semantic')}
              className={`px-3 py-2 inline-flex items-center gap-1 ${
                mode === 'semantic' ? 'bg-blue-600 text-white' : 'bg-white text-slate-600'
              }`}
            >
              <Sparkles className="w-3.5 h-3.5" />
              Natural Language
            </button>
          </div>
          <button
            type="submit"
            disabled={loading}
            className="px-5 py-2 bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold rounded-lg"
          >
            {loading ? 'Searching...' : 'Search'}
          </button>
        </div>

        {/* Advanced Filters */}
        <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2.5 text-xs">
          <input
            type="text"
            placeholder="Supplier"
            value={supplier}
            onChange={(e) => setSupplier(e.target.value)}
            className="px-2.5 py-1.5 border border-slate-200 rounded-lg"
          />
          <input
            type="text"
            placeholder="Currency (BDT/USD)"
            value={currency}
            onChange={(e) => setCurrency(e.target.value)}
            className="px-2.5 py-1.5 border border-slate-200 rounded-lg"
          />
          <select
            value={validationStatus}
            onChange={(e) => setValidationStatus(e.target.value)}
            className="px-2.5 py-1.5 border border-slate-200 rounded-lg bg-white"
          >
            <option value="">Any Validation</option>
            <option value="VALID">VALID</option>
            <option value="WARNING">WARNING</option>
            <option value="NEEDS_REVIEW">NEEDS REVIEW</option>
            <option value="FAILED">FAILED</option>
          </select>
          <select
            value={fileType}
            onChange={(e) => setFileType(e.target.value)}
            className="px-2.5 py-1.5 border border-slate-200 rounded-lg bg-white"
          >
            <option value="">Any File Type</option>
            <option value="pdf">PDF</option>
            <option value="png">PNG</option>
            <option value="jpg">JPG</option>
            <option value="tiff">TIFF</option>
            <option value="xlsx">XLSX</option>
            <option value="csv">CSV</option>
          </select>
          <input
            type="date"
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
            className="px-2.5 py-1.5 border border-slate-200 rounded-lg"
          />
          <input
            type="number"
            placeholder="Min Total"
            value={minAmount}
            onChange={(e) => setMinAmount(e.target.value)}
            className="px-2.5 py-1.5 border border-slate-200 rounded-lg"
          />
          <input
            type="number"
            placeholder="Max Total"
            value={maxAmount}
            onChange={(e) => setMaxAmount(e.target.value)}
            className="px-2.5 py-1.5 border border-slate-200 rounded-lg"
          />
        </div>

        {response && (
          <div className="text-[11px] text-slate-500 flex flex-wrap items-center gap-3 pt-1">
            <span>
              <strong>Active Search Mode:</strong>{' '}
              {response.search_mode === 'semantic_hybrid'
                ? 'Semantic Hybrid (Vector Embeddings + Structured Filters)'
                : 'Keyword Search (Embeddings not configured — clearly labeled keyword fallback)'}
            </span>
            <span>• {response.total} result(s)</span>
          </div>
        )}
      </form>

      {error && (
        <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-700">
          {error}
        </div>
      )}

      {response && (
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 uppercase">
              <tr>
                <th className="px-4 py-3 font-semibold">Invoice #</th>
                <th className="px-4 py-3 font-semibold">Date</th>
                <th className="px-4 py-3 font-semibold">Supplier</th>
                <th className="px-4 py-3 font-semibold">Customer</th>
                <th className="px-4 py-3 font-semibold">Total</th>
                <th className="px-4 py-3 font-semibold">Validation</th>
                <th className="px-4 py-3 font-semibold">Document</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {response.items.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-8 text-center text-slate-400">
                    No matching invoices found.
                  </td>
                </tr>
              ) : (
                response.items.map((item) => (
                  <tr key={item.invoice_id} className="hover:bg-slate-50">
                    <td className="px-4 py-3 font-mono font-semibold">
                      <Link to={`/documents/${item.document_id}`} className="text-blue-600 hover:underline">
                        {item.invoice_number || '—'}
                      </Link>
                    </td>
                    <td className="px-4 py-3 text-slate-600">{item.invoice_date || '—'}</td>
                    <td className="px-4 py-3 text-slate-800">{item.supplier_name || '—'}</td>
                    <td className="px-4 py-3 text-slate-600">{item.customer_name || '—'}</td>
                    <td className="px-4 py-3 font-mono font-semibold">
                      {item.total !== null ? `${item.currency || ''} ${item.total.toLocaleString()}` : '—'}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge status={item.validation_status} />
                    </td>
                    <td className="px-4 py-3 text-slate-500">
                      <Link to={`/documents/${item.document_id}`} className="hover:text-blue-600">
                        {item.original_filename}
                      </Link>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
