import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../services/api';
import type { SearchResultItem } from '../types';
import { StatusBadge } from '../components/StatusBadge';

export const InvoicesPage: React.FC = () => {
  const [items, setItems] = useState<SearchResultItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    (async () => {
      try {
        const res = await api.search({ mode: 'keyword' });
        setItems(res.items);
      } catch (err: any) {
        setError(err?.response?.data?.detail || 'Failed to load invoice records.');
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-bold text-slate-900">Invoice Records</h2>
        <p className="text-sm text-slate-500">
          Structured financial invoice records extracted from PDFs, scanned images, Excel workbooks, and CSV files.
        </p>
      </div>

      {error && (
        <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-700">
          {error}
        </div>
      )}

      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 uppercase">
              <tr>
                <th className="px-4 py-3 font-semibold">Invoice #</th>
                <th className="px-4 py-3 font-semibold">Date</th>
                <th className="px-4 py-3 font-semibold">Supplier</th>
                <th className="px-4 py-3 font-semibold">Customer</th>
                <th className="px-4 py-3 font-semibold">Subtotal</th>
                <th className="px-4 py-3 font-semibold">Tax</th>
                <th className="px-4 py-3 font-semibold">Total</th>
                <th className="px-4 py-3 font-semibold">Validation</th>
                <th className="px-4 py-3 font-semibold">Source File</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading ? (
                <tr>
                  <td colSpan={9} className="px-4 py-8 text-center text-slate-400">
                    Loading invoice records...
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={9} className="px-4 py-8 text-center text-slate-400">
                    No extracted invoice records yet.
                  </td>
                </tr>
              ) : (
                items.map((item) => (
                  <tr key={item.invoice_id} className="hover:bg-slate-50">
                    <td className="px-4 py-3 font-mono font-semibold text-slate-900">
                      <Link to={`/documents/${item.document_id}`} className="text-blue-600 hover:underline">
                        {item.invoice_number || '—'}
                      </Link>
                    </td>
                    <td className="px-4 py-3 text-slate-600">{item.invoice_date || '—'}</td>
                    <td className="px-4 py-3 text-slate-800">{item.supplier_name || '—'}</td>
                    <td className="px-4 py-3 text-slate-600">{item.customer_name || '—'}</td>
                    <td className="px-4 py-3 font-mono">{item.subtotal ?? '—'}</td>
                    <td className="px-4 py-3 font-mono">{item.tax ?? '—'}</td>
                    <td className="px-4 py-3 font-mono font-semibold text-slate-900">
                      {item.total !== null ? `${item.currency || ''} ${item.total.toLocaleString()}` : '—'}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge status={item.validation_status} />
                    </td>
                    <td className="px-4 py-3 text-slate-500 max-w-[180px] truncate">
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
      </div>
    </div>
  );
};
