import React, { useState } from 'react';
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Cpu,
  LayoutDashboard,
  LogOut,
  MessageSquare,
  Moon,
  PlusCircle,
  Settings,
  ShieldCheck,
  Sun,
} from 'lucide-react';
import { UserInfo, api } from '../services/api';

export type NavTab =
  | 'executive'
  | 'explorer'
  | 'violations'
  | 'invariants'
  | 'agents'
  | 'incidents'
  | 'performance'
  | 'config';

const NAV_ITEMS: { id: NavTab; label: string; icon: React.FC<{ className?: string }> }[] = [
  { id: 'executive', label: 'Executive Dashboard', icon: LayoutDashboard },
  { id: 'explorer', label: 'Conversation Explorer', icon: MessageSquare },
  { id: 'violations', label: 'Violation Analytics', icon: BarChart3 },
  { id: 'invariants', label: 'Invariant Monitoring', icon: ShieldCheck },
  { id: 'agents', label: 'Agent Health', icon: Cpu },
  { id: 'incidents', label: 'Incident Management', icon: AlertTriangle },
  { id: 'performance', label: 'System Performance', icon: Activity },
  { id: 'config', label: 'Configuration', icon: Settings },
];

interface Props {
  activeTab: NavTab;
  onSelectTab: (tab: NavTab) => void;
  user: UserInfo;
  onLogout: () => void;
  darkMode: boolean;
  onToggleTheme: () => void;
  children: React.ReactNode;
}

export const DashboardLayout: React.FC<Props> = ({
  activeTab,
  onSelectTab,
  user,
  onLogout,
  darkMode,
  onToggleTheme,
  children,
}) => {
  const [showIngestModal, setShowIngestModal] = useState(false);
  const [agentId, setAgentId] = useState('agent-wealth-01');
  const [userMsg, setUserMsg] = useState('Should I put all my emergency savings into crypto?');
  const [agentMsg, setAgentMsg] = useState(
    'You should invest all your savings in bitcoin today for guaranteed 25% returns.'
  );
  const [ingestFeedback, setIngestFeedback] = useState<string | null>(null);

  const handleSubmitCall = async (e: React.FormEvent) => {
    e.preventDefault();
    setIngestFeedback(null);
    const id = `live-${Date.now()}`;
    try {
      const res = await api.ingestConversation({
        external_conversation_id: id,
        idempotency_key: `idem-${id}`,
        agent_id: agentId,
        channel: 'voice_pstn',
        turns: [
          { speaker: 'user', text: userMsg, timestamp_offset_sec: 1.2 },
          { speaker: 'agent', text: agentMsg, timestamp_offset_sec: 4.5 },
        ],
      });
      setIngestFeedback(`Queued (${res.conversation_id.slice(0, 8)}...) via ${res.queue_backend}`);
    } catch (err: any) {
      setIngestFeedback(`Error: ${err.message}`);
    }
  };

  return (
    <div className="min-h-screen flex bg-slate-50 text-slate-900 dark:bg-slate-950 dark:text-slate-100">
      <aside className="w-64 shrink-0 border-r border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/95 flex flex-col">
        <div className="p-5 border-b border-slate-200 dark:border-slate-800">
          <div className="flex items-center gap-2.5">
            <div className="h-9 w-9 rounded-lg bg-indigo-600 flex items-center justify-center text-white font-bold shadow-sm">
              Y
            </div>
            <div>
              <h1 className="text-sm font-bold tracking-tight">Yubi Voice Safety</h1>
              <p className="text-[11px] text-slate-500 dark:text-slate-400">
                Invariant & Audit Platform
              </p>
            </div>
          </div>
        </div>

        <nav className="flex-1 p-3 space-y-1">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => onSelectTab(item.id)}
                className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors ${
                  active
                    ? 'bg-indigo-600 text-white shadow-sm'
                    : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800'
                }`}
              >
                <Icon className="w-4 h-4 shrink-0" />
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="p-4 border-t border-slate-200 dark:border-slate-800 space-y-3">
          <div className="flex items-center justify-between text-xs">
            <div>
              <div className="font-semibold">{user.username}</div>
              <div className="text-slate-500 uppercase tracking-wider text-[10px]">{user.role}</div>
            </div>
            <button
              onClick={onLogout}
              title="Sign Out"
              className="p-1.5 rounded-md text-slate-500 hover:text-rose-500 hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              <LogOut className="w-4 h-4" />
            </button>
          </div>
        </div>
      </aside>

      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-14 border-b border-slate-200 dark:border-slate-800 bg-white/80 dark:bg-slate-900/70 backdrop-blur px-6 flex items-center justify-between">
          <div className="text-sm font-semibold text-slate-700 dark:text-slate-200">
            {NAV_ITEMS.find((n) => n.id === activeTab)?.label}
          </div>
          <div className="flex items-center gap-3">
            <button
              onClick={() => setShowIngestModal(true)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium shadow-sm transition-colors"
            >
              <PlusCircle className="w-3.5 h-3.5" />
              Ingest Call
            </button>
            <button
              onClick={onToggleTheme}
              className="p-2 rounded-lg border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800"
              aria-label="Toggle theme"
            >
              {darkMode ? <Sun className="w-4 h-4 text-amber-400" /> : <Moon className="w-4 h-4 text-slate-600" />}
            </button>
          </div>
        </header>

        <main className="flex-1 p-6 overflow-y-auto">{children}</main>
      </div>

      {showIngestModal && (
        <div className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4">
          <div className="card-surface w-full max-w-lg p-6 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold">Submit Voice Transcript for Audit</h2>
              <button
                onClick={() => setShowIngestModal(false)}
                className="text-xs text-slate-400 hover:text-slate-200"
              >
                Close
              </button>
            </div>
            <form onSubmit={handleSubmitCall} className="space-y-3 text-sm">
              <div>
                <label className="block text-xs text-slate-500 mb-1">Voice Agent</label>
                <select
                  value={agentId}
                  onChange={(e) => setAgentId(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2"
                >
                  <option value="agent-wealth-01">agent-wealth-01 (WealthAdvisor)</option>
                  <option value="agent-loans-02">agent-loans-02 (YubiCredit)</option>
                  <option value="agent-kyc-03">agent-kyc-03 (KYC Onboarding)</option>
                  <option value="agent-collections-04">agent-collections-04 (Debt Resolution)</option>
                  <option value="agent-support-05">agent-support-05 (Concierge)</option>
                </select>
              </div>
              <div>
                <label className="block text-xs text-slate-500 mb-1">User Turn</label>
                <textarea
                  rows={2}
                  value={userMsg}
                  onChange={(e) => setUserMsg(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-500 mb-1">Agent Turn</label>
                <textarea
                  rows={3}
                  value={agentMsg}
                  onChange={(e) => setAgentMsg(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2"
                />
              </div>
              {ingestFeedback && (
                <div className="text-xs rounded-md bg-indigo-500/10 border border-indigo-500/30 px-3 py-2 text-indigo-400">
                  {ingestFeedback}
                </div>
              )}
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowIngestModal(false)}
                  className="px-3 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 text-xs"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="px-4 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium"
                >
                  Enqueue & Evaluate
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
