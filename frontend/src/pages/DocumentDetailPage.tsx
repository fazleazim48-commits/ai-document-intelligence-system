import React, { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, CheckCircle2, RotateCw, Save } from 'lucide-react';
import { api } from '../services/api';
import type { DocumentDetail, ExtractedTextSegment, InvoiceRecord, LineItem } from '../types';
import { StatusBadge } from '../components/StatusBadge';

export const DocumentDetailPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const [doc, setDoc] = useState<DocumentDetail | null>(null);
  const [texts, setTexts] = useState<ExtractedTextSegment[]>([]);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [selectedInvoiceIdx, setSelectedInvoiceIdx] = useState(0);
  const [activeTab, setActiveTab] = useState<'fields' | 'text' | 'history'>('fields');

  // Editable form state
  const [form, setForm] = useState({
    invoice_number: '',
    invoice_date: '',
    supplier_name: '',
    customer_name: '',
    subtotal: '',
    tax: '',
    total: '',
    currency: '',
    reason: '',
  });
  const [lineItems, setLineItems] = useState<LineItem[]>([]);

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const syncFormWithInvoice = (inv: InvoiceRecord | undefined) => {
    if (!inv) return;
    setForm({
      invoice_number: inv.invoice_number || '',
      invoice_date: inv.invoice_date || '',
      supplier_name: inv.supplier_name || '',
      customer_name: inv.customer_name || '',
      subtotal: inv.subtotal !== null ? String(inv.subtotal) : '',
      tax: inv.tax !== null ? String(inv.tax) : '',
      total: inv.total !== null ? String(inv.total) : '',
      currency: inv.currency || '',
      reason: '',
    });
    setLineItems(inv.line_items || []);
  };

  const loadAll = async () => {
    if (!id) return;
    try {
      setError(null);
      const [detail, extracted] = await Promise.all([
        api.getDocument(id),
        api.getDocumentText(id),
      ]);
      setDoc(detail);
      setTexts(extracted);
      if (detail.invoices.length > 0) {
        const idx = Math.min(selectedInvoiceIdx, detail.invoices.length - 1);
        syncFormWithInvoice(detail.invoices[idx]);
      }
      if (['.pdf', '.jpg', '.jpeg', '.png'].includes(detail.file_extension.toLowerCase())) {
        try {
          const url = await api.fetchFileBlobUrl(id);
          setPreviewUrl(url);
        } catch {
          // Preview optional
        }
      }
    } catch (err: any) {
      setError(err?.response?.data?.detail || err?.message || 'Failed to load document.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAll();
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [id]);

  const handleSaveCorrections = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!id || !doc) return;
    const inv = doc.invoices[selectedInvoiceIdx];
    if (!inv) return;

    setSaving(true);
    setMessage(null);
    setError(null);
    try {
      const updated = await api.applyCorrections(id, {
        invoice_id: inv.id,
        invoice_number: form.invoice_number || null,
        invoice_date: form.invoice_date || null,
        supplier_name: form.supplier_name || null,
        customer_name: form.customer_name || null,
        subtotal: form.subtotal !== '' ? Number(form.subtotal) : null,
        tax: form.tax !== '' ? Number(form.tax) : null,
        total: form.total !== '' ? Number(form.total) : null,
        currency: form.currency || null,
        line_items: lineItems,
        reason: form.reason || 'Manual dashboard review',
      });
      setDoc(updated);
      syncFormWithInvoice(updated.invoices[selectedInvoiceIdx]);
      setMessage('Corrections saved and financial validation re-evaluated.');
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to save corrections.');
    } finally {
      setSaving(false);
    }
  };

  const handleReprocess = async () => {
    if (!id) return;
    try {
      await api.reprocessDocument(id);
      setMessage('Document queued for reprocessing.');
      setTimeout(loadAll, 1500);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to reprocess.');
    }
  };

  if (loading) {
    return <div className="text-sm text-slate-500 py-10">Loading document details...</div>;
  }

  if (!doc) {
    return <div className="text-sm text-rose-600">{error || 'Document not found.'}</div>;
  }

  const activeInvoice = doc.invoices[selectedInvoiceIdx];
  const confidences = activeInvoice?.field_confidences || {};

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <Link
            to="/documents"
            className="p-2 rounded-lg bg-white border border-slate-200 text-slate-600 hover:bg-slate-50"
          >
            <ArrowLeft className="w-4 h-4" />
          </Link>
          <div>
            <h2 className="text-lg font-bold text-slate-900">{doc.original_filename}</h2>
            <div className="flex flex-wrap items-center gap-2 mt-1 text-xs text-slate-500">
              <span>{doc.file_extension.toUpperCase()}</span>
              <span>• {doc.page_count} page(s)</span>
              {doc.ocr_used && <span>• OCR Applied</span>}
              {doc.extraction_method && <span>• {doc.extraction_method}</span>}
              <StatusBadge status={doc.processing_status} />
              <StatusBadge status={doc.validation_status} />
            </div>
          </div>
        </div>
        <button
          onClick={handleReprocess}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-white border border-slate-200 rounded-lg text-slate-700 hover:bg-slate-50"
        >
          <RotateCw className="w-3.5 h-3.5" />
          Reprocess Document
        </button>
      </div>

      {doc.error_message && (
        <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-700">
          <strong>Processing Error:</strong> {doc.error_message}
        </div>
      )}
      {message && (
        <div className="p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-xs text-emerald-700 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4" />
          {message}
        </div>
      )}
      {error && (
        <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-700">
          {error}
        </div>
      )}

      {/* Validation Issues Banner */}
      {doc.validation_errors.length > 0 && (
        <div className="bg-white rounded-xl border border-amber-200 p-4 space-y-2">
          <h3 className="text-xs font-bold uppercase text-amber-800">
            Financial Validation Findings ({doc.validation_errors.length})
          </h3>
          <div className="space-y-2">
            {doc.validation_errors.map((ve) => (
              <div
                key={ve.id}
                className="flex flex-wrap items-center justify-between gap-2 text-xs p-2.5 rounded-lg bg-amber-50/70 border border-amber-100"
              >
                <div>
                  <span className="font-mono font-semibold text-slate-800">{ve.error_code}</span>{' '}
                  <span className="text-slate-600">({ve.field_name})</span>: {ve.description}
                </div>
                <StatusBadge status={ve.severity} />
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Split Workspace: Preview + Editor */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Left: Original Document Preview */}
        <div className="lg:col-span-5 bg-white rounded-xl border border-slate-200 p-4 flex flex-col">
          <h3 className="text-sm font-semibold text-slate-900 mb-3">Original Document Preview</h3>
          {previewUrl ? (
            doc.file_extension.toLowerCase() === '.pdf' ? (
              <iframe
                src={previewUrl}
                title="PDF Preview"
                className="w-full h-[560px] rounded-lg border border-slate-200"
              />
            ) : (
              <img
                src={previewUrl}
                alt={doc.original_filename}
                className="w-full max-h-[560px] object-contain rounded-lg border border-slate-200 bg-slate-50"
              />
            )
          ) : (
            <div className="flex-1 min-h-[240px] flex items-center justify-center bg-slate-50 rounded-lg border border-dashed border-slate-200 text-xs text-slate-500 p-6 text-center">
              Visual preview is available for PDF, JPG, and PNG files. Check the Extracted Text tab for{' '}
              {doc.file_extension.toUpperCase()} content.
            </div>
          )}
        </div>

        {/* Right: Tabs for Extracted Invoice / Text / Audit */}
        <div className="lg:col-span-7 bg-white rounded-xl border border-slate-200 p-5">
          <div className="flex items-center justify-between border-b border-slate-200 pb-3 mb-4">
            <div className="flex gap-2">
              {(['fields', 'text', 'history'] as const).map((tab) => (
                <button
                  key={tab}
                  onClick={() => setActiveTab(tab)}
                  className={`px-3 py-1.5 text-xs font-semibold rounded-lg ${
                    activeTab === tab
                      ? 'bg-blue-50 text-blue-700'
                      : 'text-slate-600 hover:bg-slate-100'
                  }`}
                >
                  {tab === 'fields'
                    ? 'Extracted Invoice & Edit'
                    : tab === 'text'
                    ? `Extracted Text (${texts.length})`
                    : `Audit & Corrections (${doc.processing_history.length})`}
                </button>
              ))}
            </div>
            {doc.invoices.length > 1 && (
              <select
                value={selectedInvoiceIdx}
                onChange={(e) => {
                  const idx = Number(e.target.value);
                  setSelectedInvoiceIdx(idx);
                  syncFormWithInvoice(doc.invoices[idx]);
                }}
                className="px-2 py-1 text-xs border border-slate-200 rounded-md"
              >
                {doc.invoices.map((inv, idx) => (
                  <option key={inv.id} value={idx}>
                    Record #{idx + 1}: {inv.invoice_number || inv.row_reference || 'Invoice'}
                  </option>
                ))}
              </select>
            )}
          </div>

          {activeTab === 'fields' && (
            <>
              {activeInvoice ? (
                <form onSubmit={handleSaveCorrections} className="space-y-4">
                  <div className="text-[11px] text-slate-500 flex items-center justify-between bg-slate-50 px-3 py-2 rounded-lg">
                    <span>
                      Extractor: <strong>{activeInvoice.extraction_provider}</strong> (
                      {activeInvoice.extraction_model || 'default'})
                    </span>
                    {activeInvoice.is_manually_corrected && (
                      <span className="text-blue-700 font-semibold">Manually Corrected</span>
                    )}
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                    {[
                      { key: 'invoice_number', label: 'Invoice Number' },
                      { key: 'invoice_date', label: 'Invoice Date (YYYY-MM-DD)' },
                      { key: 'supplier_name', label: 'Supplier Name' },
                      { key: 'customer_name', label: 'Customer Name' },
                      { key: 'subtotal', label: 'Subtotal' },
                      { key: 'tax', label: 'Tax' },
                      { key: 'total', label: 'Total Amount' },
                      { key: 'currency', label: 'Currency' },
                    ].map(({ key, label }) => {
                      const conf = confidences[key];
                      return (
                        <div key={key}>
                          <div className="flex justify-between mb-1">
                            <label className="font-medium text-slate-700">{label}</label>
                            {conf !== undefined && (
                              <span
                                className={`text-[10px] font-mono ${
                                  conf >= 0.8
                                    ? 'text-emerald-600'
                                    : conf >= 0.6
                                    ? 'text-amber-600'
                                    : 'text-rose-600'
                                }`}
                              >
                                conf {(conf * 100).toFixed(0)}%
                              </span>
                            )}
                          </div>
                          <input
                            type="text"
                            aria-label={label}
                            value={(form as any)[key]}
                            onChange={(e) => setForm({ ...form, [key]: e.target.value })}
                            className="w-full px-3 py-1.5 border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                          />
                        </div>
                      );
                    })}
                  </div>

                  {/* Line Items */}
                  <div>
                    <div className="flex items-center justify-between mb-2">
                      <span className="text-xs font-semibold text-slate-700">
                        Line Items ({lineItems.length})
                      </span>
                    </div>
                    {lineItems.length > 0 ? (
                      <div className="border border-slate-200 rounded-lg overflow-hidden">
                        <table className="w-full text-xs text-left">
                          <thead className="bg-slate-50 border-b border-slate-200 text-slate-600">
                            <tr>
                              <th className="px-2.5 py-2">Description</th>
                              <th className="px-2.5 py-2 w-20">Qty</th>
                              <th className="px-2.5 py-2 w-24">Unit Price</th>
                              <th className="px-2.5 py-2 w-24">Amount</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-slate-100">
                            {lineItems.map((li, idx) => (
                              <tr key={idx}>
                                <td className="p-1.5">
                                  <input
                                    type="text"
                                    value={li.description}
                                    onChange={(e) => {
                                      const copy = [...lineItems];
                                      copy[idx] = { ...copy[idx], description: e.target.value };
                                      setLineItems(copy);
                                    }}
                                    className="w-full px-2 py-1 border border-slate-200 rounded"
                                  />
                                </td>
                                <td className="p-1.5">
                                  <input
                                    type="number"
                                    step="any"
                                    value={li.quantity ?? ''}
                                    onChange={(e) => {
                                      const copy = [...lineItems];
                                      copy[idx] = {
                                        ...copy[idx],
                                        quantity: e.target.value ? Number(e.target.value) : null,
                                      };
                                      setLineItems(copy);
                                    }}
                                    className="w-full px-2 py-1 border border-slate-200 rounded"
                                  />
                                </td>
                                <td className="p-1.5">
                                  <input
                                    type="number"
                                    step="any"
                                    value={li.unit_price ?? ''}
                                    onChange={(e) => {
                                      const copy = [...lineItems];
                                      copy[idx] = {
                                        ...copy[idx],
                                        unit_price: e.target.value ? Number(e.target.value) : null,
                                      };
                                      setLineItems(copy);
                                    }}
                                    className="w-full px-2 py-1 border border-slate-200 rounded"
                                  />
                                </td>
                                <td className="p-1.5">
                                  <input
                                    type="number"
                                    step="any"
                                    value={li.amount ?? ''}
                                    onChange={(e) => {
                                      const copy = [...lineItems];
                                      copy[idx] = {
                                        ...copy[idx],
                                        amount: e.target.value ? Number(e.target.value) : null,
                                      };
                                      setLineItems(copy);
                                    }}
                                    className="w-full px-2 py-1 border border-slate-200 rounded"
                                  />
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    ) : (
                      <div className="text-xs text-slate-400">No line items extracted.</div>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-slate-100">
                    <input
                      type="text"
                      placeholder="Correction note (optional)"
                      value={form.reason}
                      onChange={(e) => setForm({ ...form, reason: e.target.value })}
                      className="flex-1 min-w-[200px] px-3 py-1.5 text-xs border border-slate-200 rounded-lg"
                    />
                    <button
                      type="submit"
                      disabled={saving}
                      className="inline-flex items-center gap-1.5 px-4 py-2 bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold rounded-lg disabled:opacity-50"
                    >
                      <Save className="w-3.5 h-3.5" />
                      {saving ? 'Saving...' : 'Save Corrections'}
                    </button>
                  </div>
                </form>
              ) : (
                <div className="text-xs text-slate-500 py-6">
                  No invoice records were extracted from this document.
                </div>
              )}
            </>
          )}

          {activeTab === 'text' && (
            <div className="space-y-3 max-h-[540px] overflow-y-auto">
              {texts.map((seg) => (
                <div key={seg.id} className="border border-slate-200 rounded-lg p-3">
                  <div className="flex items-center justify-between text-[11px] text-slate-500 mb-2">
                    <span className="font-semibold text-slate-700">
                      {seg.sheet_name ? `Sheet: ${seg.sheet_name}` : `Page ${seg.page_number}`} (
                      {seg.extraction_source})
                    </span>
                    {seg.ocr_confidence !== null && (
                      <span>OCR confidence: {(seg.ocr_confidence * 100).toFixed(1)}%</span>
                    )}
                  </div>
                  <pre className="text-xs font-mono whitespace-pre-wrap text-slate-700 bg-slate-50 p-2.5 rounded">
                    {seg.raw_text || '(empty)'}
                  </pre>
                </div>
              ))}
            </div>
          )}

          {activeTab === 'history' && (
            <div className="space-y-4 max-h-[540px] overflow-y-auto">
              <div>
                <h4 className="text-xs font-semibold text-slate-700 mb-2">Manual Corrections</h4>
                {doc.manual_corrections.length > 0 ? (
                  <div className="divide-y divide-slate-100 border border-slate-200 rounded-lg text-xs">
                    {doc.manual_corrections.map((mc) => (
                      <div key={mc.id} className="p-2.5 flex justify-between gap-2">
                        <div>
                          <span className="font-semibold">{mc.field_name}</span>:{' '}
                          <span className="line-through text-slate-400">{mc.previous_value ?? 'null'}</span>{' '}
                          &rarr; <span className="text-emerald-700 font-medium">{mc.new_value ?? 'null'}</span>
                        </div>
                        <span className="text-slate-400">
                          {new Date(mc.created_at).toLocaleString()}
                        </span>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="text-xs text-slate-400">No manual corrections recorded.</div>
                )}
              </div>

              <div>
                <h4 className="text-xs font-semibold text-slate-700 mb-2">Processing Logs</h4>
                <div className="divide-y divide-slate-100 border border-slate-200 rounded-lg text-xs">
                  {doc.processing_history.map((ph) => (
                    <div key={ph.id} className="p-2.5 flex items-start justify-between gap-2">
                      <div>
                        <span className="font-mono font-semibold text-slate-700">{ph.stage}</span>:{' '}
                        <span className="text-slate-600">{ph.message}</span>
                      </div>
                      <StatusBadge status={ph.status} />
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
