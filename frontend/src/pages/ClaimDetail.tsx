import { AlertTriangle, ShieldCheck } from "lucide-react";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { Badge, Bar, Card, ErrorBox, Spinner, label } from "../components/ui";
import { api } from "../services/api";
import type { AuditEvent, Decision, EvidenceStore, Json } from "../types";

const TABS = ["Summary", "Documents & OCR", "Evidence", "Policy clauses", "Fraud analysis", "Consistency", "Decision trace", "Audit", "Human review"] as const;
type Tab = (typeof TABS)[number];

export default function ClaimDetail() {
  const { id = "" } = useParams();
  const [claim, setClaim] = useState<Json | null>(null);
  const [res, setRes] = useState<{ evidence_store: EvidenceStore; decision: Decision } | null>(null);
  const [audit, setAudit] = useState<{ chain_valid: boolean; events: AuditEvent[] } | null>(null);
  const [tab, setTab] = useState<Tab>("Summary");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setClaim(await api.claim(id));
      setAudit(await api.audit(id));
      try { setRes(await api.results(id)); } catch (e: any) { if (e.status === 409) setRes(null); else throw e; }
    } catch (e: any) { setErr(e.message); }
  }, [id]);
  useEffect(() => { load(); }, [load]);

  const run = async () => { setBusy(true); try { await api.analyze(id); await load(); } catch (e: any) { setErr(e.message); } finally { setBusy(false); } };
  if (err) return <ErrorBox error={err} />;
  if (!claim) return <Spinner />;
  const d = res?.decision;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-bold text-brand-900">{claim.claim_id}</h1>
        <Badge value={claim.status} />{d && <Badge value={d.decision} />}{d && <Badge value={d.route} />}
      </div>
      {!res && <Card><p className="mb-3 text-sm">This claim has not been analyzed yet.</p><button onClick={run} disabled={busy} className="rounded-lg bg-brand-700 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">{busy ? "Analyzing…" : "Run analysis"}</button></Card>}
      {res && d && (
        <>
          <div className="flex flex-wrap gap-1 border-b border-slate-200">
            {TABS.map((t) => <button key={t} onClick={() => setTab(t)} className={`rounded-t-lg px-3 py-2 text-sm ${tab === t ? "bg-white font-semibold text-brand-800 shadow-sm" : "text-slate-600 hover:bg-slate-100"}`}>{t}</button>)}
          </div>
          {tab === "Summary" && <Summary claim={claim} d={d} />}
          {tab === "Documents & OCR" && <Docs claim={claim} store={res.evidence_store} />}
          {tab === "Evidence" && <EvidenceTab store={res.evidence_store} cited={d.citations} />}
          {tab === "Policy clauses" && <Clauses store={res.evidence_store} d={d} />}
          {tab === "Fraud analysis" && <Fraud store={res.evidence_store} />}
          {tab === "Consistency" && <Consistency store={res.evidence_store} />}
          {tab === "Decision trace" && <Trace d={d} />}
          {tab === "Audit" && audit && <Audit a={audit} />}
          {tab === "Human review" && <Review id={id} d={d} claim={claim} reload={load} />}
        </>
      )}
    </div>
  );
}

