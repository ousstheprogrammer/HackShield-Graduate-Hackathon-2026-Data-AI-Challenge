import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Badge, Card, ErrorBox, Spinner } from "../components/ui";
import { api } from "../services/api";
import type { ClaimRow } from "../types";

export default function Claims() {
  const [rows, setRows] = useState<ClaimRow[] | null>(null);
  const [err, setErr] = useState("");
  const [q, setQ] = useState(""); const [status, setStatus] = useState(""); const [dec, setDec] = useState(""); const [risk, setRisk] = useState("");
  useEffect(() => { api.claims().then(setRows).catch((e) => setErr(e.message)); }, []);
  const shown = useMemo(() => (rows ?? []).filter((r) =>
    (!q || `${r.claim_id} ${r.metadata.policy_id ?? ""} ${r.metadata.description ?? ""}`.toLowerCase().includes(q.toLowerCase())) &&
    (!status || r.status === status) && (!dec || (r.decision ?? "none") === dec) && (!risk || (r.fraud_level ?? "none") === risk)), [rows, q, status, dec, risk]);
  const sel = "rounded-lg border border-slate-300 px-2 py-2 text-sm";
  if (err) return <ErrorBox error={err} />;
  if (!rows) return <Spinner />;
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold text-brand-900">Claims</h1>
      <Card>
        <div className="mb-4 flex flex-wrap gap-2">
          <input placeholder="Search id, policy, description…" value={q} onChange={(e) => setQ(e.target.value)} className={`${sel} min-w-[220px] flex-1`} />
          <select className={sel} value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All statuses</option>{["RECEIVED", "PROCESSING", "HUMAN_REVIEW", "COMPLETED", "FAILED"].map((x) => <option key={x}>{x}</option>)}</select>
          <select className={sel} value={dec} onChange={(e) => setDec(e.target.value)}><option value="">All decisions</option><option value="covered">Covered</option><option value="not_covered">Not covered</option><option value="human_review">Human review</option><option value="none">Not analyzed</option></select>
          <select className={sel} value={risk} onChange={(e) => setRisk(e.target.value)}><option value="">All fraud levels</option>{["low", "medium", "high", "unknown", "none"].map((x) => <option key={x}>{x}</option>)}</select>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs uppercase text-slate-500"><tr><th className="p-2">Claim</th><th>Policy</th><th>Amount</th><th>Status</th><th>Decision</th><th>Route</th><th>Fraud risk</th></tr></thead>
            <tbody>{shown.map((r) => (
              <tr key={r.claim_id} className="border-t border-slate-100 hover:bg-slate-50">
                <td className="p-2"><Link className="font-semibold text-brand-700 hover:underline" to={`/claims/${r.claim_id}`}>{r.claim_id}</Link></td>
                <td>{r.metadata.policy_id ?? "—"}</td><td>{r.metadata.estimated_amount_eur} €</td>
                <td><Badge value={r.status} /></td><td><Badge value={r.decision} /></td><td><Badge value={r.route} /></td>
                <td>{r.fraud_level ? <><Badge value={r.fraud_level} /> <span className="text-xs text-slate-500">{r.fraud_score?.toFixed(2)}</span></> : "—"}</td>
              </tr>))}</tbody>
          </table>
          {shown.length === 0 && <p className="p-6 text-center text-sm text-slate-500">No claims match. Load the demo claims from the dashboard or submit a new claim.</p>}
        </div>
      </Card>
    </div>
  );
}
