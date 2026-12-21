/** Formatting and diff helpers for Rule IR values. */

import type {
  Condition,
  FieldDefinition,
  PolicyVersion,
  Profile,
  RuleSet,
  ScalarValue,
} from "./types";

const FIELD_LABELS: Record<string, string> = {
  age: "Age",
  annual_parental_income: "Annual parental income",
  previous_scholarship: "Previous scholarship",
  currently_employed: "Currently employed",
};

export function fieldLabel(field: string): string {
  const known = FIELD_LABELS[field];
  if (known) return known;
  const spaced = field.replace(/_/g, " ").trim();
  return spaced ? spaced.charAt(0).toUpperCase() + spaced.slice(1) : field;
}

const numberFormatter = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 });

export function formatScalar(
  value: ScalarValue,
  definition?: FieldDefinition | null,
): string {
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "number") {
    const formatted = numberFormatter.format(value);
    const unit = definition?.unit?.trim();
    if (!unit) return formatted;
    if (unit.toUpperCase() === "LKR") return `LKR ${formatted}`;
    if (unit.toLowerCase() === "years" || unit.toLowerCase() === "year") return formatted;
    return `${formatted} ${unit}`;
  }
  return value;
}

function canonicalValue(value: ScalarValue): string {
  if (typeof value === "boolean") return value ? "True" : "False";
  if (typeof value === "string") return `"${value}"`;
  return String(value);
}

/** Mirrors the backend `format_condition` output for stable comparisons. */
export function canonicalCondition(condition: Condition): string {
  if (condition.kind === "atomic") {
    return `${condition.field} ${condition.op} ${canonicalValue(condition.value)}`;
  }
  if (condition.op === "NOT") {
    return `NOT (${canonicalCondition(condition.operands[0])})`;
  }
  return `(${condition.operands.map(canonicalCondition).join(` ${condition.op} `)})`;
}

export function describeCondition(condition: Condition): string {
  if (condition.kind === "atomic") {
    return `${fieldLabel(condition.field)} ${condition.op} ${formatScalar(condition.value)}`;
  }
  if (condition.op === "NOT") {
    return `NOT (${describeCondition(condition.operands[0])})`;
  }
  return `(${condition.operands.map(describeCondition).join(` ${condition.op} `)})`;
}

export interface WitnessEntry {
  field: string;
  label: string;
  value: string;
}

export function witnessEntries(
  witness: Profile,
  fields: Record<string, FieldDefinition>,
): WitnessEntry[] {
  return Object.entries(witness).map(([field, value]) => ({
    field,
    label: fieldLabel(field),
    value: formatScalar(value, fields[field] ?? null),
  }));
}

/** Same deterministic cartesian order as the backend `build_profiles`. */
export function buildGridProfiles(grid: Record<string, ScalarValue[]>): Profile[] {
  const names = Object.keys(grid);
  if (names.length === 0) return [];
  let profiles: Profile[] = [{}];
  for (const name of names) {
    const values = grid[name] ?? [];
    const next: Profile[] = [];
    for (const profile of profiles) {
      for (const value of values) next.push({ ...profile, [name]: value });
    }
    profiles = next;
  }
  return profiles;
}

/** Append "(synthetic)" only when the label does not already say it. */
export function versionLabelWithSynthetic(version: PolicyVersion): string {
  if (!version.is_synthetic) return version.label;
  return /synthetic/i.test(version.label) ? version.label : `${version.label} (synthetic)`;
}

export function describeDomains(ruleSet: RuleSet): string[] {
  const parts: string[] = [];
  for (const [name, definition] of Object.entries(ruleSet.fields)) {
    const domain = definition.domain;
    if (!domain || (domain.min === null && domain.max === null)) continue;
    const min = domain.min === null ? "..." : formatScalar(domain.min, definition);
    const max = domain.max === null ? "..." : formatScalar(domain.max, definition);
    parts.push(`${fieldLabel(name)}: ${min} to ${max}`);
  }
  return parts;
}

export function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}
