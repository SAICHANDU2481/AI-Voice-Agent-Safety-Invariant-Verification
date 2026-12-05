import React, { useEffect, useState } from 'react';
import { Play } from 'lucide-react';
import { api } from '../services/api';
import { StatusBadge } from '../components/StatusBadge';

export const InvariantMonitoring: React.FC = () => {
  const [invariants, setInvariants] = useState<any[]>([]);
  const [history, setHistory] = useState<any[]>([]);
  const [running, setRunning] = useState(false);
  const [auditMsg, setAuditMsg] = useState<string | null>(null);

  const load = async () => {
    const [invRes, histRes] = await Promise.all([api.getInvariants(), api.getInvariantHistory()]);
    setInvariants(invRes.invariants || []);
    setHistory(histRes.history || []);
  };

  useEffect(() => {
    load();
  }, []);

  const triggerAudit = async () => {
    setRunning(true);
    setAuditMsg(null);
    try {
      const res = await api.runInvariantAudit();
      setAuditMsg(
        `Verified ${res.checked_evaluations} recent evaluations (${res.failures} failure(s)).`
      );
      await load();
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-base font-semibold">Executable Invariant Verification Registry</h2>
          <p className="text-xs text-slate-500">
            Independent deterministic checks executed on every safety evaluation and manual sweep.
          </p>
        </div>
        <button
          onClick={triggerAudit}
          disabled={running}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium disabled:opacity-60"
        >
          <Play className="w-3.5 h-3.5" />
          {running ? 'Running Audit...' : 'Run Live Invariant Audit'}
        </button>
      </div>

      {auditMsg && (
        <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-2 text-xs text-emerald-400">
          {auditMsg}
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {invariants.map((inv) => (
          <div key={inv.invariant_id} className="card-surface p-4 space-y-2">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <span className="font-mono text-xs font-bold text-indigo-400">{inv.invariant_id}</span>
                <span className="text-sm font-semibold">{inv.name}</span>
              </div>
              <StatusBadge value={inv.latest_status} />
            </div>
            <p className="text-xs text-slate-500 dark:text-slate-400">{inv.description}</p>
            <div className="rounded bg-slate-100 dark:bg-slate-950 p-2.5 text-[11px] font-mono space-y-1">
              <div>
                <span className="text-slate-400">Expected:</span> {inv.expected_condition}
              </div>
              <div>
                <span className="text-slate-400">Actual:</span> {inv.latest_actual_result}
              </div>
              <div>
                <span className="text-slate-400">Evidence:</span> {inv.latest_evidence}
              </div>
            </div>
            <div className="flex justify-between text-[11px] text-slate-500">
              <span>Total runs: {inv.total_runs}</span>
              <span>
                Failures: {inv.fail_count} • Reviews: {inv.review_count}
              </span>
            </div>
          </div>
        ))}
      </div>

      <div className="card-surface overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-200 dark:border-slate-800 text-sm font-semibold">
          Recent Invariant Execution History
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="bg-slate-100/70 dark:bg-slate-950/60 text-slate-500 text-left">
              <tr>
                <th className="px-4 py-2.5">Invariant</th>
                <th className="px-4 py-2.5">Status</th>
                <th className="px-4 py-2.5">Source</th>
                <th className="px-4 py-2.5">Result</th>
                <th className="px-4 py-2.5">Executed At</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
              {history.slice(0, 25).map((h) => (
                <tr key={h.id}>
                  <td className="px-4 py-2 font-mono font-semibold">{h.invariant_id}</td>
                  <td className="px-4 py-2">
                    <StatusBadge value={h.status} />
                  </td>
                  <td className="px-4 py-2 font-mono">{h.execution_source}</td>
                  <td className="px-4 py-2 max-w-md truncate">{h.actual_result}</td>
                  <td className="px-4 py-2 font-mono text-slate-500">
                    {new Date(h.executed_at).toLocaleString()}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