function Summary({ claim, d }: { claim: Json; d: Decision }) {
  const m = claim.metadata;
  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <div className="space-y-4 lg:col-span-2">
        <Card title="Preliminary decision">
          <div className="flex flex-wrap items-center gap-2"><Badge value={d.decision} /><Badge value={d.route} />{d.error_state && <Badge value="unknown" text={`state: ${d.error_state}`} />}</div>
          <p className="mt-3 text-sm leading-relaxed">{d.explanation}</p>
          {d.eligible_amount_eur != null && <p className="mt-2 text-sm font-semibold text-emerald-700">Eligible amount: {d.eligible_amount_eur} EUR</p>}
          <p className="mt-3 text-xs text-slate-500">Citations: {d.citations.join(", ") || "none"}</p>
        </Card>
        {d.missing_information.length > 0 && <Card title="Missing information"><ul className="list-disc pl-5 text-sm">{d.missing_information.map((x) => <li key={x}>{x}</li>)}</ul></Card>}
        {d.contradictions.length > 0 && <Card title="Contradictions and unverifiable checks"><ul className="list-disc space-y-1 pl-5 text-sm">{d.contradictions.map((x) => <li key={x}>{x}</li>)}</ul></Card>}
        <Card title="Confidence and limitations">
          <p className="text-sm">Lowest extraction confidence on cited evidence: <b>{(d.confidence * 100).toFixed(0)}%</b></p><div className="my-2"><Bar value={d.confidence} /></div>
          <ul className="list-disc pl-5 text-xs text-slate-600">{d.limitations.map((x) => <li key={x}>{x}</li>)}</ul>
        </Card>
      </div>
      <div className="space-y-4">
        <Card title="Fraud-risk indicator">
          <div className="text-4xl font-bold text-brand-900">{d.fraud_score.toFixed(2)}</div><Badge value={d.fraud_level} />
          <div className="mt-3"><Bar value={d.fraud_score} tone={d.fraud_score >= 0.6 ? "bg-rose-600" : d.fraud_score >= 0.4 ? "bg-amber-500" : "bg-emerald-500"} /></div>
          <p className="mt-3 flex gap-1 text-xs text-slate-600"><AlertTriangle className="h-4 w-4 shrink-0" /> A risk indicator is not proof of fraud. It only routes the file to a human.</p>
        </Card>
        <Card title="Claim data"><dl className="space-y-1 text-sm">
          <div><dt className="inline text-slate-500">Policy: </dt>{m.policy_id ?? "—"}</div><div><dt className="inline text-slate-500">Incident date: </dt>{m.incident_date}</div>
          <div><dt className="inline text-slate-500">Claimed: </dt>{m.estimated_amount_eur} EUR</div><div className="text-slate-600">{m.description}</div></dl></Card>
        <Card title="Draft letter (not sent)"><pre className="whitespace-pre-wrap text-xs text-slate-700">{d.letter}</pre></Card>
        <p className="text-[11px] text-slate-500">{d.disclaimer}</p>
      </div>
    </div>
  );
}

function DocPreview({ id, name }: { id: string; name: string }) {
  const [text, setText] = useState("");
  const isImg = /\.(svg|png|jpe?g)$/i.test(name), isTxt = /\.txt$/i.test(name);
  useEffect(() => { if (isTxt) fetch(api.docUrl(id, name)).then((r) => r.text()).then(setText).catch(() => setText("(preview unavailable)")); }, [id, name, isTxt]);
  return isImg ? <img alt={name} src={api.docUrl(id, name)} className="max-h-56 rounded border" /> : isTxt ? <pre className="max-h-56 overflow-auto rounded bg-slate-50 p-2 text-xs">{text}</pre> : <a className="text-sm text-brand-700 underline" href={api.docUrl(id, name)}>open {name}</a>;
}

function Docs({ claim, store }: { claim: Json; store: EvidenceStore }) {
  const att = store.evidences.find((e) => e.evidence_id === "ev-form-attachments")?.attributes ?? {};
  return (
    <div className="space-y-4">
      <div className="grid gap-4 md:grid-cols-2">
        {claim.documents.map((doc: Json) => {
          const ev = store.evidences.filter((e) => (e.source_ref ?? "").startsWith(doc.filename + "#"));
          return (<Card key={doc.filename} title={doc.filename}>
            <DocPreview id={claim.claim_id} name={doc.filename} />
            <div className="mt-3 space-y-1 text-xs">{ev.length === 0 && <p className="text-slate-500">No evidence extracted from this file.</p>}
              {ev.map((e) => <div key={e.evidence_id}><code>{e.evidence_id}</code> · {(e.confidence * 100).toFixed(0)}% · {e.attributes?.method ?? ""}<div className="text-slate-600">{e.claim}</div></div>)}</div>
          </Card>);
        })}
      </div>
      {(att.rejected?.length > 0 || att.extraction_failed?.length > 0) && (
        <Card title="Files that could not be used"><ul className="space-y-1 text-sm">
          {[...(att.rejected ?? []), ...(att.extraction_failed ?? [])].map((x: Json, i: number) => <li key={i}><b>{x.filename}</b> — <Badge value="missing" text={x.error_state} /> {x.reason}</li>)}</ul></Card>)}
    </div>
  );
}

