/**
 * LabelFlow API Client
 */

import {
  BackendHealthResponse,
  BackendValidationResponse,
  ProcessingConfig,
  ProcessingJobResponse,
  UploadInspectionResponse,
} from "./types";
import { getLocalProcessingHistory } from "./localHistory";

function getRequestAuthHeaders(): Record<string, string> {
  const headers: Record<string, string> = {};
  if (typeof window !== "undefined") {
    const token =
      localStorage.getItem("labelflow_jwt_token") ||
      localStorage.getItem("labelflow_token");
    if (token) {
      headers["Authorization"] = `Bearer ${token}`;
    }
  }
  return headers;
}

/**
 * Dynamic API Base URL resolution:
 * - When in browser on localhost/127.0.0.1 -> targets http://localhost:8000/api/v1 (Local Python backend)
 * - When in browser on Vercel/production -> targets https://lablecropper.onrender.com/api/v1 (Render backend)
 * - Or uses NEXT_PUBLIC_API_URL environment variable if explicitly set
 */
export function getApiBaseUrl(): string {
  if (process.env.NEXT_PUBLIC_API_URL) {
    return process.env.NEXT_PUBLIC_API_URL;
  }
  if (typeof window !== "undefined") {
    const host = window.location.hostname;
    if (host === "localhost" || host === "127.0.0.1") {
      return "http://localhost:8000/api/v1";
    }
    // On production custom domain (EC2 / Nginx reverse proxy), use same-origin /api/v1
    return `${window.location.origin}/api/v1`;
  }
  return "https://lablecropper.onrender.com/api/v1";
}

export function getExtensionDownloadUrl(): string {
  return `${getApiBaseUrl()}/extension/download`;
}

/**
 * Check backend health and phase capabilities.
 */
export async function checkBackendHealth(): Promise<{
  online: boolean;
  data?: BackendHealthResponse;
  error?: string;
}> {
  const baseUrl = getApiBaseUrl();
  try {
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 15000);

    const res = await fetch(`${baseUrl}/health`, {
      method: "GET",
      headers: {
        Accept: "application/json",
      },
      signal: controller.signal,
    });

    clearTimeout(timeoutId);

    if (!res.ok) {
      return {
        online: false,
        error: `Backend responded with HTTP status ${res.status}`,
      };
    }

    const data: BackendHealthResponse = await res.json();
    return { online: true, data };
  } catch (err: unknown) {
    const msg =
      err instanceof Error
        ? err.message
        : "Could not establish connection to backend service.";
    return { online: false, error: msg };
  }
}

/**
 * Submit files to backend for genuine validation checks.
 */
export async function validateFilesOnBackend(
  files: File[]
): Promise<BackendValidationResponse> {
  const baseUrl = getApiBaseUrl();
  const formData = new FormData();
  files.forEach((file) => {
    formData.append("files", file);
  });

  const res = await fetch(`${baseUrl}/labels/validate`, {
    method: "POST",
    body: formData,
  });

  if (!res.ok) {
    let errorDetail = `Validation request failed with status ${res.status}`;
    try {
      const errJson = await res.json();
      if (errJson?.error?.message) {
        errorDetail = errJson.error.message;
      } else if (errJson?.detail) {
        errorDetail =
          typeof errJson.detail === "string"
            ? errJson.detail
            : JSON.stringify(errJson.detail);
      }
    } catch {
      // Ignore JSON parse errors on fallback
    }
    throw new Error(errorDetail);
  }

  return (await res.json()) as BackendValidationResponse;
}

export interface JobTelemetry {
  percent: number;
  stage: string;
  processedPages?: number;
  totalPages?: number;
  elapsedSeconds?: number;
  etaSeconds?: number | null;
  previewReady?: boolean;
  jobId?: string;
}

/**
 * Submit files and configuration to backend background worker engine with real SSE progress updates.
 */
