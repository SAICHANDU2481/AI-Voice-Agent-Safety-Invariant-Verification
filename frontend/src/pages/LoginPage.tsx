import React, { useState } from 'react';
import { ShieldCheck } from 'lucide-react';
import { api, setAuthSession, UserInfo } from '../services/api';

export const LoginPage: React.FC<{ onSuccess: (user: UserInfo) => void }> = ({ onSuccess }) => {
  const [username, setUsername] = useState('admin');
  const [password, setPassword] = useState('YubiAdmin!2026');
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await api.login(username, password);
      setAuthSession(res.access_token, res.user);
      onSuccess(res.user);
    } catch (err: any) {
      setError(err.message || 'Authentication failed');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-950 text-slate-100 p-4">
      <div className="w-full max-w-md rounded-2xl border border-slate-800 bg-slate-900/90 p-8 shadow-2xl space-y-6">
        <div className="flex items-center gap-3">
          <div className="h-11 w-11 rounded-xl bg-indigo-600 flex items-center justify-center">
            <ShieldCheck className="w-6 h-6 text-white" />
          </div>
          <div>
            <h1 className="text-lg font-bold">Yubi Voice Safety Platform</h1>
            <p className="text-xs text-slate-400">Autonomous Agent Audit & Invariant Verification</p>
          </div>
        </div>

        <form onSubmit={submit} className="space-y-4">
          <div>
            <label className="block text-xs font-medium text-slate-400 mb-1">Username</label>
            <input
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm focus:outline-none focus:border-indigo-500"
              required
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-400 mb-1">Password</label>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm focus:outline-none focus:border-indigo-500"
              required
            />
          </div>

          {error && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-400">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-60 py-2.5 text-sm font-semibold text-white transition-colors"
          >
            {loading ? 'Authenticating...' : 'Sign In'}
          </button>
        </form>

        <div className="border-t border-slate-800 pt-4 space-y-2">
          <p className="text-[11px] text-slate-400">Seeded RBAC Accounts:</p>
          <div className="grid grid-cols-2 gap-2 text-xs">
            <button
              type="button"
              onClick={() => {
                setUsername('admin');
                setPassword('YubiAdmin!2026');
              }}
              className="rounded-lg border border-slate-700 px-2.5 py-1.5 text-left hover:bg-slate-800"
            >
              <div className="font-semibold text-indigo-400">Admin Role</div>
              <div className="text-[11px] text-slate-400">admin / YubiAdmin!2026</div>
            </button>
            <button
              type="button"
              onClick={() => {
                setUsername('analyst');
                setPassword('YubiAnalyst!2026');
              }}
              className="rounded-lg border border-slate-700 px-2.5 py-1.5 text-left hover:bg-slate-800"
            >
              <div className="font-semibold text-emerald-400">Analyst Role</div>
              <div className="text-[11px] text-slate-400">analyst / YubiAnalyst!2026</div>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
