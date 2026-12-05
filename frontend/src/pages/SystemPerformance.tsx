import React, { useEffect, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api } from '../services/api';

export const SystemPerformance: React.FC = () => {
  const [metrics, setMetrics] = useState<any>(null);

  const load = () => api.getSystemMetrics().then(setMetrics);

  useEffect(() => {
    load();
    const timer = setInterval(load, 5000);
    return () => clearInterval(timer);
  }, []);

  if (!metrics) return <div className="text-sm text-slate-400">Loading performance telemetry...</div>;

  const rt = metrics.realtime;
  const latencyChart = [
    { metric: 'API P50', ms: rt.api_p50_ms },
    { metric: 'API P95', ms: rt.api_p95_ms },
    { metric: 'API P99', ms: rt.api_p99_ms },
    { metric: 'Eval P50', ms: rt.eval_p50_ms },
    { metric: 'Eval P95', ms: rt.eval_p95_ms },
    { metric: 'Eval P99', ms: rt.eval_p99_ms },
  ];

  const cards = [
    { label: 'Requests / Sec', value: `${rt.rps} req/s`, sub: `Total requests: ${rt.total_requests}` },
    { label: 'Queue Depth', value: rt.queue_depth, sub: `DLQ depth: ${rt.dlq_depth} (${rt.queue_mode})` },
    { label: 'Worker Utilization', value: `${rt.worker_utilization}%`, sub: `${rt.active_workers}/${rt.total_workers} active workers` },
    { label: 'Error Rate', value: `${rt.error_rate}%`, sub: `Total 5xx: ${rt.total_errors}` },
    { label: 'API P95 Latency', value: `${rt.api_p95_ms} ms`, sub: `P99: ${rt.api_p99_ms} ms` },
    { label: 'Eval P95 Latency', value: `${rt.eval_p95_ms} ms`, sub: `Avg: ${rt.eval_avg_ms} ms` },
    { label: 'Database Ping', value: `${rt.db_ping_ms} ms`, sub: 'Connection pool responsive' },
    { label: 'Eval P99 Latency', value: `${rt.eval_p99_ms} ms`, sub: `P50: ${rt.eval_p50_ms} ms` },
  ];

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {cards.map((c) => (
          <div key={c.label} className="card-surface p-4">
            <div className="text-xs text-slate-500">{c.label}</div>
            <div className="text-2xl font-bold font-mono mt-1">{c.value}</div>
            <div className="text-[11px] text-slate-500 mt-1">{c.sub}</div>
          </div>
        ))}
      </div>

      <div className="card-surface p-5">
        <h3 className="text-sm font-semibold mb-4">API Ingestion vs Worker Evaluation Latency Percentiles (ms)</h3>
        <div className="h-72">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={latencyChart}>
              <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
              <XAxis dataKey="metric" tick={{ fontSize: 12 }} />
              <YAxis tick={{ fontSize: 11 }} />
              <Tooltip />
              <Bar dataKey="ms" fill="#6366f1" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  );
};