export async function processLabelsOnBackend(
  files: File[],
  config: ProcessingConfig,
  marketplace?: string,
  onProgress?: (percent: number, stage: string, telemetry?: JobTelemetry) => void
): Promise<ProcessingJobResponse> {
  const baseUrl = getApiBaseUrl();
  const formData = new FormData();

  files.forEach((file) => {
    formData.append("files", file);
  });

  formData.append("output_format", config.output_format);
  formData.append("sort_by", config.sort_by);
  formData.append("remove_invoice", String(config.remove_invoice));
  formData.append("enable_sku_picklist", String(config.enable_sku_picklist));
  formData.append("smart_sku_detection", String(Boolean(config.smart_sku_detection)));

  if (marketplace) {
    formData.append("marketplace", marketplace);
  }

  if (config.excluded_main_skus && config.excluded_main_skus.length > 0) {
    formData.append("excluded_main_skus", JSON.stringify(config.excluded_main_skus));
  }
  if (config.excluded_skus && config.excluded_skus.length > 0) {
    formData.append("excluded_skus", JSON.stringify(config.excluded_skus));
  }
  if (config.excluded_couriers && config.excluded_couriers.length > 0) {
    formData.append("excluded_couriers", JSON.stringify(config.excluded_couriers));
  }
  if (config.excluded_order_ids && config.excluded_order_ids.length > 0) {
    formData.append("excluded_order_ids", JSON.stringify(config.excluded_order_ids));
  }
  if (config.excluded_marketplaces && config.excluded_marketplaces.length > 0) {
    formData.append("excluded_marketplaces", JSON.stringify(config.excluded_marketplaces));
  }

  // Include recent job IDs for duplicate order / label detection across past sessions
  try {
    const recent = getLocalProcessingHistory();
    if (recent && recent.length > 0) {
      const recentJobIds = recent.map((r) => r.job_id).slice(0, 30);
      formData.append("recent_job_ids", JSON.stringify(recentJobIds));
    }
  } catch {}

  const queueAsyncJob = (): Promise<{ job_id: string }> => {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", `${baseUrl}/labels/process-async`);
      xhr.withCredentials = true;

      const headers = getRequestAuthHeaders();
      for (const [key, value] of Object.entries(headers)) {
        xhr.setRequestHeader(key, value);
      }

      const fileCount = files.length;
      onProgress?.(1, "Uploading", {
        percent: 1,
        stage: `Uploading ${fileCount > 1 ? `${fileCount} PDFs` : "PDF"}...`,
      });

      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable && event.total > 0) {
          const ratio = event.loaded / event.total;
          const pct = Math.min(20, Math.max(1, Math.round(ratio * 20)));
          const loadedKb = Math.round(event.loaded / 1024);
          const totalKb = Math.round(event.total / 1024);
          const stageLabel =
            event.loaded < event.total
              ? `Uploading (${loadedKb} KB / ${totalKb} KB)`
              : "Validating";
          onProgress?.(pct, stageLabel, {
            percent: pct,
            stage: stageLabel,
          });
        }
      };

      xhr.onload = () => {
        if (xhr.status >= 200 && xhr.status < 300) {
          try {
            const meta = JSON.parse(xhr.responseText);
            if (!meta?.job_id) {
              reject(new Error("Background job queued without job_id."));
              return;
            }
            resolve(meta);
          } catch {
            reject(new Error("Invalid JSON response received from backend server."));
          }
        } else {
          let errorDetail = `Processing failed with status ${xhr.status}`;
          if (xhr.status === 502) {
            errorDetail = "Cropper backend is warming up (HTTP 502). Please retry in a few seconds.";
          } else {
            try {
              const errJson = JSON.parse(xhr.responseText);
              if (errJson?.error?.message) {
                errorDetail = errJson.error.message;
              } else if (errJson?.detail) {
                errorDetail =
                  typeof errJson.detail === "string"
                    ? errJson.detail
                    : JSON.stringify(errJson.detail);
              }
            } catch {
              // ignore parse failure
            }
          }
          reject(new Error(errorDetail));
        }
      };

      xhr.onerror = () => {
        reject(
          new Error("Network connection error. Please check your internet connection or backend server status.")
        );
      };

      xhr.ontimeout = () => {
        reject(new Error("Request timed out while uploading files to cropper engine."));
      };

      xhr.send(formData);
    });
  };

  let queuedMeta: { job_id: string };
  try {
    queuedMeta = await queueAsyncJob();
  } catch (err) {
    const errMessage = err instanceof Error ? err.message : String(err);
    if (errMessage.includes("502") || errMessage.includes("warming up")) {
      onProgress?.(5, "Backend warming up. Retrying in 3 seconds...");
      await new Promise((r) => setTimeout(r, 3200));
      queuedMeta = await queueAsyncJob();
    } else {
      throw err;
    }
  }

  const jobId = queuedMeta.job_id;
  const authHeaders = getRequestAuthHeaders();

  const fetchFinalResult = async (): Promise<ProcessingJobResponse> => {
    const statusRes = await fetch(`${baseUrl}/labels/jobs/${jobId}/status`, {
      method: "GET",
      headers: authHeaders,
      credentials: "include",
    });
    if (!statusRes.ok) {
      throw new Error(`Failed to retrieve completed batch report (${statusRes.status}).`);
    }
    return (await statusRes.json()) as ProcessingJobResponse;
  };

  // Follow real-time SSE progress stream (with JSON progress polling fallback)
  await new Promise<void>((resolve, reject) => {
    let settled = false;
    let pollTimer: ReturnType<typeof setInterval> | null = null;
    let es: EventSource | null = null;

    const cleanup = () => {
      if (pollTimer) {
        clearInterval(pollTimer);
        pollTimer = null;
      }
      if (es) {
        try {
          es.close();
        } catch {}
        es = null;
      }
    };

    const handleProgressPayload = (snap: any) => {
      if (!snap || settled) return;
      if (snap.error) {
        settled = true;
        cleanup();
        reject(new Error(String(snap.error)));
        return;
      }
      const rawPct = typeof snap.percent === "number" ? snap.percent : 20;
      const mappedPct = Math.min(100, Math.max(20, Math.round(20 + (rawPct * 0.8))));
      const stageText = String(snap.stage || "Inspecting");
      onProgress?.(mappedPct, stageText, {
        percent: mappedPct,
        stage: stageText,
        processedPages: typeof snap.processed_pages === "number" ? snap.processed_pages : undefined,
        totalPages: typeof snap.total_pages === "number" ? snap.total_pages : undefined,
        elapsedSeconds: typeof snap.elapsed_seconds === "number" ? snap.elapsed_seconds : undefined,
        etaSeconds: typeof snap.eta_seconds === "number" ? snap.eta_seconds : null,
        previewReady: Boolean(snap.preview_ready),
        jobId,
      });

      if (snap.result_ready || stageText === "Completed") {
        settled = true;
        cleanup();
        resolve();
      }
    };

    const startPollingFallback = () => {
      if (pollTimer || settled) return;
      pollTimer = setInterval(async () => {
        if (settled) return;
        try {
          const pRes = await fetch(`${baseUrl}/labels/jobs/${jobId}/progress`, {
            method: "GET",
            headers: authHeaders,
            credentials: "include",
          });
          if (pRes.ok) {
            const snap = await pRes.json();
            handleProgressPayload(snap);
          }
        } catch {
          // transient error, keep retrying until completed/failed
        }
      }, 450);
    };

    if (typeof EventSource !== "undefined") {
      try {
        es = new EventSource(`${baseUrl}/labels/jobs/${jobId}/events`, { withCredentials: true });
        es.onmessage = (evt) => {
          try {
            const snap = JSON.parse(evt.data);
            handleProgressPayload(snap);
          } catch {}
        };
        es.onerror = () => {
          if (es) {
            try {
              es.close();
            } catch {}
            es = null;
          }
          startPollingFallback();
        };
      } catch {
        startPollingFallback();
      }
    } else {
      startPollingFallback();
    }
  });

  onProgress?.(100, "Completed", {
    percent: 100,
    stage: "Completed",
    jobId,
  });

  return await fetchFinalResult();
}

