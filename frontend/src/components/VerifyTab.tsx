"use client";

import { useEffect, useState } from "react";
import {
  BookOpenCheck,
  ClipboardCheck,
  Download,
  Loader2,
  RefreshCw,
  Scale,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { api, errorMessage } from "@/lib/api";
import {
  buildGridProfiles,
  canonicalCondition,
  describeDomains,
  fieldLabel,
  formatScalar,
  versionLabelWithSynthetic,
  witnessEntries,
  type WitnessEntry,
} from "@/lib/format";
import type {
  Condition,
  Counterexample,
  CustomPair,
  DemoDataset,
  FieldDefinition,
  PolicyVersion,
  Profile,
  SolverStatus,
  VerificationResult,
} from "@/lib/types";
import {
  Notice,
  Panel,
  Pill,
  STATUS_META,
  SectionLabel,
  Spinner,
  StatusBadge,
  buttonPrimary,
  buttonSecondary,
  cx,
  inputClass,
} from "./ui";

export type VerifySelection =
  | "baseline_vs_variant_a"
  | "baseline_vs_variant_b"
  | "baseline_vs_control"
  | "custom";

const PRESETS: Array<{
  selection: VerifySelection;
  title: string;
  detail: string;
  a: string;
  b: string;
}> = [
  {
    selection: "baseline_vs_variant_a",
    title: "Baseline vs Variant A",
    detail: "Synthetic change to the age rule",
    a: "baseline",
    b: "variant_a",
  },
  {
    selection: "baseline_vs_variant_b",
    title: "Baseline vs Variant B",
    detail: "Synthetic change to the income rule",
    a: "baseline",
    b: "variant_b",
  },
  {
    selection: "baseline_vs_control",
    title: "Baseline vs Control",
    detail: "Synthetic equivalent rewrite",
    a: "baseline",
    b: "control",
  },
];

const HEADLINES: Record<VerificationResult["status"], string> = {
  EQUIVALENT: "UNSAT — both versions give the same outcome for every applicant",
  NOT_EQUIVALENT: "SAT — a counterexample applicant exists",
  INVALID: "Solver not run — the rule sets use different fields or field types",
  UNKNOWN: "Z3 could not decide — needs human review",
};

const SUBTITLES: Record<VerificationResult["status"], string> = {
  EQUIVALENT:
    "Z3 proved that no profile in the shared field universe can be eligible under one version and not the other.",
  NOT_EQUIVALENT:
    "Z3 found at least one applicant profile whose outcome differs between the versions. Each witness is re-checked with the deterministic evaluator.",
  INVALID:
    "Equivalence is undefined until both versions declare the same fields with the same types. See the notes below.",
  UNKNOWN:
    "The solver returned unknown for at least one direction. Treat the result as unresolved and review the rules by hand.",
};

interface ResolvedPair {
  key: string;
  versionA: PolicyVersion;
  versionB: PolicyVersion;
  simulationProfiles: Profile[] | null;
}

function resolvePair(
  demo: DemoDataset | null,
  selection: VerifySelection,
  customPair: CustomPair | null,
): ResolvedPair | null {
  if (selection === "custom") {
    if (!customPair) return null;
    return {
      key: `custom:${customPair.revision}`,
      versionA: customPair.versionA,
      versionB: customPair.versionB,
      simulationProfiles: null,
    };
  }
  if (!demo) return null;
  const preset = PRESETS.find((item) => item.selection === selection);
  if (!preset) return null;
  const versionA = demo.versions[preset.a];
  const versionB = demo.versions[preset.b];
  if (!versionA || !versionB) return null;
  const profiles = buildGridProfiles(demo.simulation_grid);
  return {
    key: `demo:${preset.selection}`,
    versionA,
    versionB,
    simulationProfiles: profiles.length > 0 ? profiles : null,
  };
}

type VerifyState =
  | { key: string; status: "ready"; verification: VerificationResult }
  | { key: string; status: "error"; message: string };

function metadataText(value: unknown): string | null {
  return typeof value === "string" && value.trim() ? value : null;
}

interface VerifyTabProps {
  demo: DemoDataset | null;
  demoLoading: boolean;
  demoError: string | null;
  onRetryDemo: () => void;
  selection: VerifySelection;
  onSelectionChange: (selection: VerifySelection) => void;
  customPair: CustomPair | null;
  onReportSaved: () => void;
}

export default function VerifyTab({
  demo,
  demoLoading,
  demoError,
  onRetryDemo,
  selection,
  onSelectionChange,
  customPair,
  onReportSaved,
}: VerifyTabProps) {
  const [state, setState] = useState<VerifyState | null>(null);
  const [attempt, setAttempt] = useState(0);

  const pair = resolvePair(demo, selection, customPair);
  const pairKey = pair?.key ?? null;

  useEffect(() => {
    const resolved = resolvePair(demo, selection, customPair);
    if (!resolved) return;
    let cancelled = false;
    api
      .verify({ version_a: resolved.versionA, version_b: resolved.versionB })
      .then((response) => {
        if (cancelled) return;
        setState({
          key: resolved.key,
          status: "ready",
          verification: response.verification,
        });
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        setState({
          key: resolved.key,
          status: "error",
          message: errorMessage(error, "Verification request failed."),
        });
      });
    return () => {
      cancelled = true;
    };
  }, [demo, selection, customPair, attempt]);

  const current = state && pairKey && state.key === pairKey ? state : null;
  const loading = Boolean(pair) && current === null;
  const verification = current?.status === "ready" ? current.verification : null;
  const verificationError = current?.status === "error" ? current.message : null;

  const [checks, setChecks] = useState<{ key: string; source: boolean; rule: boolean }>({
    key: "",
    source: false,
    rule: false,
  });
  const sourceChecked = Boolean(pairKey) && checks.key === pairKey && checks.source;
  const ruleChecked = Boolean(pairKey) && checks.key === pairKey && checks.rule;

  const [titleState, setTitleState] = useState<{ key: string; value: string }>({
    key: "",
    value: "",
  });
  const titleValue = pairKey && titleState.key === pairKey ? titleState.value : "";

  interface SavedInfo {
    key: string;
    reportId: string;
    downloaded: boolean;
  }
  const [saved, setSaved] = useState<SavedInfo | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<{ key: string; message: string } | null>(null);
  const currentSaved = saved && pairKey && saved.key === pairKey ? saved : null;
  const currentSaveError =
    saveError && pairKey && saveError.key === pairKey ? saveError.message : null;

  function toggleCheck(field: "source" | "rule") {
    if (!pairKey) return;
    setChecks((previous) => {
      const base =
        previous.key === pairKey
          ? previous
          : { key: pairKey, source: false, rule: false };
      return { ...base, [field]: !base[field] };
    });
  }

  async function handleSave() {
    if (!pair || !pairKey || !verification) return;
    setSaving(true);
    setSaveError(null);
    try {
      const response = await api.verifyAndSave({
        version_a: pair.versionA,
        version_b: pair.versionB,
        ...(pair.simulationProfiles
          ? { simulation_profiles: pair.simulationProfiles }
          : {}),
        title:
          titleValue.trim() || `${pair.versionA.label} vs ${pair.versionB.label}`,
      });
      let downloaded = false;
      try {
        await api.downloadReport(response.report_id);
        downloaded = true;
      } catch {
        downloaded = false;
      }
      setSaved({ key: pairKey, reportId: response.report_id, downloaded });
      setChecks({ key: pairKey, source: false, rule: false });
      onReportSaved();
    } catch (error) {
      setSaveError({
        key: pairKey,
        message: errorMessage(error, "Could not save the audit report."),
      });
    } finally {
      setSaving(false);
    }
  }

  async function handleDownloadAgain(reportId: string) {
    if (!pairKey) return;
    try {
      await api.downloadReport(reportId);
      setSaved((previous) => (previous ? { ...previous, downloaded: true } : previous));
    } catch (error) {
      setSaveError({
        key: pairKey,
        message: errorMessage(error, "Could not download the report JSON."),
      });
    }
  }

  const syntheticNotice = demo
    ? metadataText(demo.metadata.synthetic_notice) ??
      "Variant A, Variant B, and Control are synthetic modifications created for this demo. They are not real errors in the source notice."
    : null;

  return (
    <div className="space-y-6">
      <Panel className="p-5 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1">
            <SectionLabel>Verify &amp; Demo</SectionLabel>
            <h1 className="text-xl font-bold tracking-tight text-ink sm:text-2xl">
              Mahapola Scholarship 2026 — consistency check
            </h1>
            <p className="max-w-3xl text-sm leading-relaxed text-ink-soft">
              Compare the Sri Lanka Law College Mahapola Scholarship 2026 baseline
              conditions with synthetic variants and a logically equivalent rewrite. Z3
              proves equivalence or finds a concrete applicant profile that separates the
              two versions. No AI key is needed for this demo.
            </p>
          </div>
          <Pill tone="accent" className="shrink-0">
            Z3 · deterministic
          </Pill>
        </div>

        {demoLoading && !demo ? (
          <div className="mt-5 rounded-xl border border-line bg-canvas px-4 py-3">
            <Spinner label="Loading the Mahapola PoC dataset and running Z3 proofs…" />
          </div>
        ) : null}

        {demoError && !demo ? (
          <Notice tone="bad" title="Could not load the demo dataset" className="mt-5">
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

        {demo ? (
          <>
            <div
              className="mt-5 grid gap-2.5 sm:grid-cols-2 xl:grid-cols-4"
              role="group"
              aria-label="Choose a comparison"
            >
              {PRESETS.map((preset) => {
                const versionB = demo.versions[preset.b];
                const modification =
                  metadataText(versionB?.metadata?.modification) ?? preset.detail;
                const active = selection === preset.selection;
                return (
                  <button
                    key={preset.selection}
                    type="button"
                    aria-pressed={active}
                    onClick={() => onSelectionChange(preset.selection)}
                    className={cx(
                      "rounded-xl border p-3 text-left transition-colors",
                      active
                        ? "border-accent bg-accent-soft ring-1 ring-accent/30"
                        : "border-line bg-white hover:border-slate-300 hover:bg-slate-50",
                    )}
                  >
                    <span className="flex items-center justify-between gap-2">
                      <span
                        className={cx(
                          "text-sm font-semibold",
                          active ? "text-accent-dark" : "text-ink",
                        )}
                      >
                        {preset.title}
                      </span>
                      {versionB?.is_synthetic ? <Pill tone="warn">Synthetic</Pill> : null}
                    </span>
                    <span className="mt-1 block break-words font-mono text-[11px] leading-snug text-ink-soft">
                      {modification}
                    </span>
                  </button>
                );
              })}

              {customPair ? (
                <button
                  type="button"
                  aria-pressed={selection === "custom"}
                  onClick={() => onSelectionChange("custom")}
                  className={cx(
                    "rounded-xl border p-3 text-left transition-colors",
                    selection === "custom"
                      ? "border-accent bg-accent-soft ring-1 ring-accent/30"
                      : "border-line bg-white hover:border-slate-300 hover:bg-slate-50",
                  )}
                >
                  <span className="flex items-center justify-between gap-2">
                    <span
                      className={cx(
                        "text-sm font-semibold",
                        selection === "custom" ? "text-accent-dark" : "text-ink",
                      )}
                    >
                      Extracted pair
                    </span>
                    <Pill tone="accent">Your input</Pill>
                  </span>
                  <span className="mt-1 block break-words font-mono text-[11px] leading-snug text-ink-soft">
                    {customPair.versionA.label} vs {customPair.versionB.label}
                  </span>
                </button>
              ) : null}
            </div>

            {syntheticNotice ? (
              <Notice tone="warn" title="Synthetic demo variants" className="mt-4">
                {syntheticNotice}
              </Notice>
            ) : null}
          </>
        ) : null}
      </Panel>

      {demo || customPair ? (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
          <div className="min-w-0 space-y-6">
            <Panel className="p-5 sm:p-6">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <SectionLabel>Z3 verification verdict</SectionLabel>
                {pair ? (
                  <span className="truncate text-xs text-ink-muted" title={`${pair.versionA.label} vs ${pair.versionB.label}`}>
                    {pair.versionA.label} <span className="font-mono">vs</span>{" "}
                    {pair.versionB.label}
                  </span>
                ) : null}
              </div>

              {!pair && selection === "custom" ? (
                <Notice tone="warn" className="mt-4">
                  Choose or extract two policy versions first.
                </Notice>
              ) : null}

              {pair && loading ? (
                <div className="mt-4 rounded-xl border border-line bg-canvas p-5">
                  <Spinner label="Running Z3 equivalence proof (A ∧ ¬B and B ∧ ¬A)…" />
                </div>
              ) : null}

              {pair && verificationError ? (
                <Notice tone="bad" title="Verification request failed" className="mt-4">
                  <p>{verificationError}</p>
                  <button
                    type="button"
                    onClick={() => {
                      setState(null);
                      setAttempt((value) => value + 1);
                    }}
                    className={cx(buttonSecondary, "mt-2")}
                  >
                    <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" /> Retry verification
                  </button>
                </Notice>
              ) : null}

              {verification ? <VerdictBanner verification={verification} /> : null}
            </Panel>

            {pair ? (
              <RuleDiffPanel versionA={pair.versionA} versionB={pair.versionB} />
            ) : null}

            {verification && pair ? (
              <WitnessPanel
                verification={verification}
                versionA={pair.versionA}
                versionB={pair.versionB}
              />
            ) : null}
          </div>

          <div className="min-w-0 space-y-6 lg:sticky lg:top-44 lg:self-start">
            {pair && verification ? (
              <Panel className="p-5">
                <div className="flex items-center gap-2">
                  <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-accent-soft text-accent">
                    <ClipboardCheck className="h-4 w-4" aria-hidden="true" />
                  </span>
                  <div>
                    <h2 className="text-sm font-bold tracking-tight">Human review</h2>
                    <p className="text-xs text-ink-muted">Required before saving a report</p>
                  </div>
                </div>
                <p className="mt-3 text-[13px] leading-relaxed text-ink-soft">
                  EquiRule AI does not approve or reject applicants. Confirm that the rules
                  and the witness match the real policy before you save.
                </p>

                <div className="mt-3 space-y-2">
                  <CheckRow
                    checked={sourceChecked}
                    onChange={() => toggleCheck("source")}
                    label="I verified the source clause against the original policy document."
                  />
                  <CheckRow
                    checked={ruleChecked}
                    onChange={() => toggleCheck("rule")}
                    label="I confirmed the intended rule and the highlighted difference are correct."
                  />
                </div>

                <label className="mt-4 block">
                  <span className="text-xs font-semibold text-ink-soft">
                    Report title (optional)
                  </span>
                  <input
                    type="text"
                    value={titleValue}
                    maxLength={200}
                    onChange={(event) =>
                      pairKey && setTitleState({ key: pairKey, value: event.target.value })
                    }
                    placeholder={`${pair.versionA.label} vs ${pair.versionB.label}`}
                    className={cx(inputClass, "mt-1")}
                  />
                </label>

                <button
                  type="button"
                  onClick={handleSave}
                  disabled={!sourceChecked || !ruleChecked || saving || !verification}
                  className={cx(buttonPrimary, "mt-4 w-full")}
                >
                  {saving ? (
                    <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                  ) : (
                    <Download className="h-4 w-4" aria-hidden="true" />
                  )}
                  {saving ? "Saving report…" : "Save & Export Audit Report (JSON)"}
                </button>

                {!sourceChecked || !ruleChecked ? (
                  <p className="mt-2 text-[11px] leading-relaxed text-ink-muted">
                    Tick both review items to enable saving.
                  </p>
                ) : null}
                <p className="mt-2 text-[11px] leading-relaxed text-ink-muted">
                  Calls <span className="font-mono">/api/verify-and-save</span>, stores the
                  report on the backend
                  {pair.simulationProfiles
                    ? " with the 36-profile synthetic simulation"
                    : ""}
                  , and downloads the JSON export with the disclaimer.
                </p>

                {currentSaveError ? (
                  <Notice tone="bad" className="mt-3">
                    {currentSaveError}
                  </Notice>
                ) : null}

                {currentSaved ? (
                  <Notice tone="ok" title="Audit report saved" className="mt-3">
                    <p>
                      Report ID:{" "}
                      <span className="break-all font-mono">{currentSaved.reportId}</span>
                    </p>
                    <p className="mt-1">
                      {currentSaved.downloaded
                        ? "The JSON export was downloaded."
                        : "The automatic download did not start. Use the button below or download it from Audit Reports."}
                    </p>
                    <button
                      type="button"
                      onClick={() => handleDownloadAgain(currentSaved.reportId)}
                      className={cx(buttonSecondary, "mt-2")}
                    >
                      <Download className="h-3.5 w-3.5" aria-hidden="true" /> Download JSON again
                    </button>
                  </Notice>
                ) : null}
              </Panel>
            ) : (
              <Panel className="p-5">
                <Spinner label="Waiting for the Z3 result…" />
              </Panel>
            )}

            {verification && pair ? (
              <ProofPanel verification={verification} versionA={pair.versionA} />
            ) : null}
          </div>
        </div>
      ) : null}
    </div>
  );
}

function SolverChip({ label, value }: { label: string; value: SolverStatus }) {
  const tone =
    value === "unsat"
      ? "ok"
      : value === "sat"
        ? "bad"
        : value === "not_run"
          ? "neutral"
          : "warn";
  return (
    <Pill tone={tone} title={`Z3 result for the ${label} check`}>
      <span className="font-mono">{label}</span>
      <span className="opacity-60">:</span>
      <span className="font-mono uppercase">{value}</span>
    </Pill>
  );
}

function VerdictBanner({ verification }: { verification: VerificationResult }) {
  const meta = STATUS_META[verification.status];
  const Icon = meta.icon;
  return (
    <div className={cx("mt-4 rounded-2xl border p-5", meta.box)}>
      <div className="flex flex-wrap items-start gap-4">
        <span
          className={cx(
            "flex h-12 w-12 shrink-0 items-center justify-center rounded-xl",
            meta.chip,
          )}
        >
          <Icon className="h-6 w-6" aria-hidden="true" />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={verification.status} />
            <span className="font-mono text-xs text-ink-soft">
              {verification.version_a} → {verification.version_b}
            </span>
          </div>
          <p className="mt-2 text-lg font-bold tracking-tight text-ink sm:text-xl">
            {HEADLINES[verification.status]}
          </p>
          <p className="mt-1 text-sm leading-relaxed text-ink-soft">
            {SUBTITLES[verification.status]}
          </p>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <SolverChip label="A ∧ ¬B" value={verification.a_not_b_solver} />
            <SolverChip label="B ∧ ¬A" value={verification.b_not_a_solver} />
          </div>
        </div>
      </div>
    </div>
  );
}

type DiffState = "same" | "changed" | "only_a" | "only_b";

interface DiffRow {
  a: Condition | null;
  b: Condition | null;
  state: DiffState;
}

function diffConditions(a: Condition[], b: Condition[]): DiffRow[] {
  const aKeys = a.map(canonicalCondition);
  const bKeys = b.map(canonicalCondition);
  const bUsed = new Array<boolean>(b.length).fill(false);
  const aMatchedToB = new Array<number>(a.length).fill(-1);

  for (let i = 0; i < a.length; i++) {
    for (let j = 0; j < b.length; j++) {
      if (!bUsed[j] && bKeys[j] === aKeys[i]) {
        bUsed[j] = true;
        aMatchedToB[i] = j;
        break;
      }
    }
  }

  const remainingB: number[] = [];
  for (let j = 0; j < b.length; j++) {
    if (!bUsed[j]) remainingB.push(j);
  }

  const rows: DiffRow[] = [];
  let queue = 0;
  for (let i = 0; i < a.length; i++) {
    if (aMatchedToB[i] !== -1) {
      rows.push({ a: a[i], b: b[aMatchedToB[i]], state: "same" });
    } else if (queue < remainingB.length) {
      rows.push({ a: a[i], b: b[remainingB[queue++]], state: "changed" });
    } else {
      rows.push({ a: a[i], b: null, state: "only_a" });
    }
  }
  while (queue < remainingB.length) {
    rows.push({ a: null, b: b[remainingB[queue++]], state: "only_b" });
  }
  return rows;
}

function ConditionView({
  condition,
  fields,
  highlight = false,
}: {
  condition: Condition;
  fields: Record<string, FieldDefinition>;
  highlight?: boolean;
}) {
  if (condition.kind === "atomic") {
    const definition = fields[condition.field] ?? null;
    return (
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-1.5 text-sm">
          <span
            className={cx(
              "font-semibold",
              highlight ? "text-ink" : "text-ink-soft",
            )}
          >
            {fieldLabel(condition.field)}
          </span>
          <span
            className={cx(
              "rounded-md border px-1.5 py-0.5 font-mono text-[13px] font-bold",
              highlight
                ? "border-bad-line bg-white text-bad"
                : "border-line bg-slate-50 text-ink",
            )}
          >
            {condition.op}
          </span>
          <span
            className={cx(
              "rounded-md border px-1.5 py-0.5 font-mono text-[13px] font-semibold tabular-nums",
              highlight
                ? "border-bad-line bg-white text-bad"
                : "border-line bg-slate-50 text-ink",
            )}
          >
            {formatScalar(condition.value, definition)}
          </span>
        </div>
        {condition.description ? (
          <p className="mt-1 text-xs leading-snug text-ink-soft">
            {condition.description}
          </p>
        ) : null}
      </div>
    );
  }

  return (
    <div className="min-w-0">
      <div className="flex flex-wrap items-center gap-1.5 text-sm">
        <span
          className={cx(
            "rounded-md px-1.5 py-0.5 font-mono text-[11px] font-bold",
            condition.op === "NOT"
              ? "bg-warn-soft text-amber-800"
              : "bg-accent-soft text-accent-dark",
          )}
        >
          {condition.op}
        </span>
        <span className="text-xs text-ink-soft">
          {condition.operands.length} condition
          {condition.operands.length === 1 ? "" : "s"}
        </span>
      </div>
      <div className="mt-2 space-y-1.5 border-l-2 border-accent/30 pl-3">
        {condition.operands.map((operand, index) => (
          <ConditionView
            key={index}
            condition={operand}
            fields={fields}
            highlight={highlight}
          />
        ))}
      </div>
    </div>
  );
}

function ConditionCell({
  condition,
  fields,
  highlight,
}: {
  condition: Condition | null;
  fields: Record<string, FieldDefinition>;
  highlight: boolean;
}) {
  if (!condition) {
    return (
      <p className="rounded-lg border border-dashed border-line bg-white/60 px-3 py-2 text-sm italic text-ink-muted">
        Not present in this version
      </p>
    );
  }
  return <ConditionView condition={condition} fields={fields} highlight={highlight} />;
}

function DiffRowView({
  row,
  fieldsA,
  fieldsB,
}: {
  row: DiffRow;
  fieldsA: Record<string, FieldDefinition>;
  fieldsB: Record<string, FieldDefinition>;
}) {
  const chip = {
    same: { label: "Same", className: "border-line bg-white text-ink-muted" },
    changed: { label: "Changed", className: "border-bad-line bg-bad-soft text-bad" },
    only_a: { label: "Only A", className: "border-warn-line bg-warn-soft text-amber-800" },
    only_b: { label: "Only B", className: "border-warn-line bg-warn-soft text-amber-800" },
  }[row.state];
  const changed = row.state !== "same";

  return (
    <div
      className={cx(
        "grid gap-2 rounded-xl border p-3 md:grid-cols-[84px_minmax(0,1fr)_minmax(0,1fr)] md:items-start md:gap-3",
        row.state === "changed"
          ? "border-bad-line bg-bad-soft/40"
          : changed
            ? "border-warn-line bg-warn-soft/50"
            : "border-line bg-white",
      )}
    >
      <div>
        <span
          className={cx(
            "inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide",
            chip.className,
          )}
        >
          {chip.label}
        </span>
      </div>
      <ConditionCell condition={row.a} fields={fieldsA} highlight={changed} />
      <ConditionCell condition={row.b} fields={fieldsB} highlight={changed} />
    </div>
  );
}

function RuleDiffPanel({
  versionA,
  versionB,
}: {
  versionA: PolicyVersion;
  versionB: PolicyVersion;
}) {
  const fieldsA = versionA.rule_set.fields;
  const fieldsB = versionB.rule_set.fields;
  const rows = diffConditions(versionA.rule_set.rules, versionB.rule_set.rules);
  const exceptionRows = diffConditions(
    versionA.rule_set.exceptions,
    versionB.rule_set.exceptions,
  );
  const changedCount =
    rows.filter((row) => row.state !== "same").length +
    exceptionRows.filter((row) => row.state !== "same").length;

  return (
    <Panel className="p-5 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <SectionLabel>Rule logic diff</SectionLabel>
          <h2 className="mt-1 text-lg font-bold tracking-tight">Side-by-side conditions</h2>
        </div>
        <Pill tone={changedCount === 0 ? "ok" : "bad"}>
          {changedCount === 0
            ? "Identical rule text"
            : changedCount === 1
              ? "1 condition differs"
              : `${changedCount} conditions differ`}
        </Pill>
      </div>

      <div className="mt-4 hidden gap-3 px-1 text-xs font-semibold text-ink-soft md:grid md:grid-cols-[84px_minmax(0,1fr)_minmax(0,1fr)]">
        <span>Status</span>
        <span
          className="truncate"
          title={`Version A · ${versionLabelWithSynthetic(versionA)}`}
        >
          Version A · {versionLabelWithSynthetic(versionA)}
        </span>
        <span
          className="truncate"
          title={`Version B · ${versionLabelWithSynthetic(versionB)}`}
        >
          Version B · {versionLabelWithSynthetic(versionB)}
        </span>
      </div>

      <div className="mt-2 space-y-2">
        {rows.length === 0 ? (
          <p className="rounded-xl border border-line bg-canvas px-3.5 py-3 text-sm text-ink-soft">
            No top-level rules are declared in either version.
          </p>
        ) : (
          rows.map((row, index) => (
            <DiffRowView key={index} row={row} fieldsA={fieldsA} fieldsB={fieldsB} />
          ))
        )}
      </div>

      {exceptionRows.length > 0 ? (
        <>
          <p className="mt-5 text-xs font-semibold uppercase tracking-wide text-ink-muted">
            Exceptions
          </p>
          <div className="mt-2 space-y-2">
            {exceptionRows.map((row, index) => (
              <DiffRowView key={index} row={row} fieldsA={fieldsA} fieldsB={fieldsB} />
            ))}
          </div>
        </>
      ) : null}

      <p className="mt-4 text-xs leading-relaxed text-ink-muted">
        Matching conditions are muted. Highlighted rows show where the two versions differ
        — for example a strict <span className="font-mono">&lt;</span> changed to an
        inclusive <span className="font-mono">&lt;=</span>.
      </p>
    </Panel>
  );
}

function WitnessPanel({
  verification,
  versionA,
  versionB,
}: {
  verification: VerificationResult;
  versionA: PolicyVersion;
  versionB: PolicyVersion;
}) {
  if (verification.status === "EQUIVALENT") {
    const domains = describeDomains(versionA.rule_set);
    return (
      <Panel className="p-5 sm:p-6">
        <SectionLabel>Counterexample search</SectionLabel>
        <div className="mt-3 flex items-start gap-3 rounded-xl border border-ok-line bg-ok-soft p-4">
          <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0 text-ok" aria-hidden="true" />
          <div className="min-w-0">
            <p className="text-sm font-semibold text-emerald-900">
              No separating profile exists
            </p>
            <p className="mt-1 text-sm leading-relaxed text-emerald-900/80">
              Z3 proved that every applicant profile in the shared universe gets the same
              outcome under both versions.
            </p>
            {domains.length > 0 ? (
              <p className="mt-2 text-xs leading-relaxed text-emerald-900/80">
                Shared declared domains: {domains.join(" · ")}
              </p>
            ) : null}
          </div>
        </div>
      </Panel>
    );
  }

  if (verification.counterexamples.length === 0) {
    return (
      <Panel className="p-5 sm:p-6">
        <SectionLabel>Counterexample witness</SectionLabel>
        <Notice tone="warn" title="No counterexample was produced" className="mt-3">
          {verification.status === "INVALID"
            ? "The solver was not run because the field universe or field types differ. Align the field declarations in both versions and verify again."
            : "Z3 did not return a counterexample. Review the solver notes and check the rules by hand."}
        </Notice>
      </Panel>
    );
  }

  const allFields = { ...versionA.rule_set.fields, ...versionB.rule_set.fields };

  return (
    <Panel className="p-5 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <SectionLabel>Counterexample witness</SectionLabel>
          <h2 className="mt-1 text-lg font-bold tracking-tight">
            {verification.counterexamples.length === 1
              ? "An applicant profile where outcomes diverge"
              : `${verification.counterexamples.length} applicant profiles where outcomes diverge`}
          </h2>
        </div>
        <Pill tone="bad">Z3-proven · re-validated</Pill>
      </div>

      <div className="mt-4 space-y-4">
        {verification.counterexamples.map((counterexample, index) => (
          <WitnessCard
            key={index}
            counterexample={counterexample}
            versionA={versionA}
            versionB={versionB}
            fields={allFields}
          />
        ))}
      </div>

      <p className="mt-4 text-xs leading-relaxed text-ink-muted">
        The witness satisfies the Rule IR conditions of one version and not the other.
        This is a formal counterexample about the encoded rules, not a legal eligibility
        decision.
      </p>
    </Panel>
  );
}

function WitnessCard({
  counterexample,
  versionA,
  versionB,
  fields,
}: {
  counterexample: Counterexample;
  versionA: PolicyVersion;
  versionB: PolicyVersion;
  fields: Record<string, FieldDefinition>;
}) {
  const aEligible = counterexample.direction === "A_ONLY";
  const bEligible = counterexample.direction === "B_ONLY";
  const entries: WitnessEntry[] = witnessEntries(counterexample.witness, fields);

  return (
    <div className="rounded-2xl border border-line bg-canvas p-4 sm:p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="flex items-center gap-2 text-sm font-semibold text-ink">
          <Scale className="h-4 w-4 text-accent" aria-hidden="true" />
          Z3 witness profile
        </p>
        <Pill tone="neutral">
          {counterexample.direction === "A_ONLY"
            ? "Satisfies Version A only"
            : "Satisfies Version B only"}
        </Pill>
      </div>

      <div className="mt-3 grid grid-cols-2 gap-2.5 sm:grid-cols-4">
        {entries.map((entry) => (
          <div
            key={entry.field}
            className="rounded-xl border border-line bg-white px-3 py-2.5"
          >
            <p className="text-[11px] font-medium uppercase tracking-wide text-ink-muted">
              {entry.label}
            </p>
            <p className="mt-0.5 text-sm font-bold tabular-nums text-ink">
              {entry.value}
            </p>
          </div>
        ))}
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-2">
        <span
          className={cx(
            "inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-sm font-semibold",
            aEligible
              ? "border-ok-line bg-ok-soft text-ok"
              : "border-bad-line bg-bad-soft text-bad",
          )}
        >
          {aEligible ? (
            <ShieldCheck className="h-4 w-4 shrink-0" aria-hidden="true" />
          ) : (
            <ShieldAlert className="h-4 w-4 shrink-0" aria-hidden="true" />
          )}
          Version A · {aEligible ? "Eligible" : "Rejected"}
        </span>
        <span className="text-xs font-medium text-ink-muted" aria-hidden="true">
          vs
        </span>
        <span
          className={cx(
            "inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-sm font-semibold",
            bEligible
              ? "border-ok-line bg-ok-soft text-ok"
              : "border-bad-line bg-bad-soft text-bad",
          )}
        >
          {bEligible ? (
            <ShieldCheck className="h-4 w-4 shrink-0" aria-hidden="true" />
          ) : (
            <ShieldAlert className="h-4 w-4 shrink-0" aria-hidden="true" />
          )}
          Version B · {bEligible ? "Eligible" : "Rejected"}
        </span>
      </div>

      <p className="mt-3 text-xs text-ink-soft">
        <span className="font-semibold">Version A:</span>{" "}
        {versionLabelWithSynthetic(versionA)} ·{" "}
        <span className="font-semibold">Version B:</span>{" "}
        {versionLabelWithSynthetic(versionB)}
      </p>
      <p className="mt-1.5 break-words text-xs leading-relaxed text-ink-muted">
        {counterexample.explanation}
      </p>
    </div>
  );
}

function CheckRow({
  checked,
  onChange,
  label,
}: {
  checked: boolean;
  onChange: () => void;
  label: string;
}) {
  return (
    <label
      className={cx(
        "flex cursor-pointer items-start gap-2.5 rounded-xl border px-3 py-2.5 text-[13px] leading-snug transition-colors",
        checked
          ? "border-ok-line bg-ok-soft text-emerald-900"
          : "border-line bg-white text-ink-soft hover:border-slate-300",
      )}
    >
      <input
        type="checkbox"
        checked={checked}
        onChange={onChange}
        className="mt-0.5 h-4 w-4 shrink-0 accent-emerald-600"
      />
      <span>{label}</span>
    </label>
  );
}

function SolverValue({ value }: { value: SolverStatus }) {
  const tone =
    value === "unsat"
      ? "ok"
      : value === "sat"
        ? "bad"
        : value === "not_run"
          ? "neutral"
          : "warn";
  return (
    <Pill tone={tone}>
      <span className="font-mono uppercase">{value}</span>
    </Pill>
  );
}

function ProofPanel({
  verification,
  versionA,
}: {
  verification: VerificationResult;
  versionA: PolicyVersion;
}) {
  const domains = describeDomains(versionA.rule_set);
  return (
    <Panel className="p-5">
      <div className="flex items-center gap-2">
        <BookOpenCheck className="h-4 w-4 text-ink-muted" aria-hidden="true" />
        <h2 className="text-sm font-bold tracking-tight">Proof details</h2>
      </div>

      <div className="mt-3 space-y-2">
        <div className="flex items-center justify-between gap-3 rounded-lg border border-line bg-canvas px-3 py-2">
          <span className="text-xs text-ink-soft">
            A ∧ ¬B <span className="text-ink-muted">(only A eligible)</span>
          </span>
          <SolverValue value={verification.a_not_b_solver} />
        </div>
        <div className="flex items-center justify-between gap-3 rounded-lg border border-line bg-canvas px-3 py-2">
          <span className="text-xs text-ink-soft">
            B ∧ ¬A <span className="text-ink-muted">(only B eligible)</span>
          </span>
          <SolverValue value={verification.b_not_a_solver} />
        </div>
      </div>

      {domains.length > 0 ? (
        <div className="mt-3">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-ink-muted">
            Declared domains
          </p>
          <ul className="mt-1.5 space-y-1 text-xs leading-relaxed text-ink-soft">
            {domains.map((domain) => (
              <li key={domain}>{domain}</li>
            ))}
          </ul>
        </div>
      ) : null}

      {verification.notes.length > 0 ? (
        <div className="mt-3">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-ink-muted">
            Solver notes
          </p>
          <ul className="mt-1.5 space-y-1 text-xs leading-relaxed text-ink-soft">
            {verification.notes.map((note, index) => (
              <li key={index} className="flex gap-1.5">
                <span aria-hidden="true">•</span>
                <span className="break-words">{note}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      <p className="mt-4 border-t border-line pt-3 text-[11px] leading-relaxed text-ink-muted">
        &ldquo;Eligible&rdquo; means the encoded Rule IR conditions are satisfied. Z3
        proves properties of the encoded rules only. Results are decision support, not
        legal advice.
      </p>
    </Panel>
  );
}
