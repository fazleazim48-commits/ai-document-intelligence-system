import React, { useRef, useState } from 'react';
import { CheckCircle2, FileUp, Loader2, Sparkles, UploadCloud, XCircle } from 'lucide-react';
import { api } from '../services/api';
import type { UploadResponse } from '../types';

interface UploadDropzoneProps {
  onUploadComplete?: () => void;
}

export const UploadDropzone: React.FC<UploadDropzoneProps> = ({ onUploadComplete }) => {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [dragging, setDragging] = useState(false);
  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [allowDuplicates, setAllowDuplicates] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [progress, setProgress] = useState(0);
  const [result, setResult] = useState<UploadResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleFiles = (fileList: FileList | null) => {
    if (!fileList) return;
    setSelectedFiles(Array.from(fileList));
    setResult(null);
    setError(null);
  };

  const handleUpload = async () => {
    if (selectedFiles.length === 0) return;
    setUploading(true);
    setProgress(0);
    setError(null);
    setResult(null);
    try {
      const resp = await api.uploadDocuments(selectedFiles, allowDuplicates, setProgress);
      setResult(resp);
      setSelectedFiles([]);
      if (onUploadComplete) onUploadComplete();
    } catch (err: any) {
      const detail = err?.response?.data?.detail;
      setError(
        typeof detail === 'string'
          ? detail
          : detail?.message || err?.message || 'Upload failed.'
      );
    } finally {
      setUploading(false);
    }
  };

  const handleLoadDemoSamples = async () => {
    setUploading(true);
    setProgress(100);
    setError(null);
    setResult(null);
    try {
      const resp = await api.loadDemoSamples();
      setResult(resp);
      if (onUploadComplete) onUploadComplete();
    } catch (err: any) {
      setError(err?.response?.data?.detail || err?.message || 'Failed to load demo samples.');
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
        <div className="text-xs text-slate-600">
          Upload your own files or click to ingest the built-in multi-format demo pack (Digital PDF, Scanned OCR PDF, PNG, Excel, CSV, Math Error &amp; Corrupted PDF).
        </div>
        <button
          type="button"
          disabled={uploading}
          onClick={handleLoadDemoSamples}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold rounded-lg disabled:opacity-50 shrink-0"
        >
          <Sparkles className="w-3.5 h-3.5" />
          Load Demo Sample Files
        </button>
      </div>
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          handleFiles(e.dataTransfer.files);
        }}
        onClick={() => inputRef.current?.click()}
        className={`border-2 border-dashed rounded-xl p-6 text-center cursor-pointer transition-colors ${
          dragging
            ? 'border-blue-500 bg-blue-50/50'
            : 'border-slate-300 hover:border-blue-400 hover:bg-slate-50'
        }`}
      >
        <input
          ref={inputRef}
          type="file"
          multiple
          accept=".pdf,.jpg,.jpeg,.png,.tiff,.tif,.xlsx,.xls,.csv"
          className="hidden"
          data-testid="file-upload-input"
          onChange={(e) => handleFiles(e.target.files)}
        />
        <UploadCloud className="w-9 h-9 text-blue-600 mx-auto mb-2" />
        <p className="text-sm font-semibold text-slate-800">
          Drag & drop financial documents here, or click to browse
        </p>
        <p className="text-xs text-slate-500 mt-1">
          Supports multi-file upload: PDF (digital & scanned), JPG, JPEG, PNG, TIFF, XLSX, XLS, CSV (max 50 MB each)
        </p>
      </div>

      {selectedFiles.length > 0 && (
        <div className="mt-4 space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-700">
              {selectedFiles.length} file(s) selected
            </span>
            <label className="flex items-center gap-2 text-xs text-slate-600 cursor-pointer">
              <input
                type="checkbox"
                checked={allowDuplicates}
                onChange={(e) => setAllowDuplicates(e.target.checked)}
                className="rounded border-slate-300 text-blue-600"
              />
              Allow identical file re-upload
            </label>
          </div>
          <ul className="max-h-36 overflow-y-auto divide-y divide-slate-100 border border-slate-200 rounded-lg text-xs">
            {selectedFiles.map((f, idx) => (
              <li key={idx} className="px-3 py-2 flex items-center justify-between">
                <span className="font-medium text-slate-700 truncate">{f.name}</span>
                <span className="text-slate-400 ml-3 shrink-0">
                  {(f.size / 1024).toFixed(1)} KB
                </span>
              </li>
            ))}
          </ul>

          {uploading && (
            <div className="w-full bg-slate-100 rounded-full h-2 overflow-hidden">
              <div
                className="bg-blue-600 h-2 transition-all"
                style={{ width: `${progress}%` }}
              />
            </div>
          )}

          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setSelectedFiles([])}
              className="px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-100 rounded-lg"
            >
              Clear
            </button>
            <button
              type="button"
              disabled={uploading}
              onClick={handleUpload}
              className="inline-flex items-center gap-2 px-4 py-1.5 bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold rounded-lg disabled:opacity-50"
            >
              {uploading ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  Uploading ({progress}%)
                </>
              ) : (
                <>
                  <FileUp className="w-3.5 h-3.5" />
                  Upload & Process
                </>
              )}
            </button>
          </div>
        </div>
      )}

      {error && (
        <div className="mt-4 p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-700 flex items-center gap-2">
          <XCircle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {result && (
        <div className="mt-4 p-3 rounded-lg bg-slate-50 border border-slate-200 text-xs space-y-2">
          <div className="font-semibold text-slate-800 flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 text-emerald-600" />
            Queued: {result.uploaded_count} | Duplicates skipped: {result.duplicate_count} | Rejected:{' '}
            {result.rejected_count}
          </div>
          <ul className="space-y-1">
            {result.items.map((item, idx) => (
              <li key={idx} className="text-slate-600 flex justify-between gap-2">
                <span className="font-medium truncate">{item.filename}</span>
                <span className="shrink-0 text-slate-500">
                  {item.status}: {item.message}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
};
