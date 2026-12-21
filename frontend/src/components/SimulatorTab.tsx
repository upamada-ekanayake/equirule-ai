"use client";

import { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { RefreshCw } from "lucide-react";
import { api, errorMessage } from "@/lib/api";
import { fieldLabel, formatScalar, witnessEntries } from "@/lib/format";
import type {
  DemoDataset,
  FieldDefinition,
  FlipProfile,
  PolicyVersion,
  Profile,
  ScalarValue,
  SimulationResult,
} from "@/lib/types";
import {
  Notice,
  Panel,
  Pill,
  SectionLabel,
  Spinner,
  buttonSecondary,
  cx,
} from "./ui";

const VERSION_DISPLAY: Record<string, string> = {
  baseline: "Baseline",
  variant_a: "Variant A",
  variant_b: "Variant B",
  control: "Control",
};

const VERSION_COLORS: Record<string, string> = {
  baseline: "#0F172A",
  variant_a: "#4F46E5",
  variant_b: "#E11D48",
  control: "#059669",
};

function displayName(key: string): string {
  return VERSION_DISPLAY[key] ?? key;
}

function versionColor(key: string): string {
  return VERSION_COLORS[key] ?? "#4F46E5";
}

function clampInt(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, Math.round(value)));
}

function describeGrid(
  grid: Record<string, ScalarValue[]>,
  fields: Record<string, FieldDefinition>,
): string {
  return Object.entries(grid)
    .map(([name, values]) => {
      const definition = fields[name] ?? null;
      const numbers = values.filter((value): value is number => typeof value === "number");
      if (values.length > 1 && numbers.length === values.length) {
        const min = Math.min(...numbers);
        const max = Math.max(...numbers);
        return `${fieldLabel(name)} ${formatScalar(min, definition)}–${formatScalar(max, definition)}`;
      }
      return `${fieldLabel(name)} ${values
        .map((value) => formatScalar(value, definition))
        .join(" / ")}`;
    })
    .join(" · ");
}

interface SimulatorTabProps {
  demo: DemoDataset | null;
  demoLoading: boolean;
  demoError: string | null;
  onRetryDemo: () => void;
  active: boolean;
}

export default function SimulatorTab({
  demo,
  demoLoading,
  demoError,
  onRetryDemo,
  active,
}: SimulatorTabProps) {
  const gridText = demo
    ? describeGrid(demo.simulation_grid, demo.versions.baseline?.rule_set.fields ?? {})
    : "";

  return (
    <div className="space-y-6">
      <Panel className="p-5 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1">
            <SectionLabel>Impact Simulator</SectionLabel>
            <h1 className="text-xl font-bold tracking-tight sm:text-2xl">
              Simulated outcomes over {demo ? demo.profile_count : "36"} synthetic profiles
            </h1>
            <p className="max-w-3xl text-sm leading-relaxed text-ink-soft">
              The Python rule evaluator runs every version on the same grid
              {gridText ? ` (${gridText})` : ""}. Counts are deterministic and simulated —
              not measured real-world impact.
            </p>
          </div>
          <Pill tone="warn" className="shrink-0">
            Simulated
          </Pill>
        </div>

        {demoLoading && !demo ? (
          <div className="mt-4">
            <Spinner label="Loading simulation results…" />
          </div>
        ) : null}

        {demoError && !demo ? (
          <Notice tone="bad" title="Could not load the simulation" className="mt-4">
            <p>{demoError}</p>
            <button
              type="button"
              onClick={onRetryDemo}
              className={cx(buttonSecondary, "mt-2")}
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" /> Retry
            </button>
          </Notice>
        ) : null}
      </Panel>

      {demo ? (
        <>
          <EligibleChart demo={demo} simulation={demo.simulation} active={active} />
          <FlippedProfiles demo={demo} simulation={demo.simulation} />
          <CustomTester demo={demo} />
        </>
      ) : null}
    </div>
  );
}

interface ChartDatum {
  key: string;
  name: string;
  fullLabel: string;
  eligible: number;
  countLabel: string;
  synthetic: boolean;
  color: string;
}

const ZOOMED_MAX = 10;

