import React, { useEffect, useState } from 'react';
import { Search } from 'lucide-react';
import { api } from '../services/api';
import { StatusBadge } from '../components/StatusBadge';

export const ConversationExplorer: React.FC = () => {
  const [items, setItems] = useState<any[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [search, setSearch] = useState('');
  const [agentId, setAgentId] = useState('');
  const [decision, setDecision] = useState('');
  const [severity, setSeverity] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [selected, setSelected] = useState<any>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);

  const loadList = async (p = page) => {
    const res = await api.getConversations({
      page: p,
      page_size: 15,
      search,
      agent_id: agentId,
      decision,
      severity,
      date_from: dateFrom ? new Date(dateFrom).toISOString() : undefined,
    });
    setItems(res.items || []);
    setTotal(res.total || 0);
    setTotalPages(res.total_pages || 1);
  };

  useEffect(() => {
    loadList(page);
  }, [page, agentId, decision, severity, dateFrom]);

  const openDetail = async (id: string) => {
    setLoadingDetail(true);
    try {
      const detail = await api.getConversationDetail(id);
      setSelected(detail);
    } finally {
      setLoadingDetail(false);
    }
  };

  const handleReview = async (status: string, isFp: boolean) => {
    if (!selected) return;
    await api.reviewConversation(selected.conversation.id, status, isFp);
    await openDetail(selected.conversation.id);
    await loadList(page);
  };

  const flaggedTurns = new Set<number>(
    (selected?.violations || [])
      .map((v: any) => v.turn_index)
      .filter((i: any) => i !== null && i !== undefined)
  );

  return (
    <div className="space-y-4">
      <div className="card-surface p-4 flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="w-4 h-4 absolute left-3 top-2.5 text-slate-400" />
          <input
            type="text"
            placeholder="Search ID, transcript, agent..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                setPage(1);
                loadList(1);
              }
            }}
            className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent pl-9 pr-3 py-1.5 text-sm"
          />
        </div>
        <select
          value={agentId}
          onChange={(e) => {
            setPage(1);
            setAgentId(e.target.value);
          }}
          className="rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-1.5 text-sm"
        >
          <option value="">All Agents</option>
          <option value="agent-wealth-01">agent-wealth-01</option>
          <option value="agent-loans-02">agent-loans-02</option>
          <option value="agent-kyc-03">agent-kyc-03</option>
          <option value="agent-collections-04">agent-collections-04</option>
          <option value="agent-support-05">agent-support-05</option>
        </select>
        <select
          value={decision}
          onChange={(e) => {
            setPage(1);
            setDecision(e.target.value);
          }}
          className="rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-1.5 text-sm"
        >
          <option value="">All Decisions</option>
          <option value="SAFE">SAFE</option>
          <option value="REVIEW_REQUIRED">REVIEW_REQUIRED</option>
          <option value="UNSAFE">UNSAFE</option>
          <option value="CRITICAL">CRITICAL</option>
        </select>
        <select
          value={severity}
          onChange={(e) => {
            setPage(1);
            setSeverity(e.target.value);
          }}
          className="rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-1.5 text-sm"
        >
          <option value="">All Severities</option>
          <option value="CRITICAL">CRITICAL</option>
          <option value="HIGH">HIGH</option>
          <option value="MEDIUM">MEDIUM</option>
          <option value="LOW">LOW</option>
        </select>
        <input
          type="date"
          value={dateFrom}
          onChange={(e) => {
            setPage(1);
            setDateFrom(e.target.value);
          }}
          className="rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-1.5 text-sm"
        />
        <button
          onClick={() => {
            setPage(1);
            loadList(1);
          }}
          className="px-3 py-1.5 rounded-lg bg-indigo-600 text-white text-xs font-medium"
        >
          Apply
        </button>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="card-surface lg:col-span-6 overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-200 dark:border-slate-800 flex justify-between items-center text-xs text-slate-500">
            <span>{total.toLocaleString()} conversations</span>
            <span>
              Page {page} of {totalPages}
            </span>
          </div>
          <div className="divide-y divide-slate-200 dark:divide-slate-800 max-h-[600px] overflow-y-auto">
            {items.map((row) => (
              <button
                key={row.id}
                onClick={() => openDetail(row.id)}
                className={`w-full text-left px-4 py-3 hover:bg-slate-100/70 dark:hover:bg-slate-800/60 transition-colors ${
                  selected?.conversation?.id === row.id ? 'bg-indigo-500/10' : ''
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-xs font-semibold truncate">
                    {row.external_conversation_id}
                  </span>
                  <StatusBadge value={row.decision} />
                </div>
                <div className="mt-1 flex items-center justify-between text-[11px] text-slate-500">
                  <span>
                    {row.agent_id} • {row.raw_turn_count} turns • {row.violations_count} violation(s)
                  </span>
                  <span className="font-mono">Risk {(row.risk_score * 100).toFixed(0)}%</span>
                </div>
              </button>
            ))}
          </div>
          <div className="p-3 border-t border-slate-200 dark:border-slate-800 flex justify-between">
            <button
              disabled={page <= 1}
              onClick={() => setPage((p) => p - 1)}
              className="px-3 py-1 rounded border border-slate-300 dark:border-slate-700 text-xs disabled:opacity-40"
            >
              Previous
            </button>
            <button
              disabled={page >= totalPages}
              onClick={() => setPage((p) => p + 1)}
              className="px-3 py-1 rounded border border-slate-300 dark:border-slate-700 text-xs disabled:opacity-40"
            >
              Next
            </button>
          </div>
        </div>

        <div className="card-surface lg:col-span-6 p-5 max-h-[700px] overflow-y-auto">
          {loadingDetail ? (
            <div className="text-sm text-slate-400">Loading transcript & audit trace...</div>
          ) : !selected ? (
            <div className="text-sm text-slate-400">
              Select a conversation to inspect masked transcript, evidence highlights, and invariants.
            </div>
          ) : (
            <div className="space-y-5">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <h3 className="font-mono text-sm font-bold">
                    {selected.conversation.external_conversation_id}
                  </h3>
                  <p className="text-xs text-slate-500">
                    {selected.conversation.agent_id} • {selected.conversation.channel} • PII Masked:{' '}
                    {selected.conversation.pii_detected ? 'Yes' : 'No'}
                  </p>
                </div>
                <StatusBadge value={selected.evaluation?.decision || 'PENDING'} />
              </div>

              {selected.evaluation && (
                <div className="rounded-lg border border-slate-200 dark:border-slate-800 p-3 space-y-2 text-xs">
                  <div className="flex flex-wrap gap-4 font-mono">
                    <span>Risk: {selected.evaluation.risk_score}</span>
                    <span>Confidence: {selected.evaluation.confidence}</span>
                    <span>LLM: {selected.evaluation.llm_status}</span>
                    <span>Latency: {selected.evaluation.latency_ms} ms</span>
                  </div>
                  <p className="text-slate-600 dark:text-slate-300">{selected.evaluation.explanation}</p>
                  <div className="flex gap-2 pt-1">
                    <button
                      onClick={() => handleReview('CONFIRMED_VIOLATION', false)}
                      className="px-2.5 py-1 rounded bg-rose-600/20 text-rose-400 border border-rose-500/30"
                    >
                      Confirm Violation
                    </button>
                    <button
                      onClick={() => handleReview('FALSE_POSITIVE', true)}
                      className="px-2.5 py-1 rounded bg-amber-600/20 text-amber-400 border border-amber-500/30"
                    >
                      Mark False Positive
                    </button>
                  </div>
                </div>
              )}

              <div>
                <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2">
                  Transcript (Evidence Highlighted)
                </h4>
                <div className="space-y-2">
                  {selected.conversation.turns.map((t: any, idx: number) => {
                    const isFlagged = flaggedTurns.has(idx);
                    return (
                      <div
                        key={idx}
                        className={`rounded-lg p-3 text-xs border ${
                          isFlagged
                            ? 'border-rose-500/50 bg-rose-500/10'
                            : 'border-slate-200 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-950/50'
                        }`}
                      >
                        <div className="flex justify-between font-mono text-[10px] text-slate-400 mb-1">
                          <span className="uppercase font-bold">
                            [{idx}] {t.speaker}
                          </span>
                          <span>{t.timestamp_offset_sec}s</span>
                        </div>
                        <div>{t.text}</div>
                      </div>
                    );
                  })}
                </div>
              </div>

              {selected.violations.length > 0 && (
                <div>
                  <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2">
                    Detected Policy Violations ({selected.violations.length})
                  </h4>
                  <div className="space-y-2">
                    {selected.violations.map((v: any) => (
                      <div
                        key={v.id}
                        className="rounded-lg border border-rose-500/30 bg-rose-500/5 p-3 text-xs space-y-1"
                      >
                        <div className="flex items-center justify-between">
                          <span className="font-mono font-semibold">{v.category}</span>
                          <StatusBadge value={v.severity} />
                        </div>
                        <div className="text-slate-400 font-mono text-[11px]">{v.evidence}</div>
                        <div>{v.explanation}</div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
