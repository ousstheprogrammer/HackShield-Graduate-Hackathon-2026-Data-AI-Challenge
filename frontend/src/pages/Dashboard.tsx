import { useCallback, useEffect, useState } from "react";
import { Bar, BarChart, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis, Legend } from "recharts";
import { Card, ErrorBox, Spinner, Stat } from "../components/ui";
import { api } from "../services/api";
import type { Stats } from "../types";

const COLORS: Record<string, string> = { low: "#10b981", medium: "#f59e0b", high: "#e11d48", unknown: "#94a3b8" };

export default function Dashboard() {
  const [s, setS] = useState<Stats | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => api.stats().then(setS).catch((e) => setErr(e.message)), []);
  useEffect(() => { load(); }, [load]);

  const demo = async () => {
    setBusy(true); setErr("");
    try { await api.loadDemo(); await load(); } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };

  if (err && !s) return <ErrorBox error={`${err} — is the backend running on port 8000?`} />;
  if (!s) return <Spinner />;
  const dist = Object.entries(s.fraud_level_distribution).map(([name, value]) => ({ name, value }));
  const decisions = [
    { name: "Covered", value: s.covered }, { name: "Not covered", value: s.not_covered },
    { name: "Fraud review", value: s.fraud_review }, { name: "Other review", value: Math.max(0, s.requiring_review - s.fraud_review) },
  ];
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold text-brand-900">Claims dashboard</h1>
        <button onClick={demo} disabled={busy} className="rounded-lg bg-brand-700 px-4 py-2 text-sm font-semibold text-white hover:bg-brand-800 disabled:opacity-50">
          {busy ? "Loading…" : "Load the 4 synthetic demo claims"}
        </button>
      </div>
      {err && <ErrorBox error={err} />}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat title="Total claims" value={s.total} />
        <Stat title="Processed" value={s.processed} />
        <Stat title="Requiring review" value={s.requiring_review} hint="human review or fraud review" />
        <Stat title="Avg processing time" value={s.avg_processing_ms == null ? "—" : `${s.avg_processing_ms} ms`} />
        <Stat title="Covered" value={s.covered} />
        <Stat title="Not covered" value={s.not_covered} />
        <Stat title="Fraud-review route" value={s.fraud_review} hint="signals, not proof" />
        <Stat title="High fraud-risk" value={s.high_risk} />
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Fraud-risk distribution">
          <div className="h-64">
            <ResponsiveContainer>
              <PieChart>
                <Pie data={dist} dataKey="value" nameKey="name" outerRadius={90} label>{dist.map((d) => <Cell key={d.name} fill={COLORS[d.name] ?? "#64748b"} />)}</Pie>
                <Tooltip /><Legend />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </Card>
        <Card title="Outcomes">
          <div className="h-64">
            <ResponsiveContainer>
              <BarChart data={decisions}><XAxis dataKey="name" fontSize={12} /><YAxis allowDecimals={false} /><Tooltip /><Bar dataKey="value" fill="#1f4fd8" radius={[6, 6, 0, 0]} /></BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>
    </div>
  );
}
