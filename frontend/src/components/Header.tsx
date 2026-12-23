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
    <svg
      width="28"
      height="28"
      viewBox="0 0 28 28"
      fill="none"
      className="h-7 w-7 shrink-0"
      aria-hidden="true"
    >
      <rect width="28" height="28" rx="7" fill="#0A2540" />
      <path
        d="M7 10.5H21M7 17.5H15.5"
        stroke="#FFFFFF"
        strokeWidth="2.2"
        strokeLinecap="round"
      />
      <circle cx="19.5" cy="17.5" r="2.75" fill="#635BFF" />
    </svg>
  );
}

type StatusTone = "ok" | "accent" | "warn" | "neutral" | "bad";

const PILL_TONE: Record<StatusTone, string> = {
  ok: "border-ok-line bg-ok-soft text-ok-text",
  accent: "border-[#d5d2ff] bg-accent-soft text-accent-text",
  warn: "border-warn-line bg-warn-soft text-warn-text",
  neutral: "border-line bg-canvas text-ink-soft",
  bad: "border-bad-line bg-bad-soft text-bad-text",
};

const DOT_TONE: Record<StatusTone, string> = {
  ok: "bg-ok",
  accent: "bg-accent",
  warn: "bg-warn",
  neutral: "bg-slate-400",
  bad: "bg-bad",
};

function StatusPill({
  tone,
  children,
  title,
}: {
  tone: StatusTone;
  children: ReactNode;
  title?: string;
}) {
  return (
    <span
      title={title}
      className={cx(
        "inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-3 py-1 text-[11px] font-semibold",
        PILL_TONE[tone],
      )}
    >
      <span
        className={cx("h-2 w-2 rounded-full", DOT_TONE[tone])}
        aria-hidden="true"
      />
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
      <div className="mx-auto flex w-full max-w-7xl flex-wrap items-center gap-x-4 gap-y-2 px-4 pt-3 sm:px-6 lg:h-16 lg:flex-nowrap lg:gap-3 lg:px-8 lg:py-0">
        <div className="flex shrink-0 items-center gap-2.5">
          <BrandMark />
          <span className="text-lg font-bold leading-none tracking-tight text-ink">
            EquiRule AI
          </span>
        </div>

        <nav
          aria-label="Primary workspace navigation"
          className="order-3 -mx-1 w-[calc(100%+0.5rem)] overflow-x-auto px-1 pb-2 lg:order-none lg:mx-auto lg:w-auto lg:overflow-visible lg:px-0 lg:pb-0"
        >
          <div
            role="tablist"
            aria-label="Workspace sections"
            className="inline-flex items-center gap-1 rounded-full border border-line bg-canvas p-1"
          >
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
                  "inline-flex shrink-0 items-center gap-1.5 rounded-full px-3.5 py-1.5 text-sm font-semibold transition-colors",
                  activeTab === id
                    ? "bg-white text-accent shadow-sm"
                    : "text-ink-soft hover:text-ink",
                )}
              >
                <Icon className="h-4 w-4" aria-hidden="true" />
                {label}
              </button>
            ))}
          </div>
        </nav>

        <div
          className="ml-auto flex flex-wrap items-center justify-end gap-2 lg:ml-0 lg:shrink-0"
          aria-label="Backend status"
        >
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
                className="inline-flex items-center gap-1 rounded-full border border-line-strong bg-white px-3 py-1 text-[11px] font-semibold text-ink transition-colors hover:bg-canvas"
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
                tone={health.gemini_configured ? "accent" : "warn"}
                title={
                  health.gemini_configured
                    ? `Gemini extraction is configured (${health.gemini_model}).`
                    : "GEMINI_API_KEY is not set. Rule extraction returns a clean notice."
                }
              >
                {health.gemini_configured ? "Gemini Live" : "Gemini Not Configured"}
              </StatusPill>
              <StatusPill
                tone={health.bge_m3_available ? "ok" : "neutral"}
                title={
                  health.bge_m3_available
                    ? "BGE-M3 embeddings are enabled."
                    : "BGE-M3 is not enabled. Clause alignment uses the lightweight fallback."
                }
              >
                {health.bge_m3_available ? "BGE-M3" : "Alignment Fallback"}
              </StatusPill>
            </>
          ) : null}
        </div>
      </div>

      <div className="border-t border-warn-line bg-warn-soft">
        <div className="mx-auto flex w-full max-w-7xl items-start gap-2 px-4 py-1.5 text-[11.5px] leading-snug text-warn-text sm:items-center sm:px-6 lg:px-8">
          <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 sm:mt-0" aria-hidden="true" />
          <p>
            Decision-support tool only — not authoritative legal advice. Synthetic demo
            variants are clearly labeled.
          </p>
        </div>
      </div>
    </header>
  );
}