/**
 * Build absolute download URL for a generated artifact.
 */
export function getAbsoluteDownloadUrl(relativeUrl: string): string {
  if (relativeUrl.startsWith("http://") || relativeUrl.startsWith("https://")) {
    return relativeUrl;
  }
  const baseUrl = getApiBaseUrl();
  // Replace /api/v1 prefix if baseUrl already contains it
  const base = baseUrl.replace(/\/api\/v1\/?$/, "");
  return `${base}${relativeUrl.startsWith("/") ? "" : "/"}${relativeUrl}`;
}

/**
 * URL to fetch 1-indexed page PNG thumbnail for live browser preview.
 */
export function getPagePreviewUrl(jobId: string, pageNumber: number): string {
  const baseUrl = getApiBaseUrl();
  return `${baseUrl}/labels/jobs/${jobId}/preview/page/${pageNumber}`;
}

/**
 * URL to view complete 4x6 thermal PDF inline in browser.
 */
export function getViewPdfUrl(jobId: string): string {
  const baseUrl = getApiBaseUrl();
  return `${baseUrl}/labels/jobs/${jobId}/view/pdf`;
}

/**
 * URL to download complete 4x6 thermal PDF.
 */
export function getDownloadPdfUrl(jobId: string): string {
  const baseUrl = getApiBaseUrl();
  return `${baseUrl}/labels/jobs/${jobId}/download/pdf`;
}

/**
 * URL to download consolidated SKU picklist CSV.
 */
export function getDownloadPicklistUrl(jobId: string): string {
  const baseUrl = getApiBaseUrl();
  return `${baseUrl}/labels/jobs/${jobId}/download/picklist`;
}

/**
 * Instantly inspect uploaded PDFs before cropping to extract SKUs and Couriers.
 */
export async function inspectUploadedBatch(
  files: File[]
): Promise<UploadInspectionResponse> {
  const baseUrl = getApiBaseUrl();
  const formData = new FormData();
  files.forEach((file) => {
    formData.append("files", file);
  });

  const res = await fetch(`${baseUrl}/labels/inspect-upload`, {
    method: "POST",
    headers: getRequestAuthHeaders(),
    credentials: "include",
    body: formData,
  });

  if (!res.ok) {
    let errorDetail = `Pre-crop inspection failed with status ${res.status}`;
    try {
      const errJson = await res.json();
      if (errJson?.error?.message) {
        errorDetail = errJson.error.message;
      } else if (errJson?.detail) {
        errorDetail =
          typeof errJson.detail === "string"
            ? errJson.detail
            : JSON.stringify(errJson.detail);
      }
    } catch {
      // Ignore JSON parse error
    }
    throw new Error(errorDetail);
  }

  return (await res.json()) as UploadInspectionResponse;
}
