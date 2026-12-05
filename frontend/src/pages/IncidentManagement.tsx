import React, { useEffect, useState } from 'react';
import { api } from '../services/api';
import { StatusBadge } from '../components/StatusBadge';

export const IncidentManagement: React.FC = () => {
  const [incidents, setIncidents] = useState<any[]>([]);
  const [alerts, setAlerts] = useState<any[]>([]);
  const [statusFilter, setStatusFilter] = useState('');
  const [selected, setSelected] = useState<any>(null);
  const [notes, setNotes] = useState('');

  const load = async () => {
    const [incRes, altRes] = await Promise.all([api.getIncidents(statusFilter || undefined), api.getAlerts()]);
    setIncidents(incRes.incidents || []);
    setAlerts(altRes.alerts || []);
  };

  useEffect(() => {
    load();
  }, [statusFilter]);

  const ack = async (id: string) => {
    await api.acknowledgeIncident(id, notes || undefined);
    setNotes('');
    await load();
    setSelected(null);
  };

  const resolve = async (id: string) => {
    await api.resolveIncident(id, notes || 'Verified remediation and closed');
    setNotes('');
    await load();
    setSelected(null);
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h2 className="text-base font-semibold">Critical Safety Incidents & Alert Triage</h2>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-1.5 text-xs"
        >
          <option value="">All Statuses</option>
          <option value="OPEN">OPEN</option>
          <option value="ACKNOWLEDGED">ACKNOWLEDGED</option>
          <option value="RESOLVED">RESOLVED</option>
        </select>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="card-surface lg:col-span-7 divide-y divide-slate-200 dark:divide-slate-800 max-h-[600px] overflow-y-auto">
          {incidents.length === 0 ? (
            <div className="p-6 text-sm text-slate-400">No incidents matching filter.</div>
          ) : (
            incidents.map((inc) => (
              <div
                key={inc.id}
                onClick={() => setSelected(inc)}
                className={`p-4 cursor-pointer hover:bg-slate-100/60 dark:hover:bg-slate-800/50 ${
                  selected?.id === inc.id ? 'bg-indigo-500/10' : ''
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-sm font-semibold">{inc.title}</span>
                  <div className="flex items-center gap-2">
                    <StatusBadge value={inc.severity} />
                    <StatusBadge value={inc.status} />
                  </div>
                </div>
                <p className="mt-1 text-xs text-slate-500 line-clamp-2">{inc.description}</p>
                <div className="mt-2 text-[11px] font-mono text-slate-400 flex justify-between">
                  <span>Agent: {inc.agent_id}</span>
                  <span>{new Date(inc.created_at).toLocaleString()}</span>
                </div>
              </div>
            ))
          )}
        </div>

        <div className="card-surface lg:col-span-5 p-5 space-y-4">
          {selected ? (
            <>
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold">Incident Investigation</h3>
                <StatusBadge value={selected.status} />
              </div>
              <div className="text-xs space-y-2">
                <div>
                  <span className="text-slate-400">Title:</span> {selected.title}
                </div>
                <div>
                  <span className="text-slate-400">Conversation ID:</span>{' '}
                  <span className="font-mono">{selected.conversation_id}</span>
                </div>
                <div>
                  <span className="text-slate-400">Assigned To:</span>{' '}
                  {selected.assigned_to || 'Unassigned'}
                </div>
                <div className="rounded bg-slate-100 dark:bg-slate-950 p-3 text-slate-600 dark:text-slate-300">
                  {selected.description}
                </div>
                {selected.resolution_notes && (
                  <div className="rounded border border-emerald-500/30 bg-emerald-500/10 p-2.5">
                    Notes: {selected.resolution_notes}
                  </div>
                )}
              </div>

              {selected.status !== 'RESOLVED' && (
                <div className="space-y-3 pt-2 border-t border-slate-200 dark:border-slate-800">
                  <textarea
                    rows={2}
                    placeholder="Investigation / resolution notes..."
                    value={notes}
                    onChange={(e) => setNotes(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent p-2 text-xs"
                  />
                  <div className="flex gap-2">
                    {selected.status === 'OPEN' && (
                      <button
                        onClick={() => ack(selected.id)}
                        className="px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium"
                      >
                        Acknowledge
                      </button>
                    )}
                    <button
                      onClick={() => resolve(selected.id)}
                      className="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-medium"
                    >
                      Resolve Incident
                    </button>
                  </div>
                </div>
              )}
            </>
          ) : (
            <div className="text-sm text-slate-400">
              Select an incident to investigate, acknowledge, or resolve.
            </div>
          )}

          <div className="pt-4 border-t border-slate-200 dark:border-slate-800">
            <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2">
              Latest Critical Alerts ({alerts.length})
            </h4>
            <div className="space-y-2 max-h-48 overflow-y-auto">
              {alerts.slice(0, 8).map((a) => (
                <div key={a.id} className="text-xs rounded border border-slate-200 dark:border-slate-800 p-2">
                  <div className="flex justify-between font-medium">
                    <span className="truncate">{a.title}</span>
                    <StatusBadge value={a.status} />
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
