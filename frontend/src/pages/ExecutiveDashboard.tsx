import React, { useEffect, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api } from '../services/api';
import { StatusBadge } from '../components/StatusBadge';

const SEV_COLORS: Record<string, string> = {
  CRITICAL: '#f43f5e',
  HIGH: '#f97316',
  MEDIUM: '#f59e0b',
  LOW: '#38bdf8',
};

export const ExecutiveDashboard: React.FC = () => {
  const [exec, setExec] = useState<any>(null);
  const [viol, setViol] = useState<any>(null);
  const [invariants, setInvariants] = useState<any[]>([]);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    try {
      const [e, v, inv] = await Promise.all([
        api.getExecutiveSummary(),
        api.getViolationAnalytics(),
        api.getInvariants(),
      ]);
      setExec(e);
      setViol(v);
      setInvariants(inv.invariants || []);
      setError(null);
    } catch (err: any) {
      setError(err.message);
    }
  };

  useEffect(() => {
    load();
    const timer = setInterval(load, 8000);
    return () => clearInterval(timer);
  }, []);

  if (error) return <div className="text-rose-500 text-sm">Failed to load dashboard: {error}</div>;
  if (!exec) return <div className="text-sm text-slate-400">Loading real-time telemetry...</div>;

  const kpis = [
    { label: 'Total Calls Received', value: exec.total_calls.toLocaleString(), sub: 'Ingested conversations' },
    { label: 'Conversations Evaluated', value: exec.conversations_evaluated.toLocaleString(), sub: 'Completed audits' },
    { label: 'Pending Evaluations', value: exec.pending_evaluations.toLocaleString(), sub: `DLQ: ${exec.dlq_count}` },
    { label: 'Safety Pass Rate', value: `${exec.safety_pass_percentage}%`, sub: 'Verified SAFE share' },
    { label: 'Total Violations', value: exec.total_violations.toLocaleString(), sub: 'Policy breaches flagged' },
    { label: 'Critical Incidents', value: exec.critical_incidents.toLocaleString(), sub: `Open alerts: ${exec.open_alerts}` },
    { label: 'Avg Evaluation Latency', value: `${exec.avg_evaluation_latency_ms} ms`, sub: `API P95: ${exec.api_p95_latency_ms} ms` },
    { label: 'Processing Throughput', value: `${exec.processing_throughput_rps} req/s`, sub: 'Live sliding window' },
  ];

  const invPassCount = invariants.filter((i) => i.latest_status === 'PASS').length;

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {kpis.map((k) => (
          <div key={k.label} className="card-surface p-4">
            <div className="text-xs font-medium text-slate-500 dark:text-slate-400">{k.label}</div>
            <div className="mt-1.5 text-2xl font-bold font-mono tracking-tight">{k.value}</div>
            <div className="mt-1 text-[11px] text-slate-500">{k.sub}</div>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="card-surface p-5 lg:col-span-2">
          <h3 className="text-sm font-semibold mb-4">Top Policy Violation Categories</h3>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={(viol?.categories || []).slice(0, 7)} layout="vertical" margin={{ left: 30 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.25} />
                <XAxis type="number" tick={{ fontSize: 11 }} />
                <YAxis type="category" dataKey="category" width={170} tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="count" fill="#6366f1" radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="card-surface p-5">
          <h3 className="text-sm font-semibold mb-4">Severity Breakdown</h3>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={viol?.severities || []}
                  dataKey="count"
                  nameKey="severity"
                  innerRadius={48}
                  outerRadius={78}
                  paddingAngle={3}
                >
                  {(viol?.severities || []).map((entry: any) => (
                    <Cell key={entry.severity} fill={SEV_COLORS[entry.severity] || '#64748b'} />
                  ))}
                </Pie>
                <Tooltip />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      <div className="card-surface p-5">
        <div className="flex items-center justify-between mb-3">
          <h3 className="text-sm font-semibold">Deterministic Invariant Posture</h3>
          <span className="text-xs font-mono text-emerald-500">
            {invPassCount}/{invariants.length} PASSING
          </span>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
          {invariants.map((inv) => (
            <div
              key={inv.invariant_id}
              className="rounded-lg border border-slate-200 dark:border-slate-800 p-3 space-y-1.5"
            >
              <div className="flex items-center justify-between">
                <span className="font-mono text-xs font-bold">{inv.invariant_id}</span>
                <StatusBadge value={inv.latest_status} />
              </div>
              <div className="text-xs font-medium line-clamp-2">{inv.name}</div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
