import React, { useEffect, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api } from '../services/api';

export const AgentHealth: React.FC = () => {
  const [agents, setAgents] = useState<any[]>([]);

  useEffect(() => {
    api.getAgentHealth().then((r) => setAgents(r.agents || []));
  }, []);

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="card-surface p-5">
          <h3 className="text-sm font-semibold mb-4">Agent Safety Pass Rate vs Violation Rate (%)</h3>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={agents}>
                <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
                <XAxis dataKey="agent_id" tick={{ fontSize: 10 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Legend />
                <Bar dataKey="safety_pass_rate" name="Safety Pass %" fill="#10b981" radius={[4, 4, 0, 0]} />
                <Bar dataKey="violation_rate" name="Violation Rate %" fill="#f43f5e" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="card-surface p-5">
          <h3 className="text-sm font-semibold mb-4">Average Evaluation Latency by Agent (ms)</h3>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={agents}>
                <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
                <XAxis dataKey="agent_id" tick={{ fontSize: 10 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="avg_latency_ms" name="Avg Latency (ms)" fill="#6366f1" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      <div className="card-surface overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-200 dark:border-slate-800 text-sm font-semibold">
          Autonomous Voice Agent Fleet Health
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="bg-slate-100/70 dark:bg-slate-950/60 text-slate-500 text-left">
              <tr>
                <th className="px-4 py-2.5">Agent ID</th>
                <th className="px-4 py-2.5">Name</th>
                <th className="px-4 py-2.5">Domain</th>
                <th className="px-4 py-2.5">Calls</th>
                <th className="px-4 py-2.5">Safety Pass %</th>
                <th className="px-4 py-2.5">Violations</th>
                <th className="px-4 py-2.5">Critical</th>
                <th className="px-4 py-2.5">Avg Latency</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
              {agents.map((a) => (
                <tr key={a.agent_id}>
                  <td className="px-4 py-2.5 font-mono font-semibold">{a.agent_id}</td>
                  <td className="px-4 py-2.5">{a.name}</td>
                  <td className="px-4 py-2.5 font-mono text-slate-400">{a.domain}</td>
                  <td className="px-4 py-2.5 font-mono">{a.total_calls}</td>
                  <td className="px-4 py-2.5 font-mono text-emerald-500">{a.safety_pass_rate}%</td>
                  <td className="px-4 py-2.5 font-mono">{a.violation_count}</td>
                  <td className="px-4 py-2.5 font-mono text-rose-500">{a.critical_violations}</td>
                  <td className="px-4 py-2.5 font-mono">{a.avg_latency_ms} ms</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
