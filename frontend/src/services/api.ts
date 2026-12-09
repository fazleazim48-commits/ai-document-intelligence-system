import axios from 'axios';
import type {
  AnalyticsResponse,
  DocumentComparisonResult,
  DocumentDetail,
  DocumentListResponse,
  ExtractedTextSegment,
  LineItem,
  ProcessingHistoryItem,
  SearchResponse,
  UploadResponse,
  ValidationIssue,
} from '../types';

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ||
  (import.meta.env.PROD ? '/api' : 'http://localhost:8000/api');
const DEFAULT_API_KEY = import.meta.env.VITE_DEFAULT_API_KEY || 'dev-api-key-change-me';

export function getStoredApiKey(): string {
  return localStorage.getItem('docintel_api_key') || DEFAULT_API_KEY;
}

export function setStoredApiKey(key: string): void {
  localStorage.setItem('docintel_api_key', key);
}

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 60000,
});

apiClient.interceptors.request.use((config) => {
  const apiKey = getStoredApiKey();
  if (apiKey) {
    config.headers['X-API-Key'] = apiKey;
  }
  return config;
});

export const api = {
  async getHealth() {
    const { data } = await apiClient.get('/health');
    return data;
  },

  async getAnalytics(): Promise<AnalyticsResponse> {
    const { data } = await apiClient.get('/analytics');
    return data;
  },

  async uploadDocuments(
    files: File[],
    allowDuplicates = false,
    onProgress?: (pct: number) => void
  ): Promise<UploadResponse> {
    const formData = new FormData();
    files.forEach((f) => formData.append('files', f));
    const { data } = await apiClient.post(
      `/documents/upload?allow_duplicates=${allowDuplicates}`,
      formData,
      {
        headers: { 'Content-Type': 'multipart/form-data' },
        onUploadProgress: (evt) => {
          if (onProgress && evt.total) {
            onProgress(Math.round((evt.loaded * 100) / evt.total));
          }
        },
      }
    );
    return data;
  },

  async loadDemoSamples(): Promise<UploadResponse> {
    const { data } = await apiClient.post('/documents/load-samples');
    return data;
  },

  async listDocuments(params: {
    page?: number;
    page_size?: number;
    processing_status?: string;
    validation_status?: string;
    file_type?: string;
    q?: string;
  }): Promise<DocumentListResponse> {
    const cleanParams = Object.fromEntries(
      Object.entries(params).filter(([, v]) => v !== undefined && v !== '')
    );
    const { data } = await apiClient.get('/documents', { params: cleanParams });
    return data;
  },

  async getDocument(documentId: string): Promise<DocumentDetail> {
    const { data } = await apiClient.get(`/documents/${documentId}`);
    return data;
  },

  async getDocumentStatus(documentId: string) {
    const { data } = await apiClient.get(`/documents/${documentId}/status`);
    return data;
  },

  async getDocumentText(documentId: string): Promise<ExtractedTextSegment[]> {
    const { data } = await apiClient.get(`/documents/${documentId}/text`);
    return data;
  },

  async fetchFileBlobUrl(documentId: string): Promise<string> {
    const response = await apiClient.get(`/documents/${documentId}/file`, {
      responseType: 'blob',
    });
    return URL.createObjectURL(response.data);
  },

  async applyCorrections(
    documentId: string,
    payload: {
      invoice_id?: string;
      invoice_number?: string | null;
      invoice_date?: string | null;
      supplier_name?: string | null;
      customer_name?: string | null;
      subtotal?: number | null;
      tax?: number | null;
      total?: number | null;
      currency?: string | null;
      line_items?: LineItem[];
      corrected_by?: string;
      reason?: string;
    }
  ): Promise<DocumentDetail> {
    const { data } = await apiClient.patch(`/documents/${documentId}/corrections`, payload);
    return data;
  },

  async reprocessDocument(documentId: string) {
    const { data } = await apiClient.post(`/documents/${documentId}/reprocess`);
    return data;
  },

  async compareDocuments(
    sourceDocumentId: string,
    referenceDocumentIds: string[]
  ): Promise<{ comparisons: DocumentComparisonResult[] }> {
    const { data } = await apiClient.post('/compare', {
      source_document_id: sourceDocumentId,
      reference_document_ids: referenceDocumentIds,
    });
    return data;
  },

  async listComparisons(): Promise<DocumentComparisonResult[]> {
    const { data } = await apiClient.get('/comparisons');
    return data;
  },

  async search(params: {
    q?: string;
    mode?: 'keyword' | 'semantic';
    processing_status?: string;
    validation_status?: string;
    supplier?: string;
    currency?: string;
    file_type?: string;
    date_from?: string;
    date_to?: string;
    min_amount?: string;
    max_amount?: string;
  }): Promise<SearchResponse> {
    const cleanParams = Object.fromEntries(
      Object.entries(params).filter(([, v]) => v !== undefined && v !== '')
    );
    const { data } = await apiClient.get('/search', { params: cleanParams });
    return data;
  },

  async listValidationIssues(params?: {
    severity?: string;
    validation_status?: string;
  }): Promise<ValidationIssue[]> {
    const cleanParams = Object.fromEntries(
      Object.entries(params || {}).filter(([, v]) => v !== undefined && v !== '')
    );
    const { data } = await apiClient.get('/validation', { params: cleanParams });
    return data;
  },

  async listProcessingHistory(): Promise<ProcessingHistoryItem[]> {
    const { data } = await apiClient.get('/history');
    return data;
  },
};
