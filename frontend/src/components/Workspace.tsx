"use client";

import { useCallback, useEffect, useState } from "react";
import { api, errorMessage } from "@/lib/api";
import type {
  CustomPair,
  DemoDataset,
  ExtractionResult,
  HealthStatus,
  PolicyVersion,
  TabId,
} from "@/lib/types";
import Header from "./Header";
import MultilingualTab from "./MultilingualTab";
import ReportsTab from "./ReportsTab";
import SimulatorTab from "./SimulatorTab";
import VerifyTab, { type VerifySelection } from "./VerifyTab";

export default function Workspace() {
  const [tab, setTab] = useState<TabId>("verify");

  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [healthLoading, setHealthLoading] = useState(true);
  const [healthTick, setHealthTick] = useState(0);

  const [demo, setDemo] = useState<DemoDataset | null>(null);
  const [demoError, setDemoError] = useState<string | null>(null);
  const [demoLoading, setDemoLoading] = useState(true);
  const [demoTick, setDemoTick] = useState(0);

  const [selection, setSelection] = useState<VerifySelection>("baseline_vs_variant_a");
  const [customPair, setCustomPair] = useState<CustomPair | null>(null);
  const [extractedA, setExtractedA] = useState<ExtractionResult | null>(null);
  const [extractedB, setExtractedB] = useState<ExtractionResult | null>(null);
  const [reportsTick, setReportsTick] = useState(0);

  useEffect(() => {
    let cancelled = false;
    api
      .getHealth()
      .then((result) => {
        if (cancelled) return;
        setHealth(result);
        setHealthError(null);
        setHealthLoading(false);
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        setHealth(null);
        setHealthError(errorMessage(error, "Backend health check failed."));
        setHealthLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [healthTick]);

  useEffect(() => {
    let cancelled = false;
    api
      .getDemoMahapola()
      .then((result) => {
        if (cancelled) return;
        setDemo(result);
        setDemoError(null);
        setDemoLoading(false);
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        setDemo(null);
        setDemoError(errorMessage(error, "Could not load the Mahapola demo dataset."));
        setDemoLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [demoTick]);

  const retryHealth = useCallback(() => {
    setHealthLoading(true);
    setHealthTick((tick) => tick + 1);
  }, []);

  const retryDemo = useCallback(() => {
    setDemoLoading(true);
    setDemoTick((tick) => tick + 1);
  }, []);

  const handleExtracted = useCallback(
    (side: "A" | "B", result: ExtractionResult | null) => {
      if (side === "A") setExtractedA(result);
      else setExtractedB(result);
    },
    [],
  );

  const handleSendToVerifier = useCallback(
    (versionA: PolicyVersion, versionB: PolicyVersion) => {
      setCustomPair((previous) => ({
        versionA,
        versionB,
        revision: (previous?.revision ?? 0) + 1,
      }));
      setSelection("custom");
      setTab("verify");
    },
    [],
  );

  const handleReportSaved = useCallback(() => {
    setReportsTick((tick) => tick + 1);
  }, []);

  return (
    <div className="flex min-h-screen flex-col bg-canvas">
      <Header
        health={health}
        healthLoading={healthLoading}
        healthError={healthError}
        onRetryHealth={retryHealth}
        activeTab={tab}
        onTabChange={setTab}
      />

      <main className="w-full flex-1">
        <div id="panel-verify" role="tabpanel" aria-labelledby="tab-verify" hidden={tab !== "verify"}>
          <VerifyTab
            demo={demo}
            demoLoading={demoLoading}
            demoError={demoError}
            onRetryDemo={retryDemo}
            selection={selection}
            onSelectionChange={setSelection}
            customPair={customPair}
            onReportSaved={handleReportSaved}
          />
        </div>

        <div
          id="panel-simulator"
          role="tabpanel"
          aria-labelledby="tab-simulator"
          hidden={tab !== "simulator"}
        >
          <div className="mx-auto w-full max-w-7xl px-4 py-8 sm:px-6 lg:px-8 lg:py-10">
            <SimulatorTab
              demo={demo}
              demoLoading={demoLoading}
              demoError={demoError}
              onRetryDemo={retryDemo}
              active={tab === "simulator"}
            />
          </div>
        </div>

        <div
          id="panel-multilingual"
          role="tabpanel"
          aria-labelledby="tab-multilingual"
          hidden={tab !== "multilingual"}
        >
          <div className="mx-auto w-full max-w-7xl px-4 py-8 sm:px-6 lg:px-8 lg:py-10">
            <MultilingualTab
              extractedA={extractedA}
              extractedB={extractedB}
              onExtracted={handleExtracted}
              geminiConfigured={health ? health.gemini_configured : null}
              providers={health ? (health.providers ?? null) : null}
              onSendToVerifier={handleSendToVerifier}
            />
          </div>
        </div>

        <div
          id="panel-reports"
          role="tabpanel"
          aria-labelledby="tab-reports"
          hidden={tab !== "reports"}
        >
          <div className="mx-auto w-full max-w-7xl px-4 py-8 sm:px-6 lg:px-8 lg:py-10">
            <ReportsTab active={tab === "reports"} refreshToken={reportsTick} />
          </div>
        </div>
      </main>

      <footer className="border-t border-line bg-white">
        <div className="mx-auto flex w-full max-w-7xl flex-col gap-1 px-4 py-6 text-xs text-ink-muted sm:flex-row sm:items-center sm:justify-between sm:px-6 lg:px-8">
          <p>EquiRule AI · ForgeHacks December 2026 · AI for Social Good</p>
          <p>Deterministic Z3 checks · Simulated synthetic profiles · Not legal advice</p>
        </div>
      </footer>
    </div>
  );
}