function EvidenceTab({ store, cited }: { store: EvidenceStore; cited: string[] }) {
  return (
    <Card title={`Evidence store (${store.evidences.length} items; ✓ = cited by the decision)`}><div className="overflow-x-auto">
      <table className="w-full text-left text-sm"><thead className="text-xs uppercase text-slate-500"><tr><th className="p-2">ID</th><th>Source</th><th>Statement</th><th>Confidence</th></tr></thead>
        <tbody>{store.evidences.map((e) => (
          <tr key={e.evidence_id} className="border-t border-slate-100 align-top">
            <td className="p-2 font-mono text-xs">{cited.includes(e.evidence_id) && "✓ "}{e.evidence_id}</td>
            <td className="text-xs">{e.source_type}<div className="text-slate-500">{e.source_ref}</div></td><td>{e.claim}</td>
            <td className="w-28"><div className="text-xs">{(e.confidence * 100).toFixed(0)}%</div><Bar value={e.confidence} /></td></tr>))}</tbody></table></div></Card>
  );
}

function Clauses({ store, d }: { store: EvidenceStore; d: Decision }) {
  const cl = store.evidences.filter((e) => e.evidence_id.startsWith("ev-contract-c-"));
  return (
    <div className="space-y-3">
      <p className="text-sm text-slate-600">Clauses retrieved from the contract by hybrid search (BM25 + TF-IDF). Only clauses present in the contract are shown; nothing is generated.</p>
      {cl.map((e) => { const a = e.attributes ?? {}; const used = d.citations.includes(a.clause_id);
        return (<Card key={e.evidence_id} title={`${a.clause_id} — ${a.title}`} right={used ? <Badge value="covered" text="CITED BY DECISION" /> : <Badge value="unknown" text="retrieved, not cited" />}>
          <p className="text-sm">{a.text}</p><p className="mt-2 text-xs text-slate-500">{e.source_ref} · section {a.section} · {a.why}</p></Card>); })}
      {cl.length === 0 && <p className="text-sm text-slate-500">No clause could be retrieved: this information is unavailable.</p>}
    </div>
  );
}

function Fraud({ store }: { store: EvidenceStore }) {
  const f = store.fraud;
  return (
    <div className="space-y-4">
      <Card title="Fraud-risk score"><div className="flex items-center gap-4"><div className="text-4xl font-bold text-brand-900">{f.score.toFixed(3)}</div><Badge value={f.level} /></div>
        <p className="mt-2 text-xs text-slate-600">Score = 1 − (1 − prior) × Π(1 − weight of each indicator): transparent weights from <code>decision_config.json</code>. The score never rejects a claim by itself.</p></Card>
      <Card title="Indicators"><div className="overflow-x-auto"><table className="w-full text-left text-sm"><thead className="text-xs uppercase text-slate-500"><tr><th className="p-2">Indicator</th><th>Severity</th><th>Weight</th><th>Explanation</th><th>Evidence</th></tr></thead>
        <tbody>{(f.indicators ?? []).map((i) => <tr key={i.name} className="border-t border-slate-100 align-top"><td className="p-2 font-mono text-xs">{i.name}</td><td><Badge value={i.severity} /></td><td>{i.weight}</td><td>{i.description}</td><td className="text-xs">{i.evidence.join(", ")}</td></tr>)}</tbody></table>
        {(f.indicators ?? []).length === 0 && <p className="p-3 text-sm text-slate-500">No indicator triggered.</p>}</div>
        {f.signals.filter((s) => s.startsWith("insufficient")).map((s) => <p key={s} className="mt-2 text-xs text-slate-600">{s}</p>)}</Card>
    </div>
  );
}

function Consistency({ store }: { store: EvidenceStore }) {
  return (
    <Card title="Cross-document checks" right={<Badge value={store.consistency.status} />}><ul className="space-y-2 text-sm">
      {(store.consistency.checks ?? []).map((c) => <li key={c.code} className="flex flex-wrap items-start gap-2"><Badge value={c.state} /><span className="font-mono text-xs">{c.code}</span><span className="flex-1">{c.explanation}</span></li>)}</ul></Card>
  );
}

function Trace({ d }: { d: Decision }) {
  return (
    <Card title={`Decision trace (rules v${d.config_version})`}><ol className="space-y-2 text-sm">
      {d.decision_trace.map((s) => <li key={s.step} className="flex flex-wrap items-start gap-2"><span className="w-6 text-slate-400">{s.step}.</span><Badge value={s.result} /><span className="font-mono text-xs">{s.rule}</span><span className="flex-1">{s.detail}</span></li>)}</ol>
      <p className="mt-3 text-xs text-slate-500">Generated {d.timestamp}. {d.timings_ms && `Processing: ${d.timings_ms.total} ms.`}</p></Card>
  );
}

