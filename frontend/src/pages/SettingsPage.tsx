import React, { useEffect, useState } from 'react';
import { CheckCircle2, Key, Server } from 'lucide-react';
import { api, getStoredApiKey, setStoredApiKey } from '../services/api';

export const SettingsPage: React.FC = () => {
  const [apiKey, setApiKey] = useState(getStoredApiKey());
  const [saved, setSaved] = useState(false);
  const [health, setHealth] = useState<Record<string, any> | null>(null);

  const loadHealth = async () => {
    try {
      const h = await api.getHealth();
      setHealth(h);
    } catch {
      setHealth(null);
    }
  };

  useEffect(() => {
    loadHealth();
  }, []);

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault();
    setStoredApiKey(apiKey);
    setSaved(true);
    setTimeout(() => setSaved(false), 2500);
    loadHealth();
  };

  return (
    <div className="space-y-6 max-w-3xl">
      <div>
        <h2 className="text-xl font-bold text-slate-900">Settings & System Health</h2>
        <p className="text-sm text-slate-500">
          Configure API authentication key and inspect live backend extraction/OCR/queue capabilities.
        </p>
      </div>

      <form
        onSubmit={handleSave}
        className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-4"
      >
        <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
          <Key className="w-4 h-4 text-blue-600" />
          API Access Control
        </div>
        <div>
          <label className="block text-xs font-medium text-slate-600 mb-1">
            X-API-Key Header Value
          </label>
          <input
            type="password"
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
            className="w-full px-3 py-2 text-xs font-mono border border-slate-200 rounded-lg"
          />
        </div>
        <div className="flex items-center gap-3">
          <button
            type="submit"
            className="px-4 py-2 bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold rounded-lg"
          >
            Save API Key
          </button>
          {saved && (
            <span className="text-xs text-emerald-600 inline-flex items-center gap-1">
              <CheckCircle2 className="w-3.5 h-3.5" /> Saved
            </span>
          )}
        </div>
      </form>

      <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-3">
        <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
          <Server className="w-4 h-4 text-blue-600" />
          Backend Runtime Status (/api/health)
        </div>
        {health ? (
          <dl className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
            {Object.entries(health).map(([k, v]) => (
              <div key={k} className="p-3 rounded-lg bg-slate-50 border border-slate-100">
                <dt className="text-slate-500 font-medium">{k}</dt>
                <dd className="font-mono font-semibold text-slate-900 mt-0.5">{String(v)}</dd>
              </div>
            ))}
          </dl>
        ) : (
          <div className="text-xs text-rose-600">Unable to reach backend /api/health endpoint.</div>
        )}
      </div>
    </div>
  );
};
