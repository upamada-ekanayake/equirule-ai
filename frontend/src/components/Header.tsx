import type { ReactNode } from "react";
import {
  ChartColumn,
  CircleAlert,
  FileJson,
  Info,
  Languages,
  Loader2,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import type { HealthStatus, TabId } from "@/lib/types";
import { cx } from "./ui";

const TABS: Array<{ id: TabId; label: string; icon: typeof ShieldCheck }> = [
  { id: "verify", label: "Verify & Demo", icon: ShieldCheck },
  { id: "simulator", label: "Impact Simulator", icon: ChartColumn },
  { id: "multilingual", label: "Multilingual Input", icon: Languages },
  { id: "reports", label: "Audit Reports", icon: FileJson },
];

function BrandMark() {
  return (
    <span
      className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-ink shadow-sm"
      aria-hidden="true"
    >
      <svg viewBox="0 0 32 32" className="h-7 w-7" fill="none">
        <path d="M7 10h18M7 15h18" stroke="white" strokeWidth="2.4" strokeLinecap="round" />
        <circle cx="7.5" cy="22.5" r="2" fill="#A5B4FC" />
        <path d="M13 22.5h12" stroke="#A5B4FC" strokeWidth="2.4" strokeLinecap="round" />
      </svg>
    </span>
  );
}

function StatusPill({
  tone,
  children,
  title,
}: {
  tone: "ok" | "warn" | "neutral" | "bad";
  children: ReactNode;
  title?: string;
}) {
  const toneClass = {
    ok: "border-ok-line bg-ok-soft text-emerald-800",
    warn: "border-warn-line bg-warn-soft text-amber-800",
    neutral: "border-line bg-slate-50 text-ink-soft",
    bad: "border-bad-line bg-bad-soft text-rose-800",
  }[tone];
  return (
    <span
      title={title}
      className={cx(
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-semibold",
        toneClass,
      )}
    >
      <span className="h-1.5 w-1.5 rounded-full bg-current" aria-hidden="true" />
      {children}
    </span>
  );
}

interface HeaderProps {
  health: HealthStatus | null;
  healthLoading: boolean;
  healthError: string | null;
  onRetryHealth: () => void;
  activeTab: TabId;
  onTabChange: (tab: TabId) => void;
}

export default function Header({
  health,
  healthLoading,
  healthError,
  onRetryHealth,
  activeTab,
  onTabChange,
}: HeaderProps) {
  return (
    <header className="sticky top-0 z-30 border-b border-line bg-white/95 backdrop-blur">
      <div className="mx-auto flex w-full max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-4 sm:px-6 lg:px-8">
        <div className="flex min-w-0 items-center gap-3">
          <BrandMark />
          <div className="min-w-0">
            <p className="text-xl font-bold leading-tight tracking-tight">
              EquiRule<span className="text-accent"> AI</span>
            </p>
            <p className="truncate text-xs font-medium text-ink-soft">
              Same Rules. Every Language. Equal Outcomes.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2" aria-label="Backend status">
          {!health && healthLoading ? (
            <StatusPill tone="neutral">
              <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
              Checking backend…
            </StatusPill>
          ) : null}
          {!health && !healthLoading && healthError ? (
            <>
              <StatusPill tone="bad" title={healthError}>
                <CircleAlert className="h-3 w-3" aria-hidden="true" />
                Backend offline
              </StatusPill>
              <button
                type="button"
                onClick={onRetryHealth}
                className="inline-flex items-center gap-1 rounded-full border border-line bg-white px-2.5 py-1 text-[11px] font-semibold text-ink transition-colors hover:bg-slate-50"
              >
                <RefreshCw className="h-3 w-3" aria-hidden="true" />
                Retry
              </button>
            </>
          ) : null}
          {health ? (
            <>
              <StatusPill tone="ok" title="The Z3 SMT solver is ready on the backend.">
                Z3 Ready · v{health.z3_version}
              </StatusPill>
              <StatusPill
                tone={health.gemini_configured ? "ok" : "warn"}
                title={
                  health.gemini_configured
                    ? `Gemini extraction is configured (${health.gemini_model}).`
                    : "GEMINI_API_KEY is not set. Rule extraction returns a clean notice."
                }
              >
                {health.gemini_configured ? "Gemini Connected" : "Gemini Not Configured"}
              </StatusPill>
              <StatusPill
                tone={health.bge_m3_available ? "ok" : "neutral"}
                title={
                  health.bge_m3_available
                    ? "BGE-M3 embeddings are enabled."
                    : "BGE-M3 is not enabled. Clause alignment uses the lightweight fallback."
                }
              >
                {health.bge_m3_available ? "BGE-M3 Active" : "Alignment Fallback"}
              </StatusPill>
            </>
          ) : null}
        </div>
      </div>

      <div className="border-t border-amber-200/70 bg-amber-50/80">
        <div className="mx-auto flex w-full max-w-7xl items-start gap-2 px-4 py-2 text-[11.5px] leading-snug text-amber-900 sm:items-center sm:px-6 lg:px-8">
          <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 sm:mt-0" aria-hidden="true" />
          <p>
            Decision-support tool only — not authoritative legal advice. Synthetic
            demo variants are clearly labeled.
          </p>
        </div>
      </div>

      <div className="border-t border-line">
        <div className="mx-auto w-full max-w-7xl px-4 sm:px-6 lg:px-8">
          <div role="tablist" aria-label="Workspace sections" className="flex gap-1 overflow-x-auto">
            {TABS.map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                id={`tab-${id}`}
                type="button"
                role="tab"
                aria-selected={activeTab === id}
                aria-controls={`panel-${id}`}
                onClick={() => onTabChange(id)}
                className={cx(
                  "inline-flex shrink-0 items-center gap-2 border-b-2 px-3 py-3 text-sm font-medium transition-colors",
                  activeTab === id
                    ? "border-accent text-accent"
                    : "border-transparent text-ink-soft hover:border-line hover:text-ink",
                )}
              >
                <Icon className="h-4 w-4" aria-hidden="true" />
                {label}
              </button>
            ))}
          </div>
        </div>
      </div>
    </header>
  );
}
