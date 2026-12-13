/**
 * Privacy-safe GA4 analytics helper.
 * Emits only aggregate UI milestones (marketplace, file count, label count, output format).
 * Never transmits filenames, PDF contents, customer addresses, order IDs, or tracking numbers.
 */

const BLOCKED_KEYS = new Set([
  "filename",
  "file_name",
  "original_files",
  "order_id",
  "awb",
  "wbl_id",
  "address",
  "customer_name",
  "email",
  "pdf_text",
  "raw_text",
]);

export type SeoEventName =
  | "upload_cta_click"
  | "label_processing_start"
  | "label_processing_complete"
  | "pdf_download"
  | "label_print"
  | "user_signup";

export function trackSeoEvent(
  eventName: SeoEventName,
  params?: Record<string, string | number | boolean | undefined>
): void {
  if (typeof window === "undefined") return;
  const w = window as unknown as { gtag?: (...args: unknown[]) => void };
  if (typeof w.gtag !== "function") return;

  const safeParams: Record<string, string | number | boolean> = {};
  if (params) {
    for (const [k, v] of Object.entries(params)) {
      if (v === undefined || BLOCKED_KEYS.has(k.toLowerCase())) continue;
      if (typeof v === "string" || typeof v === "number" || typeof v === "boolean") {
        safeParams[k] = v;
      }
    }
  }

  try {
    w.gtag("event", eventName, safeParams);
  } catch {
    // Never break UI flows for analytics
  }
}