function Audit({ a }: { a: { chain_valid: boolean; events: AuditEvent[] } }) {
  return (
    <Card title="Audit trail" right={<span className={`flex items-center gap-1 text-xs font-semibold ${a.chain_valid ? "text-emerald-700" : "text-rose-700"}`}><ShieldCheck className="h-4 w-4" />hash chain {a.chain_valid ? "valid" : "BROKEN"}</span>}>
      <ol className="relative space-y-3 border-l border-slate-200 pl-5">
        {a.events.map((e, i) => <li key={i} className="text-sm"><span className="absolute -left-[5px] mt-1.5 h-2.5 w-2.5 rounded-full bg-brand-600" />
          <div><b>{label(e.event)}</b> <span className="text-xs text-slate-500">· {e.component} v{e.version} · {new Date(e.ts).toLocaleString()}</span></div>
          <div className="break-words font-mono text-[11px] text-slate-500">{JSON.stringify(e.payload)}</div></li>)}</ol></Card>
  );
}

function Review({ id, d, claim, reload }: { id: string; d: Decision; claim: Json; reload: () => void }) {
  const [f, setF] = useState({ reviewer: "", action: "confirm", final_decision: "covered", comment: "" });
  const [err, setErr] = useState("");
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setErr("");
    try { await api.review(id, { reviewer: f.reviewer, action: f.action, comment: f.comment, final_decision: f.action === "override" ? f.final_decision : null }); setF({ ...f, comment: "" }); reload(); }
    catch (x: any) { setErr(x.message); }
  };
  const inp = "mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm";
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card title="Automated assessment (uncertainty shown, never hidden)">
        <div className="flex flex-wrap gap-2"><Badge value={d.decision} /><Badge value={d.route} /><Badge value={d.fraud_level} text={`fraud ${d.fraud_level} ${d.fraud_score.toFixed(2)}`} /></div>
        <p className="mt-3 text-sm">{d.explanation}</p>
        <p className="mt-2 text-xs text-slate-600">Confidence {(d.confidence * 100).toFixed(0)}% · error state: {d.error_state ?? "none"}</p>
        <ul className="mt-2 list-disc pl-5 text-xs text-slate-600">{d.limitations.map((x) => <li key={x}>{x}</li>)}</ul>
        <p className="mt-2 text-xs text-slate-500">Inspect the Evidence, Policy clauses and Consistency tabs before deciding.</p>
      </Card>
      <div className="space-y-4">
        <form onSubmit={submit}><Card title="Reviewer action">
          <label className="text-sm font-medium">Reviewer name<input required className={inp} value={f.reviewer} onChange={(e) => setF({ ...f, reviewer: e.target.value })} /></label>
          <label className="mt-3 block text-sm font-medium">Action<select className={inp} value={f.action} onChange={(e) => setF({ ...f, action: e.target.value })}>
            <option value="confirm">Confirm the automated outcome</option><option value="override">Override with a final decision</option><option value="request_info">Request additional information</option></select></label>
          {f.action === "override" && <label className="mt-3 block text-sm font-medium">Final decision<select className={inp} value={f.final_decision} onChange={(e) => setF({ ...f, final_decision: e.target.value })}>
            <option value="covered">Covered</option><option value="not_covered">Not covered</option></select></label>}
          <label className="mt-3 block text-sm font-medium">Comment (required, kept in the audit trail)<textarea required minLength={3} rows={3} className={inp} value={f.comment} onChange={(e) => setF({ ...f, comment: e.target.value })} /></label>
          {err && <div className="mt-2"><ErrorBox error={err} /></div>}
          <button className="mt-3 rounded-lg bg-brand-700 px-4 py-2 text-sm font-semibold text-white hover:bg-brand-800">Record review</button>
        </Card></form>
        <Card title="Review history">{claim.reviews.length === 0 ? <p className="text-sm text-slate-500">No review yet.</p> :
          <ul className="space-y-2 text-sm">{claim.reviews.map((r: Json) => <li key={r.id}><b>{r.reviewer}</b> — {label(r.action)}{r.final_decision && ` → ${label(r.final_decision)}`}<div className="text-slate-600">{r.comment}</div><div className="text-xs text-slate-400">{r.created_at}</div></li>)}</ul>}</Card>
      </div>
    </div>
  );
}
