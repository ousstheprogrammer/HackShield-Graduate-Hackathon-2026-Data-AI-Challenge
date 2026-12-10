import { CheckCircle2, XCircle } from "lucide-react";
import { FormEvent, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Card, ErrorBox } from "../components/ui";
import { api } from "../services/api";

interface UploadResult { name: string; ok: boolean; msg: string }

export default function Submit() {
  const nav = useNavigate();
  const [f, setF] = useState({ policy_id: "POL-SYN-AUTO-001", incident_date: "", incident_type: "", description: "", estimated_amount_eur: "" });
  const [files, setFiles] = useState<File[]>([]);
  const [results, setResults] = useState<UploadResult[]>([]);
  const [err, setErr] = useState("");
  const [stage, setStage] = useState<"" | "creating" | "uploading" | "analyzing">("");
  const set = (k: string) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  const submit = async (e: FormEvent) => {
    e.preventDefault(); setErr(""); setResults([]);
    try {
      setStage("creating");
      const claim = await api.create({ policy_id: f.policy_id || null, incident_date: f.incident_date, incident_type: f.incident_type || null,
        description: f.description, estimated_amount_eur: Number(f.estimated_amount_eur) });
      setStage("uploading");
      const out: UploadResult[] = [];
      for (const file of files) {
        try { await api.upload(claim.claim_id, file); out.push({ name: file.name, ok: true, msg: "accepted" }); }
        catch (x: any) { out.push({ name: file.name, ok: false, msg: x.message || "rejected" }); }
        setResults([...out]);
      }
      setStage("analyzing");
      await api.analyze(claim.claim_id);
      nav(`/claims/${claim.claim_id}`);
    } catch (x: any) { setErr(x.message); setStage(""); }
  };

  const input = "mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-brand-600 focus:outline-none";
  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <h1 className="text-2xl font-bold text-brand-900">Submit a claim</h1>
      <form onSubmit={submit}>
        <Card>
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="text-sm font-medium">Policy ID<input className={input} value={f.policy_id} onChange={set("policy_id")} /></label>
            <label className="text-sm font-medium">Incident date<input required type="date" className={input} value={f.incident_date} onChange={set("incident_date")} /></label>
            <label className="text-sm font-medium">Incident type (optional)
              <select className={input} value={f.incident_type} onChange={set("incident_type")}>
                <option value="">Infer from description</option><option value="collision">Collision</option><option value="mechanical_failure">Mechanical failure</option>
              </select></label>
            <label className="text-sm font-medium">Claimed amount (EUR)<input required type="number" min="0" step="0.01" className={input} value={f.estimated_amount_eur} onChange={set("estimated_amount_eur")} /></label>
            <label className="text-sm font-medium sm:col-span-2">Description<textarea required maxLength={2000} rows={3} className={input} value={f.description} onChange={set("description")} /></label>
            <label className="text-sm font-medium sm:col-span-2">Documents (PDF, JPG, PNG, SVG, TXT — max 10 MB each)
              <input type="file" multiple accept=".pdf,.jpg,.jpeg,.png,.svg,.txt" className={input} onChange={(e) => setFiles(Array.from(e.target.files ?? []))} /></label>
          </div>
          {files.length > 0 && <p className="mt-2 text-xs text-slate-500">{files.length} file(s) selected. Files are validated by the server (type, size, content).</p>}
          <button disabled={!!stage} className="mt-4 rounded-lg bg-brand-700 px-5 py-2 text-sm font-semibold text-white hover:bg-brand-800 disabled:opacity-50">
            {stage ? `Status: ${stage}…` : "Submit and analyze"}
          </button>
        </Card>
      </form>
      {err && <ErrorBox error={err} />}
      {results.length > 0 && (
        <Card title="Upload validation">
          <ul className="space-y-1 text-sm">{results.map((r) => (
            <li key={r.name} className="flex items-center gap-2">{r.ok ? <CheckCircle2 className="h-4 w-4 text-emerald-600" /> : <XCircle className="h-4 w-4 text-rose-600" />}<b>{r.name}</b> — {r.msg}</li>
          ))}</ul>
          <p className="mt-2 text-xs text-slate-500">Rejected files are not kept. The analysis continues and the decision will flag the incomplete evidence.</p>
        </Card>
      )}
    </div>
  );
}
