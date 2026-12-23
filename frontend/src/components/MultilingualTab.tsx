"use client";

import { useEffect, useRef, useState, type ChangeEvent } from "react";
import {
  ArrowRight,
  ExternalLink,
  FileText,
  FileUp,
  Languages,
  Loader2,
  RefreshCw,
  Scale,
  Send,
  Upload,
} from "lucide-react";
import { ApiError, api, errorMessage } from "@/lib/api";
import { describeCondition, fieldLabel, formatScalar } from "@/lib/format";
import type {
  AlignmentResult,
  CanonicalField,
  Clause,
  DocumentPayload,
  ExtractionProvider,
  ExtractionResult,
  LanguageCode,
  PolicyCatalog,
  PolicyVersion,
  ProviderStatus,
  RealPolicyDocument,
} from "@/lib/types";
import {
  Notice,
  Panel,
  Pill,
  SectionLabel,
  Spinner,
  buttonPrimary,
  buttonSecondary,
  cx,
  inputClass,
} from "./ui";

const LANGUAGES: Array<{ code: LanguageCode; label: string }> = [
  { code: "en", label: "English" },
  { code: "si", label: "සිංහල" },
  { code: "ta", label: "தமிழ்" },
];

const PROVIDERS: Array<{ value: ExtractionProvider; label: string }> = [
  { value: "auto", label: "Auto" },
  { value: "gemini", label: "Gemini" },
  { value: "openai_compat", label: "OpenAI-Compatible / Local" },
];

const PROVIDER_STATUS_TEXT: Record<ExtractionProvider, string> = {
  auto: "Calling the best available provider (Gemini first, then OpenAI-compatible)…",
  gemini: "Calling Gemini through the backend…",
  openai_compat: "Calling the OpenAI-compatible provider…",
};

interface ExtractErrorState {
  status: number;
  code: string | null;
  message: string;
}

interface ExtractErrorNotice {
  tone: "info" | "warn" | "bad";
  title: string;
  body: string;
  hint: string | null;
}

const GEMINI_ENV_HINT = "GEMINI_API_KEY=...";
const COMPAT_ENV_HINT =
  "OPENAI_COMPAT_BASE_URL=... and OPENAI_COMPAT_MODEL=... (plus OPENAI_COMPAT_API_KEY=... when needed)";

function describeExtractError(error: ExtractErrorState): ExtractErrorNotice {
  if (error.code === "gemini_not_configured") {
    return {
      tone: "warn",
      title: "Gemini is not configured",
      body: error.message,
      hint: GEMINI_ENV_HINT,
    };
  }
  if (error.code === "openai_compat_not_configured") {
    return {
      tone: "warn",
      title: "OpenAI-compatible provider is not configured",
      body: error.message,
      hint: COMPAT_ENV_HINT,
    };
  }
  if (
    error.code === "gemini_rate_limited" ||
    error.code === "gemini_unavailable" ||
    error.code === "openai_compat_rate_limited" ||
    error.code === "openai_compat_unavailable"
  ) {
    return {
      tone: "warn",
      title: "AI provider is temporarily unavailable",
      body: `${error.message} No rules were extracted or faked. Try another provider or retry in a moment.`,
      hint: null,
    };
  }
  if (error.code === "empty_input") {
    return {
      tone: "info",
      title: "Add policy text first",
      body: error.message,
      hint: null,
    };
  }
  if (error.code === "extraction_invalid") {
    return {
      tone: "bad",
      title: "The AI provider returned an invalid rule set",
      body: `${error.message} No rules were accepted. Try again or simplify the clause text.`,
      hint: null,
    };
  }
  if (error.code === "extraction_failed") {
    return {
      tone: "bad",
      title: "Extraction failed",
      body: `${error.message} No rules were extracted.`,
      hint: null,
    };
  }
  return {
    tone: "bad",
    title: "Extraction request failed",
    body: error.message,
    hint: null,
  };
}

interface MultilingualTabProps {
  extractedA: ExtractionResult | null;
  extractedB: ExtractionResult | null;
  onExtracted: (side: "A" | "B", result: ExtractionResult | null) => void;
  geminiConfigured: boolean | null;
  providers: ProviderStatus | null;
  onSendToVerifier: (versionA: PolicyVersion, versionB: PolicyVersion) => void;
}

