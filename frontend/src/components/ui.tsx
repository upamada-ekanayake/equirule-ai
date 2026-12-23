import type { ReactNode } from "react";
import {
  CircleAlert,
  CircleCheck,
  Info,
  Loader2,
  ShieldAlert,
  ShieldCheck,
  TriangleAlert,
  type LucideIcon,
} from "lucide-react";
import type { EquivalenceStatus } from "@/lib/types";

export function cx(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(" ");
}

export function Panel({
  children,
  className,
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <section
      className={cx(
        "rounded-xl border border-line bg-surface stripe-card-shadow",
        className,
      )}
    >
      {children}
    </section>
  );
}

export function SectionLabel({ children }: { children: ReactNode }) {
  return (
    <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-ink-muted">
      {children}
    </p>
  );
}

export const STATUS_META: Record<
  EquivalenceStatus,
  { label: string; box: string; chip: string; icon: LucideIcon }
> = {
  EQUIVALENT: {
    label: "EQUIVALENT",
    box: "border-ok-line bg-ok-soft",
    chip: "border border-ok-line bg-ok-soft text-ok-text",
    icon: ShieldCheck,
  },
  NOT_EQUIVALENT: {
    label: "NOT_EQUIVALENT",
    box: "border-bad-line bg-bad-soft",
    chip: "border border-bad-line bg-bad-soft text-bad-text",
    icon: ShieldAlert,
  },
  INVALID: {
    label: "INVALID",
    box: "border-warn-line bg-warn-soft",
    chip: "border border-warn-line bg-warn-soft text-warn-text",
    icon: CircleAlert,
  },
  UNKNOWN: {
    label: "UNKNOWN",
    box: "border-warn-line bg-warn-soft",
    chip: "border border-warn-line bg-warn-soft text-warn-text",
    icon: TriangleAlert,
  },
};

export function StatusBadge({
  status,
  size = "md",
}: {
  status: EquivalenceStatus;
  size?: "sm" | "md";
}) {
  const meta = STATUS_META[status];
  const Icon = meta.icon;
  return (
    <span
      className={cx(
        "inline-flex items-center gap-1.5 whitespace-nowrap rounded-full font-semibold tracking-wide",
        meta.chip,
        size === "md" ? "px-3 py-1 text-xs" : "px-2.5 py-0.5 text-[11px]",
      )}
    >
      <Icon className={size === "md" ? "h-3.5 w-3.5" : "h-3 w-3"} aria-hidden="true" />
      {meta.label}
    </span>
  );
}

export type PillTone = "neutral" | "ok" | "bad" | "warn" | "accent";

const PILL_TONES: Record<PillTone, string> = {
  neutral: "border-line bg-white text-ink-soft",
  ok: "border-ok-line bg-ok-soft text-ok-text",
  bad: "border-bad-line bg-bad-soft text-bad-text",
  warn: "border-warn-line bg-warn-soft text-warn-text",
  accent: "border-[#d5d2ff] bg-accent-soft text-accent-text",
};

export function Pill({
  children,
  tone = "neutral",
  className,
  title,
}: {
  children: ReactNode;
  tone?: PillTone;
  className?: string;
  title?: string;
}) {
  return (
    <span
      title={title}
      className={cx(
        "inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold",
        PILL_TONES[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}

const NOTICE_TONES = {
  info: { box: "border-line bg-canvas text-ink-soft", icon: Info, iconClass: "text-ink-muted" },
  ok: { box: "border-ok-line bg-ok-soft text-ok-text", icon: CircleCheck, iconClass: "text-ok" },
  warn: { box: "border-warn-line bg-warn-soft text-warn-text", icon: TriangleAlert, iconClass: "text-warn" },
  bad: { box: "border-bad-line bg-bad-soft text-bad-text", icon: CircleAlert, iconClass: "text-bad" },
} as const;

export function Notice({
  tone = "info",
  title,
  children,
  className,
}: {
  tone?: "info" | "ok" | "warn" | "bad";
  title?: string;
  children: ReactNode;
  className?: string;
}) {
  const config = NOTICE_TONES[tone];
  const Icon = config.icon;
  return (
    <div
      role={tone === "bad" || tone === "warn" ? "alert" : "status"}
      className={cx(
        "flex items-start gap-2.5 rounded-lg border px-3.5 py-3 text-sm",
        config.box,
        className,
      )}
    >
      <Icon className={cx("mt-0.5 h-4 w-4 shrink-0", config.iconClass)} aria-hidden="true" />
      <div className="min-w-0 space-y-1">
        {title ? <p className="font-semibold">{title}</p> : null}
        <div className="break-words text-[13px] leading-relaxed">{children}</div>
      </div>
    </div>
  );
}

export function Spinner({
  label,
  className,
}: {
  label?: string;
  className?: string;
}) {
  return (
    <span
      className={cx("inline-flex items-center gap-2 text-sm text-ink-soft", className)}
      role="status"
    >
      <Loader2 className="h-4 w-4 animate-spin text-accent" aria-hidden="true" />
      {label ? <span>{label}</span> : null}
    </span>
  );
}

export const buttonPrimary =
  "inline-flex items-center justify-center gap-2 rounded-lg bg-accent px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-accent-dark disabled:cursor-not-allowed disabled:opacity-50";

export const buttonSecondary =
  "inline-flex items-center justify-center gap-2 rounded-lg border border-line-strong bg-white px-3.5 py-2 text-sm font-semibold text-ink transition-colors hover:border-line hover:bg-canvas disabled:cursor-not-allowed disabled:opacity-50";

export const inputClass =
  "w-full rounded-lg border border-line-strong bg-white px-3 py-2 text-sm text-ink outline-none transition-colors placeholder:text-ink-muted focus:border-accent focus:ring-2 focus:ring-accent/20";
