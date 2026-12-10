import type { ReactNode } from "react";

const TONE: Record<string, string> = {
  covered: "bg-emerald-100 text-emerald-800", not_covered: "bg-rose-100 text-rose-800", human_review: "bg-amber-100 text-amber-800",
  automatic: "bg-slate-100 text-slate-700", fraud_review: "bg-orange-100 text-orange-800",
  low: "bg-emerald-100 text-emerald-800", medium: "bg-amber-100 text-amber-800", high: "bg-rose-100 text-rose-800", unknown: "bg-slate-200 text-slate-700",
  consistent: "bg-emerald-100 text-emerald-800", inconsistent: "bg-rose-100 text-rose-800", ambiguous: "bg-amber-100 text-amber-800",
  missing: "bg-amber-100 text-amber-800", unverifiable: "bg-slate-200 text-slate-700",
  HIGH: "bg-rose-100 text-rose-800", MEDIUM: "bg-amber-100 text-amber-800", LOW: "bg-slate-100 text-slate-700",
  COMPLETED: "bg-emerald-100 text-emerald-800", HUMAN_REVIEW: "bg-amber-100 text-amber-800", FAILED: "bg-rose-100 text-rose-800", RECEIVED: "bg-slate-100 text-slate-700",
  pass: "bg-emerald-100 text-emerald-800", stop: "bg-amber-100 text-amber-800", rejected: "bg-rose-100 text-rose-800",
};

export const label = (s: string | null | undefined) => (s ? s.replace(/_/g, " ").toUpperCase() : "—");

export function Badge({ value, text }: { value: string | null | undefined; text?: string }) {
  return <span className={`inline-block rounded-full px-2.5 py-0.5 text-xs font-semibold ${TONE[value ?? ""] ?? "bg-slate-100 text-slate-700"}`}>{text ?? label(value)}</span>;
}

export function Card({ title, children, right }: { title?: string; children: ReactNode; right?: ReactNode }) {
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      {title && <div className="mb-3 flex items-center justify-between"><h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">{title}</h2>{right}</div>}
      {children}
    </section>
  );
}

export function Stat({ title, value, hint }: { title: string; value: ReactNode; hint?: string }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="text-xs font-medium uppercase tracking-wide text-slate-500">{title}</div>
      <div className="mt-1 text-3xl font-bold text-brand-900">{value}</div>
      {hint && <div className="mt-1 text-xs text-slate-500">{hint}</div>}
    </div>
  );
}

export const Spinner = () => <div className="p-8 text-center text-sm text-slate-500">Loading…</div>;
export const ErrorBox = ({ error }: { error: string }) => <div role="alert" className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-800">{error}</div>;

export function Bar({ value, tone = "bg-brand-600" }: { value: number; tone?: string }) {
  return <div className="h-2 w-full rounded-full bg-slate-200"><div className={`h-2 rounded-full ${tone}`} style={{ width: `${Math.round(Math.min(1, Math.max(0, value)) * 100)}%` }} /></div>;
}