export default function MultilingualTab({
  extractedA,
  extractedB,
  onExtracted,
  geminiConfigured,
  providers,
  onSendToVerifier,
}: MultilingualTabProps) {
  const bothExtracted = extractedA !== null && extractedB !== null;
  const providerStatus: ProviderStatus = providers ?? {
    gemini: geminiConfigured ?? false,
    openai_compat: false,
    openai_compat_model: null,
    default_provider: "auto",
  };
  const [documentA, setDocumentA] = useState<DocumentPayload | null>(null);
  const [documentB, setDocumentB] = useState<DocumentPayload | null>(null);
  const [alignResult, setAlignResult] = useState<AlignmentResult | null>(null);
  const [aligning, setAligning] = useState(false);
  const [alignError, setAlignError] = useState<string | null>(null);
  const [catalog, setCatalog] = useState<PolicyCatalog | null>(null);
  const [catalogError, setCatalogError] = useState<string | null>(null);
  const [catalogTick, setCatalogTick] = useState(0);
  const [loadTarget, setLoadTarget] = useState<"A" | "B">("A");
  const [loadedBySide, setLoadedBySide] = useState<{
    A: { nonce: number; doc: RealPolicyDocument } | null;
    B: { nonce: number; doc: RealPolicyDocument } | null;
  }>({ A: null, B: null });
  const [providersBySide, setProvidersBySide] = useState<
    Record<"A" | "B", ExtractionProvider>
  >({ A: "auto", B: "auto" });

  useEffect(() => {
    let cancelled = false;
    api
      .getPolicyCatalog()
      .then((result) => {
        if (cancelled) return;
        setCatalog(result);
        setCatalogError(null);
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        setCatalog(null);
        setCatalogError(
          errorMessage(error, "Could not load the real public policy catalog."),
        );
      });
    return () => {
      cancelled = true;
    };
  }, [catalogTick]);

  function setSideProvider(side: "A" | "B", value: ExtractionProvider) {
    setProvidersBySide((previous) => ({ ...previous, [side]: value }));
  }

  function loadRealDocument(doc: RealPolicyDocument) {
    const side = loadTarget;
    // Loading a fresh document replaces the draft and align state for that side.
    onExtracted(side, null);
    handleDocument(side, null);
    setLoadedBySide((previous) => ({
      ...previous,
      [side]: { nonce: (previous[side]?.nonce ?? 0) + 1, doc },
    }));
  }

  const canAlign = Boolean(
    documentA &&
      documentB &&
      documentA.clauses.length > 0 &&
      documentB.clauses.length > 0,
  );

  // Version A declares the shared schema. Version B reuses those field ids so Z3
  // can compare both rule sets over one field universe.
  const canonicalFieldsForB: CanonicalField[] | null = extractedA
    ? Object.values(extractedA.version.rule_set.fields).map((field) => ({
        name: field.name,
        type: field.type,
        unit: field.unit,
        description: field.description,
      }))
    : null;
  const fieldSummary =
    extractedA && extractedB
      ? summarizeFieldMatch(extractedA, extractedB)
      : null;

  function handleDocument(side: "A" | "B", payload: DocumentPayload | null) {
    if (side === "A") setDocumentA(payload);
    else setDocumentB(payload);
    setAlignResult(null);
    setAlignError(null);
  }

  async function handleAlign() {
    if (!documentA || !documentB) return;
    setAligning(true);
    setAlignError(null);
    try {
      const sourceClauses: Clause[] = documentA.clauses.map((text, index) => ({
        clause_id: `a-${index + 1}`,
        text,
        language: documentA.language ?? "unknown",
      }));
      const targetClauses: Clause[] = documentB.clauses.map((text, index) => ({
        clause_id: `b-${index + 1}`,
        text,
        language: documentB.language ?? "unknown",
      }));
      const result = await api.alignClauses({
        source_clauses: sourceClauses,
        target_clauses: targetClauses,
      });
      setAlignResult(result);
    } catch (error) {
      setAlignResult(null);
      setAlignError(errorMessage(error, "Clause alignment failed."));
    } finally {
      setAligning(false);
    }
  }

  return (
    <div className="space-y-6">
      <Panel className="p-5 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1">
            <SectionLabel>Multilingual input</SectionLabel>
            <h1 className="text-2xl font-bold tracking-tight text-ink sm:text-3xl">
              Multilingual Policy Input
            </h1>
            <p className="max-w-3xl text-sm leading-relaxed text-ink-soft">
              Upload a PDF or TXT notice, or paste text. The backend keeps Sinhala and
              Tamil UTF-8 text intact, lists clause candidates, and extracts draft rules
              with Gemini or any OpenAI-compatible provider. Every extracted rule is a
              draft that needs human review.
            </p>
          </div>
          <Pill tone="accent" className="shrink-0">
            <Languages className="h-3 w-3" aria-hidden="true" />
            EN · SI · TA
          </Pill>
        </div>

        {geminiConfigured === false && !providerStatus.gemini ? (
          providerStatus.openai_compat ? (
            <Notice
              tone="info"
              title="Gemini is not configured — extraction uses the OpenAI-compatible provider"
              className="mt-4"
            >
              Auto mode reports the honest provider, model, and fallback reason on every
              draft. Gemini is tried first when{" "}
              <span className="font-mono text-xs">GEMINI_API_KEY</span> is added to{" "}
              <span className="font-mono text-xs">backend/.env</span>.
            </Notice>
          ) : (
            <Notice
              tone="warn"
              title="No AI extraction provider is configured on this backend"
              className="mt-4"
            >
              You can still ingest text and PDF files. Rule extraction calls{" "}
              <span className="font-mono text-xs">/api/extract</span>, which returns a clean
              notice until <span className="font-mono text-xs">GEMINI_API_KEY</span>, or{" "}
              <span className="font-mono text-xs">OPENAI_COMPAT_BASE_URL</span> +{" "}
              <span className="font-mono text-xs">OPENAI_COMPAT_MODEL</span>, is added to{" "}
              <span className="font-mono text-xs">backend/.env</span> and the backend is
              restarted. EquiRule AI will not fake extraction results.
            </Notice>
          )
        ) : null}
      </Panel>

      <Panel className="p-5 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <SectionLabel>Real public benchmarks</SectionLabel>
            <h2 className="mt-1 text-lg font-bold tracking-tight text-ink">
              Official Sri Lankan public documents
            </h2>
            <p className="mt-1 max-w-3xl text-xs leading-relaxed text-ink-soft">
              Eligibility clauses transcribed from official 2026 public documents
              (source type <span className="font-mono">real_public_document</span>).
              Controlled mutation benchmarks (Variant A, Variant B, Control) are kept
              separate in Verify &amp; Demo — they are not real-document errors.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold text-ink-soft">Load into</span>
            <div
              className="inline-flex items-center rounded-full border border-line bg-canvas p-1"
              role="group"
              aria-label="Load real public document into version"
            >
              {(["A", "B"] as const).map((side) => (
                <button
                  key={side}
                  type="button"
                  aria-pressed={loadTarget === side}
                  onClick={() => setLoadTarget(side)}
                  className={cx(
                    "rounded-full px-3 py-1 text-xs font-semibold transition-colors",
                    loadTarget === side
                      ? "bg-white text-accent shadow-sm"
                      : "text-ink-soft hover:text-ink",
                  )}
                >
                  Version {side}
                </button>
              ))}
            </div>
          </div>
        </div>

        {catalogError ? (
          <Notice tone="bad" title="Could not load the real public policy catalog" className="mt-4">
            <p>{catalogError}</p>
            <button
              type="button"
              onClick={() => {
                setCatalogError(null);
                setCatalogTick((tick) => tick + 1);
              }}
              className={cx(buttonSecondary, "mt-2")}
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" /> Retry
            </button>
          </Notice>
        ) : null}

        {!catalog && !catalogError ? (
          <div className="mt-4">
            <Spinner label="Loading real public documents…" />
          </div>
        ) : null}

        {catalog && catalog.documents.length > 0 ? (
          <div className="mt-4 flex flex-wrap gap-2">
            {catalog.documents.map((doc) => (
              <div
                key={doc.id}
                className="inline-flex max-w-full flex-wrap items-center gap-1 rounded-full border border-line bg-canvas py-1 pl-3 pr-1"
              >
                <button
                  type="button"
                  onClick={() => loadRealDocument(doc)}
                  title={doc.summary}
                  className="max-w-full break-words text-left text-xs font-semibold text-ink transition-colors hover:text-accent-text"
                >
                  {doc.short_title}
                </button>
                <span className="hidden text-[10px] text-ink-muted sm:inline">
                  · {doc.document_date}
                </span>
                <a
                  href={doc.source_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  aria-label={`Official source for ${doc.short_title}`}
                  className="inline-flex items-center gap-1 rounded-full border border-line bg-white px-2 py-0.5 text-[10px] font-semibold text-accent-text transition-colors hover:bg-accent-soft"
                >
                  Source <ExternalLink className="h-3 w-3" aria-hidden="true" />
                </a>
              </div>
            ))}
          </div>
        ) : null}

        {catalog && catalog.documents.length > 0 ? (
          <p className="mt-3 text-[11px] leading-relaxed text-ink-muted">
            Loading a document fills the selected version with a verbatim excerpt and
            labels it as a real public document. Every extraction is still a draft until
            a human reviews it. Source type:{" "}
            <span className="font-mono">real_public_document</span>.
          </p>
        ) : null}
      </Panel>

      <div className="grid gap-6 lg:grid-cols-2">
        <ExtractPanel
          key={`version-A-${loadedBySide.A?.nonce ?? 0}`}
          side="A"
          initialPrefill={loadedBySide.A?.doc ?? null}
          provider={providersBySide.A}
          onProviderChange={(value) => setSideProvider("A", value)}
          extracted={extractedA}
          onExtracted={(result) => onExtracted("A", result)}
          onDocument={(payload) => handleDocument("A", payload)}
        />
        <ExtractPanel
          key={`version-B-${loadedBySide.B?.nonce ?? 0}`}
          side="B"
          initialPrefill={loadedBySide.B?.doc ?? null}
          provider={providersBySide.B}
          onProviderChange={(value) => setSideProvider("B", value)}
          extracted={extractedB}
          onExtracted={(result) => onExtracted("B", result)}
          onDocument={(payload) => handleDocument("B", payload)}
          canonicalFields={canonicalFieldsForB}
        />
      </div>

      <Panel className="p-5 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <SectionLabel>Cross-lingual alignment</SectionLabel>
            <p className="mt-1 text-sm font-semibold text-ink">
              Match clause candidates across the two versions
            </p>
            <p className="mt-1 max-w-2xl text-xs leading-relaxed text-ink-soft">
              Sends clause candidates from Version A (source) and Version B (target) to{" "}
              <span className="font-mono text-xs">POST /api/align</span>. The result
              reports the method that actually ran. When BGE-M3 is not enabled, the
              backend uses the lightweight fallback and marks ordinal suggestions as
              unverified.
            </p>
          </div>
          <button
            type="button"
            onClick={handleAlign}
            disabled={!canAlign || aligning}
            className={cx(buttonPrimary, "shrink-0")}
          >
            {aligning ? (
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            ) : (
              <Scale className="h-4 w-4" aria-hidden="true" />
            )}
            {aligning ? "Aligning clauses…" : "Align Clauses"}
          </button>
        </div>

        {!canAlign ? (
          <p className="mt-3 text-xs text-ink-muted">
            Ingest text on both sides (at least one clause candidate each) to enable
            alignment.
          </p>
        ) : null}

        {alignError ? (
          <Notice tone="bad" title="Alignment failed" className="mt-4">
            {alignError}
          </Notice>
        ) : null}

        {alignResult ? <AlignmentPreview result={alignResult} /> : null}
      </Panel>

      <Panel className="p-5 sm:p-6">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="min-w-0">
            <SectionLabel>Next step</SectionLabel>
            <p className="mt-1 text-sm font-semibold text-ink">
              Compare the two extracted drafts in the Z3 verifier
            </p>
            <p className="mt-1 max-w-2xl text-xs leading-relaxed text-ink-soft">
              Verification checks only the extracted Rule IR. Confirm each rule and source
              quote against the original notice first. If a version has no rules, the
              result is not a proof of equivalence.
            </p>
            {fieldSummary ? (
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <Pill
                  tone={
                    fieldSummary.onlyA.length > 0 || fieldSummary.onlyB.length > 0
                      ? "warn"
                      : "ok"
                  }
                >
                  Field Match Summary ({fieldSummary.matched.length}/{fieldSummary.total}{" "}
                  matched)
                </Pill>
                {fieldSummary.matched.map((name) => (
                  <code
                    key={name}
                    className="rounded-md border border-line bg-canvas px-2 py-0.5 font-mono text-[11px] text-ink"
                  >
                    {name}
                  </code>
                ))}
                {fieldSummary.onlyA.map((name) => (
                  <code
                    key={`only-a-${name}`}
                    title="Only in Version A"
                    className="rounded-md border border-warn-line bg-warn-soft px-2 py-0.5 font-mono text-[11px] text-warn-text"
                  >
                    A only: {name}
                  </code>
                ))}
                {fieldSummary.onlyB.map((name) => (
                  <code
                    key={`only-b-${name}`}
                    title="Only in Version B"
                    className="rounded-md border border-warn-line bg-warn-soft px-2 py-0.5 font-mono text-[11px] text-warn-text"
                  >
                    B only: {name}
                  </code>
                ))}
                {fieldSummary.onlyA.length > 0 || fieldSummary.onlyB.length > 0 ? (
                  <p className="w-full break-words text-[11px] leading-relaxed text-ink-soft">
                    A different field universe means Z3 cannot compare the rule sets.
                  </p>
                ) : null}
              </div>
            ) : null}
          </div>
          <div className="flex flex-wrap items-center gap-3 sm:shrink-0">
            <div className="flex flex-col gap-1 text-xs text-ink-soft">
              <span className="inline-flex items-center gap-1.5">
                <span
                  className={cx("h-1.5 w-1.5 rounded-full", extractedA ? "bg-ok" : "bg-line-strong")}
                  aria-hidden="true"
                />
                Version A: {extractedA ? "extracted" : "not extracted"}
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span
                  className={cx("h-1.5 w-1.5 rounded-full", extractedB ? "bg-ok" : "bg-line-strong")}
                  aria-hidden="true"
                />
                Version B: {extractedB ? "extracted" : "not extracted"}
              </span>
            </div>
            <button
              type="button"
              disabled={!bothExtracted}
              onClick={() => {
                if (extractedA && extractedB) {
                  onSendToVerifier(extractedA.version, extractedB.version);
                }
              }}
              className={buttonPrimary}
            >
              <Send className="h-4 w-4" aria-hidden="true" />
              Send to Verifier
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        </div>
      </Panel>
    </div>
  );
}

function summarizeFieldMatch(a: ExtractionResult, b: ExtractionResult) {
  const aFields = Object.keys(a.version.rule_set.fields);
  const bFields = Object.keys(b.version.rule_set.fields);
  return {
    matched: aFields.filter((name) => bFields.includes(name)),
    onlyA: aFields.filter((name) => !bFields.includes(name)),
    onlyB: bFields.filter((name) => !aFields.includes(name)),
    total: aFields.length,
  };
}

function ExtractPanel({
  side,
  extracted,
  onExtracted,
  onDocument,
  canonicalFields = null,
  initialPrefill = null,
  provider,
  onProviderChange,
}: {
  side: "A" | "B";
  extracted: ExtractionResult | null;
  onExtracted: (result: ExtractionResult | null) => void;
  onDocument: (payload: DocumentPayload | null) => void;
  canonicalFields?: CanonicalField[] | null;
  initialPrefill?: RealPolicyDocument | null;
  provider: ExtractionProvider;
  onProviderChange: (provider: ExtractionProvider) => void;
}) {
  const [language, setLanguage] = useState<LanguageCode>(() =>
    initialPrefill && (initialPrefill.language === "si" || initialPrefill.language === "ta")
      ? initialPrefill.language
      : "en",
  );
  const [versionLabel, setVersionLabel] = useState(() =>
    initialPrefill
      ? initialPrefill.short_title.slice(0, 200)
      : side === "A"
        ? "Version A"
        : "Version B",
  );
  const [text, setText] = useState(() => initialPrefill?.sample_text ?? "");
  const [document, setDocument] = useState<DocumentPayload | null>(null);
  const [loadedDoc, setLoadedDoc] = useState<RealPolicyDocument | null>(
    () => initialPrefill ?? null,
  );
  const [ingesting, setIngesting] = useState(false);
  const [ingestError, setIngestError] = useState<string | null>(null);
  const [extracting, setExtracting] = useState(false);
  const [extractError, setExtractError] = useState<ExtractErrorState | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  async function handleFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    setIngesting(true);
    setIngestError(null);
    setExtractError(null);
    setLoadedDoc(null);
    onExtracted(null);
    onDocument(null);
    try {
      const payload = await api.ingestFile(file, language);
      setDocument(payload);
      onDocument(payload);
      setText("");
    } catch (error) {
      setDocument(null);
      onDocument(null);
      setIngestError(errorMessage(error, "Could not read the uploaded file."));
    } finally {
      setIngesting(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  }

  function handleTextChange(value: string) {
    setText(value);
    if (loadedDoc) setLoadedDoc(null);
    if (document) {
      setDocument(null);
      onDocument(null);
    }
    if (ingestError) setIngestError(null);
    if (extracted) onExtracted(null);
  }

  async function handleExtract() {
    setExtractError(null);
    setIngestError(null);

    let sourceText = document?.text ?? "";
    if (!sourceText) {
      const trimmed = text.trim();
      if (!trimmed) {
        setExtractError({
          status: 0,
          code: "empty_input",
          message: "Paste policy text or upload a PDF/TXT file first.",
        });
        return;
      }
      setIngesting(true);
      try {
        const payload = await api.ingestText({
          text,
          source_name: `version-${side.toLowerCase()}-pasted.txt`,
          language,
        });
        setDocument(payload);
        onDocument(payload);
        setText("");
        sourceText = payload.text;
      } catch (error) {
        setIngestError(errorMessage(error, "Could not ingest the pasted text."));
        return;
      } finally {
        setIngesting(false);
      }
    }

    setExtracting(true);
    try {
      const result = await api.extract({
        text: sourceText,
        language,
        version_label: versionLabel.trim() || `Version ${side}`,
        version_id: `ui-version-${side.toLowerCase()}`,
        provider,
        ...(canonicalFields && canonicalFields.length > 0
          ? { canonical_fields: canonicalFields }
          : {}),
      });
      onExtracted(result);
    } catch (error) {
      if (error instanceof ApiError) {
        setExtractError({ status: error.status, code: error.code, message: error.message });
      } else {
        setExtractError({
          status: 0,
          code: null,
          message: errorMessage(error, "Extraction failed."),
        });
      }
    } finally {
      setExtracting(false);
    }
  }

  const errorNotice = extractError ? describeExtractError(extractError) : null;
  const textId = `policy-text-${side}`;

  return (
    <Panel className="flex min-w-0 flex-col p-5 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <SectionLabel>Version {side}</SectionLabel>
          <div className="mt-1 flex flex-wrap items-center gap-2">
            <h2 className="text-lg font-bold tracking-tight text-ink">
              {side === "A" ? "Version A (Reference)" : "Version B (Comparison)"}
            </h2>
            {side === "B" && canonicalFields && canonicalFields.length > 0 ? (
              <span className="inline-flex items-center rounded-full bg-accent-soft px-2.5 py-0.5 text-[11px] font-semibold text-accent-text">
                Schema-guided extraction
              </span>
            ) : null}
          </div>
        </div>
        <Pill tone={extracted ? "ok" : "neutral"}>
          {extracted ? "Draft extracted" : "No draft yet"}
        </Pill>
      </div>

      <div className="mt-4 grid gap-3 sm:grid-cols-2">
        <div>
          <p className="text-xs font-semibold text-ink-soft">Source language</p>
          <div
            className="mt-1.5 inline-flex items-center rounded-full border border-line bg-canvas p-1"
            role="group"
            aria-label={`Source language for Version ${side}`}
          >
            {LANGUAGES.map((item) => (
              <button
                key={item.code}
                type="button"
                aria-pressed={language === item.code}
                onClick={() => setLanguage(item.code)}
                className={cx(
                  "rounded-full px-3 py-1 text-sm font-semibold transition-colors",
                  language === item.code
                    ? "bg-white text-accent shadow-sm"
                    : "text-ink-soft hover:text-ink",
                )}
              >
                {item.label}
              </button>
            ))}
          </div>
        </div>
        <label className="block">
          <span className="text-xs font-semibold text-ink-soft">
            Version label (stored with the rules)
          </span>
          <input
            type="text"
            value={versionLabel}
            maxLength={200}
            onChange={(event) => setVersionLabel(event.target.value)}
            className={cx(inputClass, "mt-1.5")}
          />
        </label>
      </div>

      <div className="mt-4">
        <p className="text-xs font-semibold text-ink-soft">AI provider</p>
        <div
          className="mt-1.5 inline-flex flex-wrap items-center rounded-full border border-line bg-canvas p-1"
          role="group"
          aria-label={`AI provider for Version ${side}`}
        >
          {PROVIDERS.map((item) => (
            <button
              key={item.value}
              type="button"
              aria-pressed={provider === item.value}
              onClick={() => onProviderChange(item.value)}
              className={cx(
                "rounded-full px-3 py-1 text-xs font-semibold transition-colors",
                provider === item.value
                  ? "bg-white text-accent shadow-sm"
                  : "text-ink-soft hover:text-ink",
              )}
            >
              {item.label}
            </button>
          ))}
        </div>
        <p className="mt-1 text-[11px] leading-relaxed text-ink-muted">
          Auto tries Gemini first and falls back to the OpenAI-compatible provider on
          rate limits or unavailability. Local Ollama / LM Studio works through the
          OpenAI-compatible option.
        </p>
      </div>

      <div className="mt-4 space-y-3">
        {loadedDoc ? (
          <div className="rounded-xl border border-[#d5d2ff] bg-accent-soft p-3.5">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="min-w-0">
                <p className="flex items-center gap-2 text-sm font-semibold text-accent-text">
                  <FileText className="h-4 w-4 shrink-0" aria-hidden="true" />
                  <span className="break-words">{loadedDoc.short_title}</span>
                </p>
                <p className="mt-1 break-words text-[11px] leading-relaxed text-ink-soft">
                  {loadedDoc.institution} · {loadedDoc.document_date}
                  {loadedDoc.application_deadline
                    ? ` · deadline ${loadedDoc.application_deadline}`
                    : ""}{" "}
                  · <span className="font-mono">real_public_document</span>
                </p>
                {loadedDoc.text_source ? (
                  <p className="mt-1 break-words text-[11px] leading-relaxed text-ink-muted">
                    {loadedDoc.text_source}
                  </p>
                ) : null}
              </div>
              <button
                type="button"
                onClick={() => setLoadedDoc(null)}
                className="text-xs font-semibold text-ink-soft underline-offset-2 hover:text-ink hover:underline"
              >
                Dismiss
              </button>
            </div>
            <a
              href={loadedDoc.source_url}
              target="_blank"
              rel="noopener noreferrer"
              className="mt-2 inline-flex items-center gap-1.5 rounded-full border border-line bg-white px-2.5 py-1 text-[11px] font-semibold text-accent-text transition-colors hover:bg-canvas"
            >
              Official source
              <ExternalLink className="h-3 w-3" aria-hidden="true" />
            </a>
          </div>
        ) : null}

        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-dashed border-line-strong bg-canvas p-4">
          <div className="flex min-w-0 items-center gap-3">
            <FileUp className="h-5 w-5 shrink-0 text-accent" aria-hidden="true" />
            <div className="min-w-0">
              <p className="text-sm font-semibold text-ink">Upload PDF or TXT gazette</p>
              <p className="mt-0.5 break-words text-xs text-ink-soft">
                UTF-8 plain text or text-based PDF up to 10 MB
              </p>
            </div>
          </div>
          <label
            className={cx(
              "inline-flex shrink-0 cursor-pointer items-center justify-center gap-2 rounded-lg border border-line-strong bg-white px-3.5 py-2 text-sm font-semibold text-ink transition-colors hover:bg-canvas",
              (ingesting || extracting) && "pointer-events-none opacity-50",
            )}
          >
            {ingesting ? (
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            ) : (
              <Upload className="h-4 w-4" aria-hidden="true" />
            )}
            {ingesting ? "Reading…" : "Browse"}
            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,.txt,text/plain,application/pdf"
              className="sr-only"
              onChange={handleFile}
              disabled={ingesting || extracting}
            />
          </label>
        </div>

        {ingestError ? (
          <Notice tone="bad" title="Ingest failed">
            {ingestError}
          </Notice>
        ) : null}

        {document ? (
          <div className="rounded-xl border border-line bg-canvas p-3.5">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="min-w-0">
                <p className="flex items-center gap-2 text-sm font-semibold text-ink">
                  <FileText className="h-4 w-4 shrink-0 text-accent" aria-hidden="true" />
                  <span className="truncate">{document.source_name}</span>
                </p>
                <p className="mt-1 text-xs text-ink-soft">
                  {document.content_type === "pdf" ? "PDF" : "Text"} ·{" "}
                  {document.page_count} page{document.page_count === 1 ? "" : "s"} ·{" "}
                  {document.total_chars.toLocaleString("en-US")} characters ·{" "}
                  {document.clauses.length} clause candidate
                  {document.clauses.length === 1 ? "" : "s"}
                  {document.encoding ? ` · ${document.encoding}` : ""}
                </p>
              </div>
              <button
                type="button"
                onClick={() => {
                  setDocument(null);
                  setLoadedDoc(null);
                  onDocument(null);
                  setIngestError(null);
                }}
                className="text-xs font-semibold text-ink-soft underline-offset-2 hover:text-ink hover:underline"
              >
                Remove
              </button>
            </div>

            <details className="mt-2">
              <summary className="text-xs font-semibold text-accent">
                Show ingested text
              </summary>
              <pre className="mt-2 max-h-56 overflow-auto whitespace-pre-wrap break-words rounded-lg border border-line bg-white p-3 font-sans text-xs leading-relaxed text-ink">
                {document.text}
              </pre>
            </details>

            {document.clauses.length > 0 ? (
              <details className="mt-2">
                <summary className="text-xs font-semibold text-accent">
                  Show clause candidates ({document.clauses.length})
                </summary>
                <ol className="mt-2 max-h-56 space-y-1.5 overflow-auto rounded-lg border border-line bg-white p-3 text-xs leading-relaxed text-ink-soft">
                  {document.clauses.map((clause, index) => (
                    <li key={index} className="flex gap-2">
                      <span className="shrink-0 font-mono text-ink-muted">{index + 1}.</span>
                      <span className="break-words">{clause}</span>
                    </li>
                  ))}
                </ol>
              </details>
            ) : null}
          </div>
        ) : (
          <div>
            <label htmlFor={textId} className="text-xs font-semibold text-ink-soft">
              Or paste the policy text
            </label>
            <textarea
              id={textId}
              lang={language}
              value={text}
              onChange={(event) => handleTextChange(event.target.value)}
              rows={9}
              placeholder={
                language === "si"
                  ? "ප්‍රතිපත්ති පෙළ මෙහි අලවන්න…"
                  : language === "ta"
                    ? "கொள்கை உரையை இங்கே ஒட்டவும்…"
                    : "Paste the policy notice or clauses here…"
              }
              className={cx(inputClass, "mt-1.5 resize-y leading-relaxed")}
            />
          </div>
        )}
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={handleExtract}
          disabled={extracting || ingesting}
          className={buttonPrimary}
        >
          {extracting ? (
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
          ) : (
            <FileUp className="h-4 w-4" aria-hidden="true" />
          )}
          {extracting ? "Extracting rules…" : "Extract Rules"}
        </button>
        {extracted ? (
          <button
            type="button"
            onClick={() => onExtracted(null)}
            className={buttonSecondary}
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" /> Clear draft
          </button>
        ) : null}
        <span className="text-xs text-ink-muted">
          {extracting
            ? PROVIDER_STATUS_TEXT[provider]
            : "Draft rules only — review each one."}
        </span>
      </div>

      {errorNotice ? (
        <Notice tone={errorNotice.tone} title={errorNotice.title} className="mt-4">
          <p>{errorNotice.body}</p>
          {errorNotice.hint ? (
            <p className="mt-1.5">
              Add <span className="font-mono text-xs">{errorNotice.hint}</span> to{" "}
              <span className="font-mono text-xs">backend/.env</span>, restart the backend,
              then try again. No rules were extracted or faked.
            </p>
          ) : null}
        </Notice>
      ) : null}

      {extracted ? <ExtractionPreview result={extracted} /> : null}
    </Panel>
  );
}

function AlignmentPreview({ result }: { result: AlignmentResult }) {
  const isFallback = result.method_used === "lightweight-fallback";
  const unmatchedSource = result.unmatched_source.map((c) => c.clause_id).join(", ");
  const unmatchedTarget = result.unmatched_target.map((c) => c.clause_id).join(", ");

  return (
    <div className="mt-4 rounded-xl border border-line bg-canvas p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm font-semibold text-ink">Alignment result</p>
        <div className="flex flex-wrap items-center gap-2">
          <Pill tone={isFallback ? "warn" : "ok"}>
            {isFallback ? "Method: lightweight fallback" : `Method: ${result.method_used}`}
          </Pill>
          <Pill tone="neutral">
            BGE-M3 {result.bge_m3_available ? "available" : "not enabled"}
          </Pill>
        </div>
      </div>

      <p className="mt-1 break-words text-xs leading-relaxed text-ink-soft">
        method_used: <span className="font-mono">{result.method_used}</span>
        {result.encoder_name ? (
          <>
            {" "}
            · encoder <span className="font-mono">{result.encoder_name}</span>
          </>
        ) : null}{" "}
        · {result.matches.length} match{result.matches.length === 1 ? "" : "es"} ·{" "}
        {result.unmatched_source.length} unmatched source ·{" "}
        {result.unmatched_target.length} unmatched target
      </p>

      {result.matches.length === 0 ? (
        <p className="mt-3 text-xs text-ink-soft">No clause pairs were returned.</p>
      ) : (
        <ul className="mt-3 max-h-72 space-y-2 overflow-auto">
          {result.matches.map((match, index) => (
            <li key={index} className="rounded-lg border border-line bg-white p-2.5">
              <div className="flex flex-wrap items-center gap-2 text-[11px] text-ink-soft">
                <span className="font-mono font-semibold text-ink">
                  {match.source_clause.clause_id} → {match.target_clause.clause_id}
                </span>
                <Pill tone={match.aligned ? "ok" : "warn"}>
                  {match.aligned ? "Aligned" : "Needs review"}
                </Pill>
                <span>
                  method <span className="font-mono">{match.method}</span>
                </span>
                <span>
                  score <span className="font-mono tabular-nums">{match.score.toFixed(2)}</span>
                </span>
              </div>
              <p className="mt-1.5 break-words text-xs leading-relaxed text-ink">
                <span className="text-ink-muted">A:</span> {match.source_clause.text}
              </p>
              <p className="mt-0.5 break-words text-xs leading-relaxed text-ink">
                <span className="text-ink-muted">B:</span> {match.target_clause.text}
              </p>
            </li>
          ))}
        </ul>
      )}

      {result.unmatched_source.length > 0 || result.unmatched_target.length > 0 ? (
        <p className="mt-2 break-words text-[11px] leading-relaxed text-ink-muted">
          Unmatched source: {unmatchedSource || "none"} · Unmatched target:{" "}
          {unmatchedTarget || "none"}
        </p>
      ) : null}

      {result.notes.length > 0 ? (
        <ul className="mt-2 space-y-1 text-[11px] leading-relaxed text-ink-soft">
          {result.notes.map((note, index) => (
            <li key={index} className="flex gap-1.5">
              <span aria-hidden="true">•</span>
              <span className="break-words">{note}</span>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

function providerDisplayName(provider: string | undefined): string {
  if (provider === "gemini") return "Gemini";
  if (provider === "openai_compat") return "OpenAI-compatible";
  return provider ?? "unknown";
}

function ExtractionPreview({ result }: { result: ExtractionResult }) {
  const version = result.version;
  const ruleSet = version.rule_set;
  const fieldList = Object.values(ruleSet.fields);

  return (
    <div className="mt-4 rounded-xl border border-line bg-canvas p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm font-semibold text-ink">Extracted draft preview</p>
        <Pill tone="warn">Pending human review</Pill>
      </div>

      <p className="mt-1 text-xs leading-relaxed text-ink-soft">
        {version.label} · language <span className="font-mono">{result.language}</span> ·
        method <span className="font-mono">{result.extraction_method}</span>
      </p>

      <div className="mt-2 flex flex-wrap items-center gap-2">
        <Pill tone="accent">
          Provider: {providerDisplayName(result.provider_used)}
        </Pill>
        <Pill tone="neutral">
          Model:{" "}
          <span className="font-mono">{result.model_used || result.model}</span>
        </Pill>
        {result.fallback_reason ? (
          <Pill tone="warn" title={result.fallback_reason}>
            Fallback used
          </Pill>
        ) : null}
      </div>
      {result.fallback_reason ? (
        <p className="mt-1.5 break-words text-[11px] leading-relaxed text-warn-text">
          Fallback reason: {result.fallback_reason}
        </p>
      ) : null}

      {fieldList.length > 0 ? (
        <div className="mt-3">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-ink-muted">
            Fields
          </p>
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {fieldList.map((field) => (
              <span
                key={field.name}
                title={field.description ?? undefined}
                className="inline-flex items-center gap-1 rounded-md border border-line bg-white px-2 py-0.5 text-[11px] text-ink-soft"
              >
                <span className="font-mono font-semibold text-ink">{field.name}</span>
                <span>{field.type}</span>
                {field.unit ? <span>· {field.unit}</span> : null}
                {field.domain && (field.domain.min !== null || field.domain.max !== null) ? (
                  <span>
                    · {field.domain.min ?? "…"}–{field.domain.max ?? "…"}
                  </span>
                ) : null}
              </span>
            ))}
          </div>
        </div>
      ) : null}

      <div className="mt-3">
        <p className="text-[11px] font-semibold uppercase tracking-wide text-ink-muted">
          Extracted rules ({ruleSet.rules.length})
        </p>
        {ruleSet.rules.length === 0 ? (
          <p className="mt-1.5 text-xs text-ink-soft">
            No rules were extracted from this text. Check the notes below.
          </p>
        ) : (
          <ol className="mt-1.5 space-y-1.5">
            {ruleSet.rules.map((rule, index) => (
              <li
                key={index}
                className="flex gap-2 rounded-lg border border-line bg-white px-2.5 py-2 text-xs leading-relaxed text-ink"
              >
                <span className="shrink-0 font-mono text-ink-muted">{index + 1}.</span>
                <span className="min-w-0 break-words font-mono">
                  {describeCondition(rule)}
                </span>
              </li>
            ))}
          </ol>
        )}
      </div>

      {ruleSet.exceptions.length > 0 ? (
        <div className="mt-3">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-ink-muted">
            Exceptions ({ruleSet.exceptions.length})
          </p>
          <ol className="mt-1.5 space-y-1.5">
            {ruleSet.exceptions.map((exception, index) => (
              <li
                key={index}
                className="flex gap-2 rounded-lg border border-warn-line bg-warn-soft/60 px-2.5 py-2 text-xs leading-relaxed text-ink"
              >
                <span className="shrink-0 font-mono text-ink-muted">{index + 1}.</span>
                <span className="min-w-0 break-words font-mono">
                  {describeCondition(exception)}
                </span>
              </li>
            ))}
          </ol>
        </div>
      ) : null}

      {result.evidence.length > 0 ? (
        <div className="mt-3">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-ink-muted">
            Source evidence ({result.evidence.length})
          </p>
          <ul className="mt-1.5 space-y-2">
            {result.evidence.map((item, index) => (
              <li key={index} className="rounded-lg border border-line bg-white p-2.5">
                <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-ink-soft">
                  <span className="font-mono font-semibold text-ink">
                    {fieldLabel(item.field)} {item.op}{" "}
                    {formatScalar(item.value, ruleSet.fields[item.field] ?? null)}
                  </span>
                  <span className="font-mono">{item.language}</span>
                  {item.confidence !== null ? (
                    <span>confidence {item.confidence.toFixed(2)}</span>
                  ) : null}
                </p>
                {item.source_quote ? (
                  <blockquote className="mt-1.5 border-l-2 border-accent/40 pl-2.5 text-xs italic leading-relaxed text-ink">
                    {item.source_quote}
                  </blockquote>
                ) : (
                  <p className="mt-1 text-[11px] italic text-ink-muted">
                    No source quote was returned for this rule.
                  </p>
                )}
                {item.extraction_notes ? (
                  <p className="mt-1 text-[11px] leading-relaxed text-ink-muted">
                    {item.extraction_notes}
                  </p>
                ) : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {result.notes.length > 0 ? (
        <div className="mt-3">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-ink-muted">
            Extraction notes and warnings
          </p>
          <ul className="mt-1.5 space-y-1 text-xs leading-relaxed text-amber-900">
            {result.notes.map((note, index) => (
              <li key={index} className="flex gap-1.5">
                <span aria-hidden="true">•</span>
                <span className="break-words">{note}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      <p className="mt-3 border-t border-line pt-2.5 text-[11px] leading-relaxed text-ink-muted">
        Draft extraction from the document text. Check every rule and quote against the
        original notice before verification or any real decision.
      </p>
    </div>
  );
}
