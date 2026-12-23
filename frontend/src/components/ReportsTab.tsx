"use client";

import { useEffect, useState } from "react";
import { Download, FileJson, Loader2, RefreshCw } from "lucide-react";
import { api, errorMessage } from "@/lib/api";
import { formatTimestamp } from "@/lib/format";
import type { ReportSummary } from "@/lib/types";
import {
  Notice,
  Panel,
  Pill,
  SectionLabel,
  Spinner,
  StatusBadge,
  buttonSecondary,
  cx,
} from "./ui";

interface ReportsTabProps {
  active: boolean;
  refreshToken: number;
}

export default function ReportsTab({ active, refreshToken }: ReportsTabProps) {
  const [reports, setReports] = useState<ReportSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [manualTick, setManualTick] = useState(0);
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const [downloadingId, setDownloadingId] = useState<string | null>(null);

  useEffect(() => {
    if (!active) return;
    let cancelled = false;
    api
      .listReports()
      .then((response) => {
        if (cancelled) return;
        setReports(response.reports);
        setError(null);
        setRefreshing(false);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setError(errorMessage(err, "Could not load saved reports."));
        setRefreshing(false);
      });
    return () => {
      cancelled = true;
    };
  }, [active, refreshToken, manualTick]);

  async function handleDownload(reportId: string) {
    setDownloadError(null);
    setDownloadingId(reportId);
    try {
      await api.downloadReport(reportId);
    } catch (err) {
      setDownloadError(errorMessage(err, "Could not download the report JSON."));
    } finally {
      setDownloadingId(null);
    }
  }

  const loading = reports === null && !error;

  return (
    <div className="space-y-6">
      <Panel className="p-5 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1">
            <SectionLabel>Audit Reports</SectionLabel>
            <h1 className="text-2xl font-bold tracking-tight text-ink sm:text-3xl">
              Saved verification reports
            </h1>
            <p className="max-w-3xl text-sm leading-relaxed text-ink-soft">
              Reports saved through <span className="font-mono text-xs">/api/verify-and-save</span>{" "}
              are stored as JSON files on the backend. Each export includes the inputs, the
              Z3 verdict, any simulated counts, and the disclaimer.
            </p>
          </div>
          <button
            type="button"
            onClick={() => {
              setRefreshing(true);
              setDownloadError(null);
              setManualTick((tick) => tick + 1);
            }}
            className={buttonSecondary}
          >
            <RefreshCw
              className={cx("h-3.5 w-3.5", refreshing && "animate-spin")}
              aria-hidden="true"
            />
            Refresh
          </button>
        </div>

        {reports !== null ? (
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <Pill tone="accent">
              {reports.length} saved report{reports.length === 1 ? "" : "s"}
            </Pill>
            <span className="text-xs text-ink-muted">
              Newest first · stored on this backend only
            </span>
          </div>
        ) : null}
      </Panel>

      <Panel className="p-5 sm:p-6">
        {loading ? (
          <Spinner label="Loading saved reports…" />
        ) : null}

        {error ? (
          <Notice tone="bad" title="Could not load reports">
            <p>{error}</p>
            <button
              type="button"
              onClick={() => {
                setError(null);
                setRefreshing(true);
                setManualTick((tick) => tick + 1);
              }}
              className={cx(buttonSecondary, "mt-2")}
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" /> Retry
            </button>
          </Notice>
        ) : null}

        {downloadError ? (
          <Notice tone="bad" className="mb-4">
            {downloadError}
          </Notice>
        ) : null}

        {reports !== null && reports.length === 0 && !error ? (
          <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-line-strong bg-canvas px-4 py-10 text-center">
            <span className="flex h-11 w-11 items-center justify-center rounded-xl bg-accent-soft text-accent-text">
              <FileJson className="h-5 w-5" aria-hidden="true" />
            </span>
            <p className="mt-3 text-sm font-semibold text-ink">No audit reports yet</p>
            <p className="mt-1 max-w-md text-xs leading-relaxed text-ink-soft">
              Run a comparison in Verify &amp; Demo, tick both human review items, and
              choose &ldquo;Save &amp; Export Audit Report (JSON)&rdquo;. Saved reports
              appear here.
            </p>
          </div>
        ) : null}

        {reports !== null && reports.length > 0 ? (
          <ul className="divide-y divide-line">
            {reports.map((report) => (
              <li
                key={report.report_id}
                className="flex flex-col gap-3 py-4 first:pt-0 last:pb-0 sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="text-sm font-semibold text-ink">
                      {report.title ?? `${report.version_a} vs ${report.version_b}`}
                    </p>
                    <StatusBadge status={report.status} size="sm" />
                    {report.has_simulation ? (
                      <Pill tone="warn">Includes simulated counts</Pill>
                    ) : (
                      <Pill tone="neutral">Verification only</Pill>
                    )}
                  </div>
                  <p className="mt-1 break-all font-mono text-[11px] text-ink-muted">
                    {report.report_id}
                  </p>
                  <p className="mt-1 text-xs text-ink-soft">
                    {formatTimestamp(report.created_at)} · {report.version_a} →{" "}
                    {report.version_b}
                  </p>
                </div>

                <button
                  type="button"
                  onClick={() => handleDownload(report.report_id)}
                  disabled={downloadingId === report.report_id}
                  className={cx(buttonSecondary, "shrink-0")}
                >
                  {downloadingId === report.report_id ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                  ) : (
                    <Download className="h-3.5 w-3.5" aria-hidden="true" />
                  )}
                  {downloadingId === report.report_id ? "Downloading…" : "Download JSON"}
                </button>
              </li>
            ))}
          </ul>
        ) : null}
      </Panel>
    </div>
  );
}
