/** Typed client for the EquiRule AI FastAPI backend. */

import type {
  AlignRequest,
  AlignmentResult,
  DemoDataset,
  DocumentPayload,
  ExtractRequest,
  ExtractionResult,
  HealthStatus,
  PolicyCatalog,
  ReportsListResponse,
  SaveReportResponse,
  SimulateRequest,
  SimulateResponse,
  VerifyAndSaveRequest,
  VerifyRequest,
  VerifyResponse,
} from "./types";

export const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000"
).replace(/\/+$/, "");

export class ApiError extends Error {
  readonly status: number;
  readonly code: string | null;

  constructor(message: string, status: number, code: string | null = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

export function errorMessage(error: unknown, fallback = "Something went wrong."): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

function readErrorDetail(payload: unknown): { message: string; code: string | null } {
  if (typeof payload === "object" && payload !== null && "detail" in payload) {
    const detail = (payload as { detail?: unknown }).detail;
    if (typeof detail === "string") {
      return { message: detail, code: null };
    }
    if (Array.isArray(detail)) {
      const first = detail[0] as { msg?: unknown } | undefined;
      const message =
        typeof first?.msg === "string" ? first.msg : "Request validation failed.";
      return { message, code: "validation_error" };
    }
    if (typeof detail === "object" && detail !== null) {
      const record = detail as Record<string, unknown>;
      const message =
        typeof record.message === "string" ? record.message : "Request failed.";
      const code = typeof record.error === "string" ? record.error : null;
      return { message, code };
    }
  }
  return { message: "The backend returned an unexpected error.", code: null };
}

interface RequestOptions {
  method?: "GET" | "POST";
  json?: unknown;
  formData?: FormData;
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  let body: BodyInit | undefined;
  if (options.formData) {
    body = options.formData;
  } else if (options.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.json);
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method: options.method ?? (body ? "POST" : "GET"),
      headers,
      body,
    });
  } catch {
    throw new ApiError(
      `Cannot reach the backend at ${API_BASE_URL}. Start the FastAPI server and try again.`,
      0,
      "network_error",
    );
  }

  const raw = await response.text();
  let payload: unknown = null;
  if (raw) {
    try {
      payload = JSON.parse(raw) as unknown;
    } catch {
      payload = null;
    }
  }

  if (!response.ok) {
    const { message, code } = readErrorDetail(payload);
    throw new ApiError(message, response.status, code);
  }
  if (payload === null) {
    throw new ApiError("The backend returned an unexpected response.", response.status, "invalid_response");
  }
  return payload as T;
}

function reportExportUrl(reportId: string): string {
  return `${API_BASE_URL}/api/reports/${encodeURIComponent(reportId)}/export?format=json`;
}

async function downloadReport(reportId: string): Promise<void> {
  let response: Response;
  try {
    response = await fetch(reportExportUrl(reportId));
  } catch {
    throw new ApiError(`Cannot reach the backend at ${API_BASE_URL}.`, 0, "network_error");
  }
  if (!response.ok) {
    let payload: unknown = null;
    try {
      payload = (await response.json()) as unknown;
    } catch {
      payload = null;
    }
    const { message, code } = readErrorDetail(payload);
    throw new ApiError(message, response.status, code);
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `${reportId}.json`;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

export const api = {
  getHealth: (): Promise<HealthStatus> => request<HealthStatus>("/api/health"),

  getDemoMahapola: (): Promise<DemoDataset> =>
    request<DemoDataset>("/api/demo/mahapola"),

  getPolicyCatalog: (): Promise<PolicyCatalog> =>
    request<PolicyCatalog>("/api/policies/catalog"),

  ingestText: (input: {
    text: string;
    source_name?: string;
    language?: string;
  }): Promise<DocumentPayload> =>
    request<DocumentPayload>("/api/ingest", { json: input }),

  ingestFile: (file: File, language?: string): Promise<DocumentPayload> => {
    const formData = new FormData();
    formData.append("file", file);
    if (language) formData.append("language", language);
    return request<DocumentPayload>("/api/ingest", { formData });
  },

  extract: (input: ExtractRequest): Promise<ExtractionResult> =>
    request<ExtractionResult>("/api/extract", { json: input }),

  alignClauses: (input: AlignRequest): Promise<AlignmentResult> =>
    request<AlignmentResult>("/api/align", { json: input }),

  verify: (input: VerifyRequest): Promise<VerifyResponse> =>
    request<VerifyResponse>("/api/verify", { json: input }),

  simulate: (input: SimulateRequest): Promise<SimulateResponse> =>
    request<SimulateResponse>("/api/simulate", { json: input }),

  verifyAndSave: (input: VerifyAndSaveRequest): Promise<SaveReportResponse> =>
    request<SaveReportResponse>("/api/verify-and-save", { json: input }),

  listReports: (): Promise<ReportsListResponse> =>
    request<ReportsListResponse>("/api/reports"),

  reportExportUrl,
  downloadReport,
};
