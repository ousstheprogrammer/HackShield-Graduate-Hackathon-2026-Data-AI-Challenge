import { FilePlus2, LayoutDashboard, ListChecks, ShieldCheck } from "lucide-react";
import { NavLink, Route, Routes } from "react-router-dom";
import ClaimDetail from "./pages/ClaimDetail";
import Claims from "./pages/Claims";
import Dashboard from "./pages/Dashboard";
import Submit from "./pages/Submit";

const nav = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/submit", label: "New claim", icon: FilePlus2 },
  { to: "/claims", label: "Claims", icon: ListChecks },
];

export default function App() {
  return (
    <div className="min-h-screen md:flex">
      <aside className="bg-brand-900 text-white md:min-h-screen md:w-60 md:shrink-0">
        <div className="flex items-center gap-2 px-5 py-5">
          <ShieldCheck className="h-7 w-7" />
          <div>
            <div className="text-base font-bold leading-tight">AutoClaim Intelligence</div>
            <div className="text-[11px] text-blue-200">Smarter Claims. Explainable Decisions.</div>
          </div>
        </div>
        <nav className="flex gap-1 px-3 pb-3 md:flex-col">
          {nav.map(({ to, label, icon: Icon, end }) => (
            <NavLink key={to} to={to} end={end}
              className={({ isActive }) => `flex items-center gap-2 rounded-lg px-3 py-2 text-sm ${isActive ? "bg-white/15 font-semibold" : "text-blue-100 hover:bg-white/10"}`}>
              <Icon className="h-4 w-4" /> {label}
            </NavLink>
          ))}
        </nav>
        <p className="hidden px-5 pt-6 text-[11px] leading-snug text-blue-200 md:block">
          Team The Infinite Loops · HackShield 2026. Preliminary automated assessments on synthetic data; not binding insurance decisions.
        </p>
      </aside>
      <main className="min-w-0 flex-1 p-4 md:p-8">
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/submit" element={<Submit />} />
          <Route path="/claims" element={<Claims />} />
          <Route path="/claims/:id" element={<ClaimDetail />} />
        </Routes>
      </main>
    </div>
  );
}
