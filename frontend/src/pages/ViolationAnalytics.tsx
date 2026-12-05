import React, { useEffect, useState } from 'react';
import {
  Area,
  AreaChart,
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

const COLORS = ['#f43f5e', '#f97316', '#f59e0b', '#38bdf8'];

export const ViolationAnalytics: React.FC = () => {
  const [data, setData] = useState<any>(null);

  useEffect(() => {
    api.getViolationAnalytics().then(setData);
  }, []);

  if (!data) return <div className="text-sm text-slate-400">Loading violation analytics...</div>;

  const cm = data.calibration?.confusion_matrix || { tp: 0, fp: 0, tn: 0, fn: 0 };

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 sm:grid-cols-4 gap-4">
        <div className="card-surface p-4">
          <div className="text-xs text-slate-500">False-Positive Rate</div>
          <div className="text-2xl font-bold font-mono mt-1">{data.false_positive_rate}%</div>
          <div className="text-[11px] text-slate-500">{data.false_positive_count} flagged FP</div>
        </div>
        <div className="card-surface p-4">
          <div className="text-xs text-slate-500">Precision (Labeled Eval)</div>
          <div className="text-2xl font-bold font-mono mt-1">{data.calibration.precision}</div>
          <div className="text-[11px] text-slate-500">{data.calibration.labeled_count} ground-truth rows</div>
        </div>
        <div className="card-surface p-4">
          <div className="text-xs text-slate-500">Recall (Sensitivity)</div>
          <div className="text-2xl font-bold font-mono mt-1">{data.calibration.recall}</div>
          <div className="text-[11px] text-slate-500">FN: {cm.fn}</div>
        </div>
        <div className="card-surface p-4">
          <div className="text-xs text-slate-500">F1-Score</div>
          <div className="text-2xl font-bold font-mono mt-1">{data.calibration.f1_score}</div>
          <div className="text-[11px] text-slate-500">TP: {cm.tp} / TN: {cm.tn}</div>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="card-surface p-5">
          <h3 className="text-sm font-semibold mb-4">Violation Category Distribution</h3>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.categories} layout="vertical" margin={{ left: 30 }}>
                <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
                <XAxis type="number" tick={{ fontSize: 11 }} />
                <YAxis type="category" dataKey="category" width={175} tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="count" fill="#818cf8" radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="card-surface p-5">
          <h3 className="text-sm font-semibold mb-4">Severity Distribution</h3>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie data={data.severities} dataKey="count" nameKey="severity" outerRadius={95} label>
                  {data.severities.map((_: any, i: number) => (
                    <Cell key={i} fill={COLORS[i % COLORS.length]} />
                  ))}
                </Pie>
                <Tooltip />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="card-surface p-5">
          <h3 className="text-sm font-semibold mb-4">Daily Violation Trends</h3>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={data.daily_trends}>
                <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
                <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Area type="monotone" dataKey="total" stroke="#6366f1" fill="#6366f1" fillOpacity={0.2} />
                <Area type="monotone" dataKey="critical" stroke="#f43f5e" fill="#f43f5e" fillOpacity={0.3} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="card-surface p-5">
          <h3 className="text-sm font-semibold mb-4">Detection Confidence Distribution</h3>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.confidence_distribution}>
                <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
                <XAxis dataKey="bucket" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="count" fill="#10b981" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      <div className="card-surface p-5">
        <h3 className="text-sm font-semibold mb-3">Confusion Matrix (Ground-Truth Calibrated)</h3>
        <div className="grid grid-cols-2 max-w-md gap-3 text-center font-mono text-xs">
          <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-3">
            <div className="text-slate-400">True Positive (TP)</div>
            <div className="text-xl font-bold text-emerald-400">{cm.tp}</div>
          </div>
          <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3">
            <div className="text-slate-400">False Positive (FP)</div>
            <div className="text-xl font-bold text-amber-400">{cm.fp}</div>
          </div>
          <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3">
            <div className="text-slate-400">False Negative (FN)</div>
            <div className="text-xl font-bold text-rose-400">{cm.fn}</div>
          </div>
          <div className="rounded-lg border border-sky-500/30 bg-sky-500/10 p-3">
            <div className="text-slate-400">True Negative (TN)</div>
            <div className="text-xl font-bold text-sky-400">{cm.tn}</div>
          </div>
        </div>
      </div>
    </div>
  );
};