function EligibleChart({
  demo,
  simulation,
  active,
}: {
  demo: DemoDataset;
  simulation: SimulationResult;
  active: boolean;
}) {
  const [scale, setScale] = useState<"full" | "zoomed">("full");
  const total = simulation.total_profiles;
  const data: ChartDatum[] = simulation.version_order.map((key) => {
    const version = demo.versions[key];
    const eligible = simulation.eligible_counts[key] ?? 0;
    const percent = total > 0 ? ((eligible / total) * 100).toFixed(1) : "0.0";
    return {
      key,
      name: displayName(key),
      fullLabel: version?.label ?? key,
      eligible,
      countLabel: `${eligible}/${total} (${percent}%)`,
      synthetic: Boolean(version?.is_synthetic),
      color: versionColor(key),
    };
  });

  return (
    <Panel className="p-5 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <SectionLabel>Eligible applicants by version</SectionLabel>
          <h2 className="mt-1 text-lg font-bold tracking-tight">
            Simulated eligible count{" "}
            <span className="font-normal text-ink-muted">
              (of {total} synthetic profiles)
            </span>
          </h2>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div
            className="inline-flex rounded-lg border border-line bg-canvas p-0.5"
            role="group"
            aria-label="Chart Y-axis scale"
          >
            {(["full", "zoomed"] as const).map((option) => (
              <button
                key={option}
                type="button"
                aria-pressed={scale === option}
                onClick={() => setScale(option)}
                className={cx(
                  "rounded-md px-2.5 py-1 text-[11px] font-semibold transition-colors",
                  scale === option
                    ? "bg-white text-ink shadow-sm ring-1 ring-line"
                    : "text-ink-muted hover:text-ink",
                )}
              >
                {option === "full"
                  ? `Full scale (0–${total})`
                  : `Zoomed (0–${ZOOMED_MAX})`}
              </button>
            ))}
          </div>
          <Pill tone="neutral">Reference: {displayName(simulation.reference_version)}</Pill>
        </div>
      </div>

      <div className="mt-5 h-72 w-full min-w-0">
        {active ? (
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} margin={{ top: 28, right: 12, left: 0, bottom: 4 }}>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#E2E8F0" />
              <XAxis
                dataKey="name"
                tickLine={false}
                axisLine={{ stroke: "#E2E8F0" }}
                tick={{ fill: "#475569", fontSize: 12 }}
              />
              <YAxis
                allowDecimals={false}
                domain={scale === "zoomed" ? [0, ZOOMED_MAX] : [0, total]}
                ticks={
                  scale === "zoomed"
                    ? [0, 2, 4, 6, 8, 10]
                    : undefined
                }
                tickLine={false}
                axisLine={false}
                tick={{ fill: "#64748B", fontSize: 12 }}
                width={28}
              />
              <Tooltip
                cursor={{ fill: "rgba(79, 70, 229, 0.06)" }}
                formatter={(value) => [
                  `${String(value)} of ${total} synthetic profiles (${((Number(value) / total) * 100).toFixed(1)}%)`,
                  "Eligible",
                ]}
                labelStyle={{ color: "#0F172A", fontWeight: 700 }}
                contentStyle={{
                  borderRadius: 12,
                  borderColor: "#E2E8F0",
                  fontSize: 12,
                  boxShadow: "0 8px 24px rgba(15,23,42,0.08)",
                }}
              />
              <Bar dataKey="eligible" radius={[8, 8, 0, 0]} maxBarSize={72} isAnimationActive={false}>
                <LabelList
                  dataKey="countLabel"
                  position="top"
                  fill="#0F172A"
                  fontSize={11}
                  fontWeight={700}
                />
                {data.map((entry) => (
                  <Cell key={entry.key} fill={entry.color} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        ) : (
          <div className="h-full w-full rounded-xl bg-canvas" aria-hidden="true" />
        )}
      </div>

      <div className="mt-4 flex flex-wrap gap-x-5 gap-y-2">
        {data.map((entry) => (
          <div key={entry.key} className="flex items-center gap-2 text-xs text-ink-soft">
            <span
              className="h-2.5 w-2.5 rounded-sm"
              style={{ backgroundColor: entry.color }}
              aria-hidden="true"
            />
            <span className="font-medium text-ink">{entry.name}</span>
            <span>{entry.synthetic ? "synthetic" : "source baseline"}</span>
          </div>
        ))}
      </div>
      <p className="mt-3 text-xs leading-relaxed text-ink-muted">
        Simulated result over {total} synthetic profiles. Not measured real-world impact.
      </p>
    </Panel>
  );
}

function EligibilityPill({ eligible }: { eligible: boolean }) {
  return (
    <span
      className={cx(
        "inline-flex shrink-0 items-center rounded-full border px-2.5 py-0.5 text-[11px] font-semibold",
        eligible
          ? "border-ok-line bg-ok-soft text-ok"
          : "border-line bg-slate-50 text-ink-soft",
      )}
    >
      {eligible ? "Eligible" : "Rejected"}
    </span>
  );
}

function FlipRow({
  flip,
  fields,
}: {
  flip: FlipProfile;
  fields: Record<string, FieldDefinition>;
}) {
  const entries = witnessEntries(flip.profile, fields);
  const gained = !flip.reference_eligible && flip.version_eligible;
  return (
    <tr className="border-t border-line align-middle">
      <td className="px-4 py-2.5">
        <div className="flex flex-wrap gap-1.5">
          {entries.map((entry) => (
            <span
              key={entry.field}
              className="inline-flex items-center gap-1 rounded-md border border-line bg-canvas px-1.5 py-0.5 text-[11px] text-ink-soft"
            >
              <span className="text-ink-muted">{entry.label}:</span>
              <span className="font-semibold tabular-nums text-ink">{entry.value}</span>
            </span>
          ))}
        </div>
      </td>
      <td className="px-3 py-2.5">
        <EligibilityPill eligible={flip.reference_eligible} />
      </td>
      <td className="px-3 py-2.5">
        <EligibilityPill eligible={flip.version_eligible} />
      </td>
      <td className="px-4 py-2.5">
        <span
          className={cx(
            "inline-flex items-center gap-1 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-[11px] font-semibold",
            gained
              ? "border-indigo-200 bg-accent-soft text-accent-dark"
              : "border-bad-line bg-bad-soft text-bad",
          )}
        >
          {gained ? "Rejected → Eligible" : "Eligible → Rejected"}
        </span>
      </td>
    </tr>
  );
}

function FlippedProfiles({
  demo,
  simulation,
}: {
  demo: DemoDataset;
  simulation: SimulationResult;
}) {
  const reference = simulation.reference_version;
  const referenceLabel = demo.versions[reference]?.label ?? reference;
  const compared = simulation.version_order.filter((key) => key !== reference);

  return (
    <Panel className="p-5 sm:p-6">
      <SectionLabel>Flipped profiles</SectionLabel>
      <h2 className="mt-1 text-lg font-bold tracking-tight">
        Synthetic applicants whose outcome changed
      </h2>
      <p className="mt-1 max-w-3xl text-sm leading-relaxed text-ink-soft">
        Compared with <span className="font-medium text-ink">{displayName(reference)}</span>{" "}
        ({referenceLabel}). {simulation.any_flip_profile_count} of {simulation.total_profiles}{" "}
        synthetic profiles flip under at least one variant.
      </p>

      <div className="mt-4 space-y-4">
        {compared.map((key) => {
          const flips = simulation.flipped_profiles[key] ?? [];
          const version = demo.versions[key];
          const fields = {
            ...(demo.versions[reference]?.rule_set.fields ?? {}),
            ...(version?.rule_set.fields ?? {}),
          };
          return (
            <div key={key} className="rounded-xl border border-line">
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-t-xl border-b border-line bg-canvas/70 px-4 py-2.5">
                <p className="text-sm font-semibold text-ink">
                  {displayName(key)}{" "}
                  <span className="font-normal text-ink-soft">
                    vs {displayName(reference)}
                  </span>
                </p>
                <div className="flex items-center gap-2">
                  {version?.is_synthetic ? <Pill tone="warn">Synthetic variant</Pill> : null}
                  <Pill tone={flips.length === 0 ? "neutral" : "accent"}>
                    {flips.length} flipped
                  </Pill>
                </div>
              </div>

              {flips.length === 0 ? (
                <p className="px-4 py-4 text-sm text-ink-soft">
                  No synthetic profile changed outcome compared with the baseline.
                </p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[680px] text-left text-sm">
                    <thead>
                      <tr className="text-[11px] uppercase tracking-wide text-ink-muted">
                        <th className="px-4 py-2 font-semibold">
                          Applicant profile (synthetic)
                        </th>
                        <th className="px-3 py-2 font-semibold">{displayName(reference)}</th>
                        <th className="px-3 py-2 font-semibold">{displayName(key)}</th>
                        <th className="px-4 py-2 font-semibold">Change</th>
                      </tr>
                    </thead>
                    <tbody>
                      {flips.map((flip, index) => (
                        <FlipRow key={index} flip={flip} fields={fields} />
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          );
        })}
        {compared.length === 0 ? (
          <p className="text-sm text-ink-soft">
            No comparison versions are available in this simulation.
          </p>
        ) : null}
      </div>

      <p className="mt-4 text-xs leading-relaxed text-ink-muted">
        All {simulation.total_profiles} profiles are synthetic. Flipped profiles are
        deterministic outputs of the rule evaluator, not real applicants or measured
        outcomes.
      </p>
    </Panel>
  );
}

function NumberControl({
  id,
  label,
  value,
  min,
  max,
  step,
  suffix,
  onChange,
}: {
  id: string;
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  suffix: string;
  onChange: (value: number) => void;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  const display = draft ?? String(value);

  return (
    <div>
      <div className="flex items-baseline justify-between gap-2">
        <label htmlFor={id} className="text-sm font-medium text-ink">
          {label}
        </label>
        <div className="flex items-center gap-1.5">
          <input
            id={id}
            type="number"
            inputMode="numeric"
            min={min}
            max={max}
            step={step}
            value={display}
            onChange={(event) => {
              const next = event.target.value;
              setDraft(next);
              const parsed = Number(next);
              if (next.trim() !== "" && Number.isFinite(parsed)) {
                onChange(clampInt(parsed, min, max));
              }
            }}
            onBlur={() => setDraft(null)}
            className="w-28 rounded-lg border border-line bg-white px-2.5 py-1.5 text-right text-sm font-semibold tabular-nums text-ink outline-none focus:border-accent focus:ring-2 focus:ring-accent/20"
          />
          <span className="text-xs text-ink-muted">{suffix}</span>
        </div>
      </div>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        aria-label={`${label} slider`}
        onChange={(event) => {
          setDraft(null);
          onChange(Number(event.target.value));
        }}
        className="mt-2 w-full"
      />
    </div>
  );
}

function ToggleControl({
  label,
  hint,
  value,
  onChange,
}: {
  label: string;
  hint: string;
  value: boolean;
  onChange: (value: boolean) => void;
}) {
  return (
    <div className="rounded-xl border border-line bg-white p-3">
      <p className="text-sm font-medium text-ink">{label}</p>
      <p className="mt-0.5 text-xs text-ink-muted">{hint}</p>
      <div
        className="mt-2.5 inline-flex rounded-lg border border-line bg-canvas p-0.5"
        role="group"
        aria-label={label}
      >
        {[false, true].map((option) => (
          <button
            key={String(option)}
            type="button"
            aria-pressed={value === option}
            onClick={() => onChange(option)}
            className={cx(
              "rounded-md px-3 py-1 text-xs font-semibold transition-colors",
              value === option
                ? option
                  ? "bg-ink text-white shadow-sm"
                  : "bg-white text-ink shadow-sm ring-1 ring-line"
                : "text-ink-muted hover:text-ink",
            )}
          >
            {option ? "Yes" : "No"}
          </button>
        ))}
      </div>
    </div>
  );
}

function CustomTester({ demo }: { demo: DemoDataset }) {
  const fields = demo.versions.baseline?.rule_set.fields ?? {};
  const incomeField = fields.annual_parental_income ?? null;

  const [age, setAge] = useState(24);
  const [income, setIncome] = useState(500000);
  const [previous, setPrevious] = useState(false);
  const [employed, setEmployed] = useState(false);
  const [pending, setPending] = useState(true);
  const [result, setResult] = useState<SimulationResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    const timer = window.setTimeout(() => {
      const versions: Record<string, PolicyVersion> = {};
      for (const key of demo.simulation.version_order) {
        const version = demo.versions[key];
        if (version) versions[key] = version;
      }
      const profile: Profile = {
        age,
        annual_parental_income: income,
        previous_scholarship: previous,
        currently_employed: employed,
      };
      api
        .simulate({ versions, profiles: [profile], reference: "baseline" })
        .then((response) => {
          if (cancelled) return;
          setResult(response.simulation);
          setError(null);
          setPending(false);
        })
        .catch((err: unknown) => {
          if (cancelled) return;
          setResult(null);
          setError(errorMessage(err, "Could not evaluate this profile."));
          setPending(false);
        });
    }, 180);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [demo, age, income, previous, employed]);

  const refreshing = pending || (result === null && error === null);

  function updateAge(value: number) {
    setPending(true);
    setAge(clampInt(value, 16, 60));
  }
  function updateIncome(value: number) {
    setPending(true);
    setIncome(clampInt(value, 0, 1_000_000));
  }

  return (
    <Panel className="p-5 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <SectionLabel>Try your own applicant</SectionLabel>
          <h2 className="mt-1 text-lg font-bold tracking-tight">Live outcome tester</h2>
          <p className="mt-1 max-w-2xl text-sm leading-relaxed text-ink-soft">
            Move the sliders or type values. The backend evaluates every version on your
            synthetic profile with the deterministic rule evaluator (
            <span className="font-mono text-xs">/api/simulate</span>).
          </p>
        </div>
        {refreshing ? <Spinner label="Evaluating…" /> : null}
      </div>

      <div className="mt-5 grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
        <div className="space-y-5">
          <div>
            <NumberControl
              id="custom-age"
              label="Age"
              value={age}
              min={16}
              max={60}
              step={1}
              suffix="years"
              onChange={updateAge}
            />
            <p className="mt-1 text-xs text-ink-muted">
              Tester range: 16–60 completed years (synthetic profile).
            </p>
          </div>

          <div>
            <NumberControl
              id="custom-income"
              label="Annual parental income"
              value={income}
              min={0}
              max={1_000_000}
              step={5000}
              suffix="LKR"
              onChange={updateIncome}
            />
            <p className="mt-1 text-xs text-ink-muted">
              Formatted: {formatScalar(income, incomeField)} · tester range 0–1,000,000
              LKR.
            </p>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <ToggleControl
              label="Previous scholarship"
              hint="Received this scholarship before?"
              value={previous}
              onChange={(value) => {
                setPending(true);
                setPrevious(value);
              }}
            />
            <ToggleControl
              label="Currently employed"
              hint="Employed at the time of application?"
              value={employed}
              onChange={(value) => {
                setPending(true);
                setEmployed(value);
              }}
            />
          </div>
        </div>

        <div className="min-w-0">
          <p className="text-xs font-semibold uppercase tracking-wide text-ink-muted">
            Outcome for this synthetic profile
          </p>

          {error ? (
            <Notice tone="bad" className="mt-2" title="Evaluation failed">
              {error}
            </Notice>
          ) : null}

          {!error && !result ? (
            <div className="mt-3">
              <Spinner label="Evaluating profile…" />
            </div>
          ) : null}

          {result ? (
            <div
              className={cx(
                "mt-2.5 grid gap-2.5 sm:grid-cols-2",
                pending ? "opacity-70 transition-opacity" : "transition-opacity",
              )}
            >
              {result.version_order.map((key) => {
                const eligible = (result.eligible_counts[key] ?? 0) > 0;
                const version = demo.versions[key];
                const isReference = key === result.reference_version;
                const changed = !isReference && (result.flipped_counts[key] ?? 0) > 0;
                return (
                  <div
                    key={key}
                    className={cx(
                      "rounded-xl border p-3.5",
                      changed
                        ? "border-accent/50 bg-accent-soft/60"
                        : isReference
                          ? "border-line bg-canvas"
                          : "border-line bg-white",
                    )}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="text-sm font-semibold text-ink">
                          {displayName(key)}
                        </p>
                        <p className="mt-0.5 break-words text-[11px] leading-snug text-ink-muted">
                          {version?.label ?? key}
                        </p>
                      </div>
                      <EligibilityPill eligible={eligible} />
                    </div>
                    <p className="mt-2 text-xs font-medium text-ink-soft">
                      {isReference
                        ? "Reference (baseline)"
                        : version?.is_synthetic
                          ? "Synthetic variant"
                          : "Version"}{" "}
                      ·{" "}
                      {isReference
                        ? "Baseline outcome"
                        : changed
                          ? "Outcome differs from baseline"
                          : "Same outcome as baseline"}
                    </p>
                  </div>
                );
              })}
            </div>
          ) : null}

          <p className="mt-3 text-xs leading-relaxed text-ink-muted">
            These outcomes come from the Rule IR evaluator only. They are not legal
            eligibility decisions and must be reviewed by a human.
          </p>
        </div>
      </div>
    </Panel>
  );
}
