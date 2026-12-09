import React from 'react';
import { describe, expect, it, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { DocumentsPage } from '../pages/DocumentsPage';
import { DocumentDetailPage } from '../pages/DocumentDetailPage';
import { ValidationCenterPage } from '../pages/ValidationCenterPage';
import { api } from '../services/api';

vi.mock('../services/api', () => ({
  getStoredApiKey: () => 'test-key',
  setStoredApiKey: vi.fn(),
  api: {
    listDocuments: vi.fn(),
    uploadDocuments: vi.fn(),
    getDocument: vi.fn(),
    getDocumentText: vi.fn(),
    fetchFileBlobUrl: vi.fn(),
    applyCorrections: vi.fn(),
    reprocessDocument: vi.fn(),
    listValidationIssues: vi.fn(),
  },
}));

describe('DocIntel Frontend Integration Tests', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('renders document list and supports multi-file upload interaction', async () => {
    (api.listDocuments as any).mockResolvedValue({
      items: [
        {
          id: 'doc-1',
          original_filename: 'invoice_alpha.pdf',
          file_extension: '.pdf',
          mime_type: 'application/pdf',
          file_size_bytes: 2048,
          page_count: 1,
          processing_status: 'COMPLETED',
          validation_status: 'VALID',
          error_message: null,
          processing_time_ms: 120,
          ocr_used: false,
          extraction_method: 'pdf_digital',
          invoice_number: 'INV-2026-001',
          supplier_name: 'ABC Limited',
          total_amount: 1150,
          currency: 'BDT',
          invoice_count: 1,
          error_count: 0,
          created_at: '2026-12-01T10:00:00Z',
          updated_at: '2026-12-01T10:00:05Z',
        },
      ],
      total: 1,
      page: 1,
      page_size: 15,
      total_pages: 1,
    });
    (api.uploadDocuments as any).mockResolvedValue({
      uploaded_count: 1,
      duplicate_count: 0,
      rejected_count: 0,
      items: [{ filename: 'new_inv.pdf', document_id: 'doc-2', status: 'QUEUED', duplicate_of: null, message: 'Queued' }],
    });

    render(
      <MemoryRouter>
        <DocumentsPage />
      </MemoryRouter>
    );

    expect(await screen.findByText('invoice_alpha.pdf')).toBeInTheDocument();
    expect(screen.getByText('INV-2026-001')).toBeInTheDocument();

    const fileInput = screen.getByTestId('file-upload-input') as HTMLInputElement;
    const testFile = new File(['%PDF-1.4 dummy'], 'new_inv.pdf', { type: 'application/pdf' });
    await userEvent.upload(fileInput, testFile);

    const uploadBtn = await screen.findByRole('button', { name: /Upload & Process/i });
    await userEvent.click(uploadBtn);

    await waitFor(() => {
      expect(api.uploadDocuments).toHaveBeenCalledTimes(1);
    });
    expect(await screen.findByText(/Queued: 1/i)).toBeInTheDocument();
  });

  it('displays validation issues in Validation Center', async () => {
    (api.listValidationIssues as any).mockResolvedValue([
      {
        id: 'err-1',
        document_id: 'doc-9',
        original_filename: 'bad_math.pdf',
        validation_status: 'NEEDS_REVIEW',
        invoice_id: 'inv-9',
        invoice_number: 'INV-ERR-9',
        supplier_name: 'Delta Corp',
        error_code: 'TOTAL_MISMATCH',
        field_name: 'total',
        expected_value: '1150.00',
        actual_value: '1200.00',
        description: 'Subtotal + Tax does not equal Total',
        severity: 'ERROR',
        is_resolved: false,
        created_at: '2026-12-01T10:00:00Z',
      },
    ]);

    render(
      <MemoryRouter>
        <ValidationCenterPage />
      </MemoryRouter>
    );

    expect(await screen.findByText('TOTAL_MISMATCH')).toBeInTheDocument();
    expect(screen.getByText('bad_math.pdf')).toBeInTheDocument();
  });

  it('allows manual correction and persists updated invoice values', async () => {
    const initialDoc = {
      id: 'doc-9',
      original_filename: 'bad_math.pdf',
      file_extension: '.pdf',
      mime_type: 'application/pdf',
      file_size_bytes: 1024,
      file_hash: 'abc123',
      page_count: 1,
      processing_status: 'NEEDS_REVIEW',
      validation_status: 'NEEDS_REVIEW',
      error_message: null,
      processing_time_ms: 90,
      ocr_used: false,
      extraction_method: 'pdf_digital',
      invoice_number: 'INV-ERR-9',
      supplier_name: 'Delta Corp',
      total_amount: 1200,
      currency: 'USD',
      invoice_count: 1,
      error_count: 1,
      created_at: '2026-12-01T10:00:00Z',
      updated_at: '2026-12-01T10:00:00Z',
      invoices: [
        {
          id: 'inv-9',
          document_id: 'doc-9',
          record_index: 0,
          sheet_name: null,
          row_reference: null,
          invoice_number: 'INV-ERR-9',
          invoice_date: '2026-12-01',
          supplier_name: 'Delta Corp',
          customer_name: 'Beta LLC',
          subtotal: 1000,
          tax: 150,
          total: 1200,
          currency: 'USD',
          extraction_provider: 'rule_based_fallback',
          extraction_model: 'rule-based-v1',
          field_confidences: { total: 0.85 },
          evidence: {},
          uncertain_fields: [],
          is_manually_corrected: false,
          line_items: [],
          created_at: '2026-12-01T10:00:00Z',
          updated_at: '2026-12-01T10:00:00Z',
        },
      ],
      validation_errors: [
        {
          id: 'err-1',
          document_id: 'doc-9',
          invoice_id: 'inv-9',
          error_code: 'TOTAL_MISMATCH',
          field_name: 'total',
          expected_value: '1150.00',
          actual_value: '1200.00',
          description: 'Mismatch',
          severity: 'ERROR',
          is_resolved: false,
          created_at: '2026-12-01T10:00:00Z',
        },
      ],
      processing_history: [],
      manual_corrections: [],
    };

    const correctedDoc = {
      ...initialDoc,
      processing_status: 'COMPLETED',
      validation_status: 'VALID',
      validation_errors: [],
      invoices: [
        {
          ...initialDoc.invoices[0],
          total: 1150,
          is_manually_corrected: true,
        },
      ],
    };

    (api.getDocument as any).mockResolvedValue(initialDoc);
    (api.getDocumentText as any).mockResolvedValue([]);
    (api.fetchFileBlobUrl as any).mockRejectedValue(new Error('skip'));
    (api.applyCorrections as any).mockResolvedValue(correctedDoc);

    render(
      <MemoryRouter initialEntries={['/documents/doc-9']}>
        <Routes>
          <Route path="/documents/:id" element={<DocumentDetailPage />} />
        </Routes>
      </MemoryRouter>
    );

    const totalInput = await screen.findByLabelText('Total Amount');
    expect(totalInput).toHaveValue('1200');

    await userEvent.clear(totalInput);
    await userEvent.type(totalInput, '1150');
    await userEvent.click(screen.getByRole('button', { name: /Save Corrections/i }));

    await waitFor(() => {
      expect(api.applyCorrections).toHaveBeenCalledWith(
        'doc-9',
        expect.objectContaining({ total: 1150 })
      );
    });
    expect(await screen.findByText(/Corrections saved/i)).toBeInTheDocument();
  });
});
