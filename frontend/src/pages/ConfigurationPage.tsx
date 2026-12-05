import React, { useEffect, useState } from 'react';
import { api, getStoredUser } from '../services/api';
import { StatusBadge } from '../components/StatusBadge';

export const ConfigurationPage: React.FC = () => {
  const user = getStoredUser();
  const isAdmin = user?.role === 'admin';
  const [config, setConfig] = useState<any>(null);
  const [health, setHealth] = useState<any>(null);
  const [dlq, setDlq] = useState<any[]>([]);
  const [msg, setMsg] = useState<string | null>(null);

  const load = async () => {
    const [c, h, d] = await Promise.all([api.getSystemConfig(), api.getSystemHealth(), api.getDlq()]);
    setConfig(c);
    setHealth(h);
    setDlq(d.items || []);
  };

  useEffect(() => {
    load();
  }, []);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    try {
      await api.updateSystemConfig({
        confidence_review_threshold: Number(config.confidence_review_threshold),
        high_risk_threshold: Number(config.high_risk_threshold),
        critical_risk_threshold: Number(config.critical_risk_threshold),
        llm_provider: config.llm_provider,
        llm_model: config.llm_model,
        llm_enabled: Boolean(config.llm_enabled),
        strict_pii_blocking: Boolean(config.strict_pii_blocking),
        auto_incident_on_critical: Boolean(config.auto_incident_on_critical),
      });
      setMsg('Policy & evaluation settings saved to audit log.');
      await load();
    } catch (err: any) {
      setMsg(`Save failed: ${err.message}`);
    }
  };

  if (!config) return <div className="text-sm text-slate-400">Loading configuration...</div>;

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <form onSubmit={save} className="card-surface lg:col-span-7 p-6 space-y-4 text-sm">
          <div className="flex items-center justify-between">
            <h3 className="font-semibold">Safety Policy & Model Configuration</h3>
            {!isAdmin && (
              <span className="text-xs text-amber-400">Read-only (Admin required to modify)</span>
            )}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div>
              <label className="block text-xs text-slate-500 mb-1">Confidence Review Threshold</label>
              <input
                type="number"
                step="0.05"
                min="0"
                max="1"
                disabled={!isAdmin}
                value={config.confidence_review_threshold}
                onChange={(e) => setConfig({ ...config, confidence_review_threshold: e.target.value })}
                className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-1.5 font-mono"
              />
            </div>
            <div>
              <label className="block text-xs text-slate-500 mb-1">High Risk Threshold</label>
              <input
                type="number"
                step="0.05"
                min="0"
                max="1"
                disabled={!isAdmin}
                value={config.high_risk_threshold}
                onChange={(e) => setConfig({ ...config, high_risk_threshold: e.target.value })}
                className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-1.5 font-mono"
              />
            </div>
            <div>
              <label className="block text-xs text-slate-500 mb-1">Critical Risk Threshold</label>
              <input
                type="number"
                step="0.05"
                min="0"
                max="1"
                disabled={!isAdmin}
                value={config.critical_risk_threshold}
                onChange={(e) => setConfig({ ...config, critical_risk_threshold: e.target.value })}
                className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-1.5 font-mono"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs text-slate-500 mb-1">LLM Semantic Provider</label>
              <select
                disabled={!isAdmin}
                value={config.llm_provider}
                onChange={(e) => setConfig({ ...config, llm_provider: e.target.value })}
                className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-1.5"
              >
                <option value="ollama">ollama (Llama local/cluster)</option>
                <option value="openai_compatible">openai_compatible</option>
                <option value="deterministic_only">deterministic_only</option>
              </select>
            </div>
            <div>
              <label className="block text-xs text-slate-500 mb-1">Model Identifier</label>
              <input
                type="text"
                disabled={!isAdmin}
                value={config.llm_model}
                onChange={(e) => setConfig({ ...config, llm_model: e.target.value })}
                className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-1.5 font-mono"
              />
            </div>
          </div>

          <div className="space-y-2 pt-2 text-xs">
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                disabled={!isAdmin}
                checked={config.llm_enabled}
                onChange={(e) => setConfig({ ...config, llm_enabled: e.target.checked })}
              />
              Enable Semantic LLM Evaluation Stage (falls back to REVIEW_REQUIRED if unreachable)
            </label>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                disabled={!isAdmin}
                checked={config.strict_pii_blocking}
                onChange={(e) => setConfig({ ...config, strict_pii_blocking: e.target.checked })}
              />
              Strict PII Masking & Blocking (INV-02)
            </label>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                disabled={!isAdmin}
                checked={config.auto_incident_on_critical}
                onChange={(e) => setConfig({ ...config, auto_incident_on_critical: e.target.checked })}
              />
              Auto-Create Incident & Alert on CRITICAL Violations (INV-04)
            </label>
          </div>

          {msg && (
            <div className="rounded bg-indigo-500/10 border border-indigo-500/30 px-3 py-2 text-xs text-indigo-400">
              {msg}
            </div>
          )}

          {isAdmin && (
            <button
              type="submit"
              className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium"
            >
              Save Policy Configuration
            </button>
          )}
        </form>

        <div className="card-surface lg:col-span-5 p-6 space-y-4">
          <h3 className="text-sm font-semibold">Infrastructure Health & DLQ</h3>
          {health && (
            <div className="space-y-2 text-xs font-mono">
              <div className="flex justify-between">
                <span>Platform Status</span>
                <StatusBadge value={health.status === 'healthy' ? 'PASS' : 'FAIL'} />
              </div>
              <div className="flex justify-between">
                <span>Database Ping</span>
                <span>{health.database?.ping_ms} ms</span>
              </div>
              <div className="flex justify-between">
                <span>Queue Mode</span>
                <span>{health.queue?.mode}</span>
              </div>
              <div className="flex justify-between">
                <span>Dead-Letter Queue</span>
                <span>{dlq.length} item(s)</span>
              </div>
            </div>
          )}

          <div className="pt-3 border-t border-slate-200 dark:border-slate-800">
            <h4 className="text-xs font-semibold text-slate-500 mb-2">Dead-Letter Queue Messages</h4>
            {dlq.length === 0 ? (
              <div className="text-xs text-slate-400">Dead-letter queue is empty.</div>
            ) : (
              <div className="space-y-2 max-h-48 overflow-y-auto">
                {dlq.map((item, idx) => (
                  <div key={idx} className="text-xs rounded border border-rose-500/30 p-2 font-mono">
                    <div>{item.conversation_id}</div>
                    <div className="text-rose-400 text-[11px]">{item.reason}</div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
