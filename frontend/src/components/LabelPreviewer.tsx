"use client";

import React, { useEffect, useMemo, useRef, useState, useCallback } from "react";
import { ProcessingJobResponse } from "@/lib/types";
import { getAbsoluteDownloadUrl, getPagePreviewUrl, getViewPdfUrl } from "@/lib/api";
import { apiMarkJobPrinted } from "@/lib/api-auth";
import { markLocalJobPrinted } from "@/lib/localHistory";
import { trackSeoEvent } from "@/lib/analytics";

export interface PreviewFocusInfo {
  label: string;
  page: number;
  index: number;
  total: number;
}

interface LabelPreviewerProps {
  result: ProcessingJobResponse;
  onReset: () => void;
  onPrintTriggered?: (jobId: string) => void;
  focusPage?: number;
  focusNonce?: number;
  focusInfo?: PreviewFocusInfo | null;
  onPrevFocusPage?: () => void;
  onNextFocusPage?: () => void;
  onClearFocus?: () => void;
}

export const LabelPreviewer: React.FC<LabelPreviewerProps> = ({
  result,
  onReset,
  onPrintTriggered,
  focusPage = 1,
  focusNonce = 0,
  focusInfo = null,
  onPrevFocusPage,
  onNextFocusPage,
  onClearFocus,
}) => {
  const [isFullscreen, setIsFullscreen] = useState<boolean>(false);
  const [showInsightsDrawer, setShowInsightsDrawer] = useState<boolean>(false);
  const [isPrinted, setIsPrinted] = useState<boolean>(Boolean(result.is_printed));
  const [isPreparingPrint, setIsPreparingPrint] = useState<boolean>(false);
  const [pdfBlobUrl, setPdfBlobUrl] = useState<string | null>(null);
  const printIframeRef = useRef<HTMLIFrameElement>(null);
  const containerRef = useRef<HTMLDivElement>(null);
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const pageRefs = useRef<(HTMLDivElement | null)[]>([]);
  const pageInputRef = useRef<HTMLInputElement>(null);
  const isProgrammaticScrollRef = useRef<boolean>(false);
  const scrollResetTimerRef = useRef<number | null>(null);
  const rafScrollRef = useRef<number | null>(null);
  const [fitZoom, setFitZoom] = useState<number>(70);
  const [loadedPages, setLoadedPages] = useState<Record<number, boolean>>({});
  const [failedPages, setFailedPages] = useState<Record<number, boolean>>({});

  useEffect(() => {
    setIsPrinted(Boolean(result.is_printed));
  }, [result.job_id, result.is_printed]);

  // Dynamic Auto-Fit calculation: ensures 4x6 thermal labels fit container width with 0 horizontal scroll
  useEffect(() => {
    const updateZoom = () => {
      if (!containerRef.current) return;
      const containerWidth = containerRef.current.clientWidth;
      const labelWidthPt = result.pages?.[0]?.dimensions_pt?.[0] || 578;
      const labelWidthPx = labelWidthPt * (96 / 72);
      // Subtract 32px for vertical scrollbar and safe lateral margins
      const availableWidth = Math.max(280, containerWidth - 32);
      const calculated = Math.floor((availableWidth / labelWidthPx) * 100);
      const maxZoom = isFullscreen ? 140 : 100;
      const safeZoom = Math.min(maxZoom, Math.max(55, calculated));
      setFitZoom(safeZoom);
    };

    updateZoom();

    if (typeof ResizeObserver !== "undefined" && containerRef.current) {
      const observer = new ResizeObserver(() => {
        updateZoom();
      });
      observer.observe(containerRef.current);
      return () => observer.disconnect();
    }
  }, [isFullscreen]);

  const totalPages = result.total_labels_generated || 1;
  const viewPdfUrl = getViewPdfUrl(result.job_id);
  const downloadPdfUrl = getAbsoluteDownloadUrl(result.downloads.thermal_pdf);
  const picklistCsvUrl = result.downloads.picklist_csv
    ? getAbsoluteDownloadUrl(result.downloads.picklist_csv)
    : null;

  // Version key changes whenever job_id, sequence sort, filters, exclusions, or re-compiled timestamp change
  const pdfVersionKey = [
    result.job_id,
    totalPages,
    result.config?.sort_by || "",
    String(result.created_at || ""),
    (result.config?.excluded_main_skus || []).join(","),
    (result.config?.excluded_skus || []).join(","),
    (result.config?.excluded_couriers || []).join(","),
    (result.config?.excluded_marketplaces || []).join(","),
    (result.config?.excluded_order_ids || []).join(","),
  ].join("|");

  // Pre-load same-origin Blob URL so Chrome Print Dialog opens directly on the same page (no new tab!)
  useEffect(() => {
    let active = true;
    let createdUrl: string | null = null;
    setPdfBlobUrl(null);

    const cacheBustUrl = `${viewPdfUrl}${viewPdfUrl.includes("?") ? "&" : "?"}t=${Date.now()}`;
    fetch(cacheBustUrl, { credentials: "include" })
      .then((res) => {
        if (!res.ok) throw new Error("Failed to fetch PDF for print preview");
        return res.blob();
      })
      .then((blob) => {
        if (!active) return;
        createdUrl = URL.createObjectURL(blob);
        setPdfBlobUrl(createdUrl);
      })
      .catch(() => {
        // Keep remote viewPdfUrl in preview iframe if blob fetch failed
      });

    return () => {
      active = false;
      if (createdUrl) {
        URL.revokeObjectURL(createdUrl);
      }
    };
  }, [viewPdfUrl, pdfVersionKey]);

  const triggerSameOriginIframePrint = useCallback((blobUrl: string) => {
    const pFrame = printIframeRef.current;
    if (pFrame) {
      pFrame.onload = () => {
        setTimeout(() => {
          try {
            pFrame.contentWindow?.focus();
            pFrame.contentWindow?.print();
          } finally {
            setIsPreparingPrint(false);
          }
        }, 120);
      };
      if (pFrame.src === blobUrl && pFrame.contentWindow) {
        try {
          pFrame.contentWindow.focus();
          pFrame.contentWindow.print();
          setIsPreparingPrint(false);
          return;
        } catch {
          // re-assign src below
        }
      }
      pFrame.src = blobUrl;
      return;
    }
    setIsPreparingPrint(false);
  }, []);

  // Direct Print handler: opens browser's native Print Dialog on same page (never opens new tab)
  const handlePrint = useCallback(async () => {
    setIsPrinted(true);
    markLocalJobPrinted(result.job_id);
    apiMarkJobPrinted(result.job_id).catch(() => {});
    trackSeoEvent("label_print", {
      marketplace: result.marketplace || "Meesho",
      label_count: result.total_labels_generated,
    });
    onPrintTriggered?.(result.job_id);

    // 1. Fast path: print vector Blob URL in dedicated hidden same-origin iframe
    if (pdfBlobUrl) {
      setIsPreparingPrint(true);
      triggerSameOriginIframePrint(pdfBlobUrl);
      return;
    }

    // 2. Fetch Blob URL on demand and print inside hidden same-origin iframe
    setIsPreparingPrint(true);
    try {
      const res = await fetch(`${viewPdfUrl}${viewPdfUrl.includes("?") ? "&" : "?"}t=${Date.now()}`, {
        credentials: "include",
      });
      if (!res.ok) throw new Error("Print fetch failed");
      const blob = await res.blob();
      const blobUrl = URL.createObjectURL(blob);
      setPdfBlobUrl(blobUrl);
      triggerSameOriginIframePrint(blobUrl);
    } catch {
      setIsPreparingPrint(false);
    }
  }, [viewPdfUrl, pdfBlobUrl, result.job_id, result.marketplace, result.total_labels_generated, onPrintTriggered, triggerSameOriginIframePrint]);

  // Direct download trigger
  const handleDownload = useCallback(() => {
    trackSeoEvent("pdf_download", {
      marketplace: result.marketplace || "Meesho",
      label_count: result.total_labels_generated,
    });
    const a = document.createElement("a");
    a.href = downloadPdfUrl;
    const downloadFilename =
      result.formatted_filename || `${(result.marketplace || "meesho").toLowerCase()}_thermal_4x6_${result.job_id}.pdf`;
    a.download = downloadFilename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  }, [downloadPdfUrl, result.formatted_filename, result.job_id, result.marketplace, result.total_labels_generated]);

  // Keyboard shortcut listener (Ctrl+P, Ctrl+S, Esc, F)
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      // Escape to close preview or exit fullscreen
      if (e.key === "Escape") {
        if (isFullscreen) {
          setIsFullscreen(false);
        } else {
          onReset();
        }
      }
      // Ctrl+P or Cmd+P to print
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "p") {
        e.preventDefault();
        handlePrint();
      }
      // Ctrl+S or Cmd+S to download
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        handleDownload();
      }
      // F to toggle fullscreen view
      if (
        (e.key === "f" || e.key === "F") &&
        !e.ctrlKey &&
        !e.metaKey &&
        document.activeElement?.tagName !== "INPUT" &&
        document.activeElement?.tagName !== "TEXTAREA"
      ) {
        setIsFullscreen((prev) => !prev);
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isFullscreen, onReset, handlePrint, handleDownload]);

  const safeTotalPages = Math.max(1, totalPages);
  const safeFocusPage = Math.min(safeTotalPages, Math.max(1, focusPage || 1));
  const [currentPage, setCurrentPage] = useState<number>(safeFocusPage);
  const [pageInput, setPageInput] = useState<string>(String(safeFocusPage));

  // Build metadata lookup for each output PDF page (dimensions + courier/SKU summary)
  const outputPageMetaMap = useMemo(() => {
    const map = new Map<number, { widthPt: number; heightPt: number; courier?: string; sku?: string }>();
    for (const pg of result.pages || []) {
      const idx = pg.output_page_index;
      if (typeof idx === "number" && idx >= 1) {
        const dims = pg.dimensions_pt && pg.dimensions_pt.length === 2 ? pg.dimensions_pt : [288, 432];
        map.set(idx, {
          widthPt: dims[0] > 0 ? dims[0] : 288,
          heightPt: dims[1] > 0 ? dims[1] : 432,
          courier: pg.courier_partner,
          sku: pg.sku_items?.[0]?.sku,
        });
      }
    }
    return map;
  }, [result.pages]);

  const scrollToPage = useCallback(
    (targetPage: number, smooth = true) => {
      const clamped = Math.min(safeTotalPages, Math.max(1, Math.round(targetPage)));
      setCurrentPage(clamped);
      setPageInput(String(clamped));

      const container = scrollContainerRef.current;
      const targetEl = pageRefs.current[clamped - 1];
      if (!container || !targetEl) return;

      isProgrammaticScrollRef.current = true;
      if (scrollResetTimerRef.current) {
        window.clearTimeout(scrollResetTimerRef.current);
      }

      const containerRect = container.getBoundingClientRect();
      const targetRect = targetEl.getBoundingClientRect();
      const nextTop = container.scrollTop + (targetRect.top - containerRect.top) - 12;

      container.scrollTo({
        top: Math.max(0, nextTop),
        behavior: smooth ? "smooth" : "auto",
      });

      scrollResetTimerRef.current = window.setTimeout(() => {
        isProgrammaticScrollRef.current = false;
      }, smooth ? 550 : 80);
    },
    [safeTotalPages]
  );

  const currentPageRef = useRef<number>(safeFocusPage);
  useEffect(() => {
    currentPageRef.current = currentPage;
  }, [currentPage]);

  // Reset image cache cleanly when compiled PDF changes (sort/filter/job change)
  useEffect(() => {
    setLoadedPages({});
    setFailedPages({});
    const clamped = Math.min(safeTotalPages, Math.max(1, currentPageRef.current));
    if (clamped !== currentPageRef.current) {
      setCurrentPage(clamped);
      currentPageRef.current = clamped;
    }
    if (document.activeElement !== pageInputRef.current) {
      setPageInput(String(clamped));
    }
  }, [pdfVersionKey, safeTotalPages]);

  // Reset to page 1 when a brand-new job is opened
  useEffect(() => {
    setCurrentPage(1);
    currentPageRef.current = 1;
    setPageInput("1");
    if (scrollContainerRef.current) {
      scrollContainerRef.current.scrollTo({ top: 0, behavior: "auto" });
    }
  }, [result.job_id]);

  // Jump automatically whenever focusNonce increments (e.g. clicking a SKU / p.N badge)
  useEffect(() => {
    if (focusNonce > 0) {
      scrollToPage(safeFocusPage, true);
    }
  }, [focusNonce, safeFocusPage, scrollToPage]);

  // Cleanup scroll timers / animation frames
  useEffect(() => {
    return () => {
      if (scrollResetTimerRef.current) {
        window.clearTimeout(scrollResetTimerRef.current);
      }
      if (rafScrollRef.current) {
        window.cancelAnimationFrame(rafScrollRef.current);
      }
    };
  }, []);

  // Real-time scroll listener: updates currentPage (e.g. 1/6 -> 2/6) smoothly as user scrolls
  const handlePreviewScroll = useCallback(() => {
    if (isProgrammaticScrollRef.current) return;
    if (rafScrollRef.current) return;

    rafScrollRef.current = window.requestAnimationFrame(() => {
      rafScrollRef.current = null;
      const container = scrollContainerRef.current;
      if (!container) return;

      const containerRect = container.getBoundingClientRect();
      const probeY = containerRect.top + Math.min(180, containerRect.height * 0.35);

      let bestPage = 1;
      let bestDistance = Number.POSITIVE_INFINITY;

      for (let i = 0; i < safeTotalPages; i++) {
        const el = pageRefs.current[i];
        if (!el) continue;
        const rect = el.getBoundingClientRect();
        if (rect.top <= probeY && rect.bottom >= probeY) {
          bestPage = i + 1;
          bestDistance = 0;
          break;
        }
        const dist = Math.abs(rect.top + rect.height * 0.5 - probeY);
        if (dist < bestDistance) {
          bestDistance = dist;
          bestPage = i + 1;
        }
      }

      if (bestPage !== currentPageRef.current) {
        currentPageRef.current = bestPage;
        setCurrentPage(bestPage);
        if (document.activeElement !== pageInputRef.current) {
          setPageInput(String(bestPage));
        }
      }
    });
  }, [safeTotalPages]);

  const commitPageInput = useCallback(() => {
    const parsed = parseInt(pageInput.trim(), 10);
    if (Number.isNaN(parsed)) {
      setPageInput(String(currentPage));
      return;
    }
    const clamped = Math.min(safeTotalPages, Math.max(1, parsed));
    scrollToPage(clamped, true);
  }, [pageInput, currentPage, safeTotalPages, scrollToPage]);

  return (
    <div
      className={`w-full flex flex-col bg-white dark:bg-[#0A101D] border border-slate-200 dark:border-slate-800/90 rounded-2xl shadow-xl overflow-hidden transition-all duration-300 ${
        isFullscreen
          ? "fixed inset-0 z-50 rounded-none h-screen bg-white dark:bg-[#070B14]"
          : "h-[calc(100vh-100px)] min-h-[680px]"
      }`}
    >
      {/* Top Header Bar */}
      <div className="flex items-center justify-between px-3.5 sm:px-5 py-2.5 bg-slate-50/95 dark:bg-[#0D1526]/90 border-b border-slate-200 dark:border-slate-800/80 backdrop-blur-sm flex-shrink-0">
        {/* Left: Clean Title + Interactive Page Jump (1 / N) + Print Status Badge */}
        <div className="flex items-center space-x-2 min-w-0">
          <h2 className="text-xs sm:text-sm font-bold text-slate-900 dark:text-white tracking-tight truncate">
            Document Preview
          </h2>

          {/* Interactive Current / Total Page Navigator (auto-updates on scroll & jumps on edit) */}
          <div
            className="inline-flex items-center rounded-lg bg-slate-200/80 dark:bg-slate-800/90 border border-slate-300 dark:border-slate-700 px-1 py-0.5 shrink-0"
            title="Scroll preview or type a page number and press Enter to jump"
          >
            <button
              type="button"
              onClick={() => scrollToPage(currentPage - 1, true)}
              disabled={currentPage <= 1}
              className="px-1.5 py-0.5 text-[11px] font-bold text-slate-600 dark:text-slate-300 hover:text-slate-950 dark:hover:text-white disabled:opacity-35 cursor-pointer disabled:cursor-default"
              aria-label="Previous label page"
            >
              ‹
            </button>
            <input
              ref={pageInputRef}
              type="text"
              inputMode="numeric"
              value={pageInput}
              onChange={(e) => setPageInput(e.target.value.replace(/[^\d]/g, ""))}
              onFocus={(e) => e.currentTarget.select()}
              onBlur={commitPageInput}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  commitPageInput();
                  pageInputRef.current?.blur();
                } else if (e.key === "Escape") {
                  setPageInput(String(currentPage));
                  pageInputRef.current?.blur();
                }
              }}
              aria-label="Current label page number"
              className="w-8 sm:w-9 text-center font-mono text-[11px] font-bold bg-white dark:bg-slate-950 text-slate-900 dark:text-white border border-slate-300 dark:border-slate-600 rounded px-1 py-0.2 focus:outline-none focus:ring-1 focus:ring-indigo-500"
            />
            <span className="px-1 font-mono text-[11px] font-bold text-slate-600 dark:text-slate-300 select-none">
              / {safeTotalPages}
            </span>
            <button
              type="button"
              onClick={() => scrollToPage(currentPage + 1, true)}
              disabled={currentPage >= safeTotalPages}
              className="px-1.5 py-0.5 text-[11px] font-bold text-slate-600 dark:text-slate-300 hover:text-slate-950 dark:hover:text-white disabled:opacity-35 cursor-pointer disabled:cursor-default"
              aria-label="Next label page"
            >
              ›
            </button>
          </div>
          {isPrinted ? (
            <span className="inline-flex items-center space-x-1 text-[10px] font-bold px-2 py-0.5 rounded-full bg-emerald-100 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-400 border border-emerald-300 dark:border-emerald-500/30 shrink-0">
              <span>✓ Printed</span>
            </span>
          ) : (
            <span className="hidden md:inline-flex items-center text-[10px] font-semibold px-2 py-0.5 rounded-full bg-slate-100 dark:bg-slate-800/70 text-slate-500 dark:text-slate-400 border border-slate-200 dark:border-slate-700/60 shrink-0">
              Not Printed
            </span>
          )}
        </div>

        {/* Right: Actions Toolbar */}
        <div className="flex items-center space-x-1.5 sm:space-x-2 shrink-0">
          {/* Download Button */}
          <button
            type="button"
            onClick={handleDownload}
            className="px-2.5 sm:px-3 py-1.5 rounded-lg bg-slate-100 hover:bg-slate-200 dark:bg-slate-800/90 dark:hover:bg-slate-700 text-slate-800 dark:text-slate-200 hover:text-slate-950 dark:hover:text-white border border-slate-300 dark:border-slate-700 hover:border-slate-400 dark:hover:border-slate-600 text-xs font-semibold flex items-center space-x-1.5 transition-all shadow-sm"
            title="Download 4x6 Thermal PDF (Ctrl+S)"
          >
            <svg className="w-3.5 h-3.5 text-slate-600 dark:text-slate-300" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5">
              <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
              <polyline points="7 10 12 15 17 10" />
              <line x1="12" y1="15" x2="12" y2="3" />
            </svg>
            <span>Download</span>
            <span className="hidden sm:inline text-[9px] text-slate-500 dark:text-slate-400 font-mono px-1 py-0.2 rounded bg-slate-200 dark:bg-slate-900 border border-slate-300 dark:border-slate-700/60">
              ^S
            </span>
          </button>

          {/* Print Button (Primary) */}
          <button
            type="button"
            onClick={handlePrint}
            disabled={isPreparingPrint}
            className="px-3 sm:px-3.5 py-1.5 rounded-lg bg-gradient-to-r from-violet-600 via-indigo-600 to-violet-700 hover:from-violet-500 hover:to-indigo-500 text-white text-xs font-bold flex items-center space-x-1.5 transition-all shadow-md shadow-violet-950/40 active:scale-95 disabled:opacity-60 cursor-pointer"
            title="Print 4x6 Thermal Labels (Ctrl+P)"
          >
            {isPreparingPrint ? (
              <div className="w-3.5 h-3.5 border-2 border-white border-t-transparent rounded-full animate-spin" />
            ) : (
              <svg className="w-3.5 h-3.5 text-white" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5">
                <polyline points="6 9 6 2 18 2 18 9" />
                <path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2" />
                <rect x="6" y="14" width="12" height="8" />
              </svg>
            )}
            <span>{isPreparingPrint ? "Opening Print..." : "Print"}</span>
            <span className="hidden sm:inline text-[9px] text-violet-200 font-mono px-1 py-0.2 rounded bg-violet-900/60 border border-violet-400/30">
              ^P
            </span>
          </button>

          {/* Details toggle */}
          <button
            type="button"
            onClick={() => setShowInsightsDrawer(!showInsightsDrawer)}
            className={`p-1.5 rounded-lg text-xs font-medium border transition-colors ${
              showInsightsDrawer
                ? "bg-violet-100 dark:bg-violet-500/20 text-violet-800 dark:text-violet-300 border-violet-300 dark:border-violet-500/40"
                : "bg-slate-100 hover:bg-slate-200 dark:bg-slate-800/60 dark:hover:bg-slate-700/60 text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white border-slate-300 dark:border-slate-700/60"
            }`}
            title="Toggle batch details & courier breakdown"
          >
            <svg className="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <circle cx="12" cy="12" r="10" />
              <line x1="12" y1="16" x2="12" y2="12" />
              <line x1="12" y1="8" x2="12.01" y2="8" />
            </svg>
          </button>

          {/* Fullscreen Toggle */}
          <button
            type="button"
            onClick={() => setIsFullscreen(!isFullscreen)}
            className="p-1.5 rounded-lg text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white hover:bg-slate-100 dark:hover:bg-slate-800/80 border border-transparent hover:border-slate-300 dark:hover:border-slate-700/60 transition-colors"
            title={isFullscreen ? "Exit Fullscreen (Esc)" : "Fullscreen (F)"}
          >
            <svg className="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              {isFullscreen ? (
                <path d="M8 3v3a2 2 0 0 1-2 2H3m18 0h-3a2 2 0 0 1-2-2V3m0 18v-3a2 2 0 0 1 2-2h3M3 16h3a2 2 0 0 1 2 2v3" />
              ) : (
                <path d="M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7" />
              )}
            </svg>
          </button>

          {/* Close / Return Button */}
          <button
            type="button"
            onClick={onReset}
            className="p-1.5 rounded-lg text-slate-600 dark:text-slate-400 hover:text-rose-600 hover:bg-rose-50 dark:hover:bg-slate-800/80 border border-transparent hover:border-slate-300 dark:hover:border-slate-700/60 transition-colors"
            title="Close Preview & Process Another Batch (Esc)"
          >
            <svg className="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5">
              <line x1="18" y1="6" x2="6" y2="18" />
              <line x1="6" y1="6" x2="18" y2="18" />
            </svg>
          </button>
        </div>
      </div>

      {/* Main Viewing Workspace */}
      <div
        ref={containerRef}
        className="relative flex-1 w-full bg-slate-100 dark:bg-[#050811] overflow-hidden flex flex-col"
      >
        {focusInfo && (
          <div className="flex items-center justify-between px-3 py-1.5 bg-indigo-50 dark:bg-indigo-950/70 border-b border-indigo-200 dark:border-indigo-700/60 text-xs shrink-0">
            <div className="flex items-center space-x-2 min-w-0">
              <span className="text-indigo-600 dark:text-indigo-300 font-bold shrink-0">Focused:</span>
              <span className="font-mono font-bold text-slate-900 dark:text-white truncate">{focusInfo.label}</span>
              <span className="px-2 py-0.5 rounded bg-indigo-600 text-white font-mono text-[10px] font-bold shrink-0">
                Page {focusInfo.page}
              </span>
              {focusInfo.total > 1 && (
                <span className="text-[11px] text-slate-600 dark:text-slate-300 font-mono shrink-0">
                  ({focusInfo.index + 1} / {focusInfo.total})
                </span>
              )}
            </div>
            <div className="flex items-center space-x-1 shrink-0">
              {focusInfo.total > 1 && onPrevFocusPage && (
                <button
                  type="button"
                  onClick={onPrevFocusPage}
                  className="px-2 py-0.5 rounded bg-white dark:bg-slate-900 border border-indigo-300 dark:border-indigo-700 text-indigo-700 dark:text-indigo-200 hover:bg-indigo-100 dark:hover:bg-indigo-900/60 font-bold cursor-pointer"
                  title="Previous matching label in PDF"
                >
                  ‹ Prev
                </button>
              )}
              {focusInfo.total > 1 && onNextFocusPage && (
                <button
                  type="button"
                  onClick={onNextFocusPage}
                  className="px-2 py-0.5 rounded bg-white dark:bg-slate-900 border border-indigo-300 dark:border-indigo-700 text-indigo-700 dark:text-indigo-200 hover:bg-indigo-100 dark:hover:bg-indigo-900/60 font-bold cursor-pointer"
                  title="Next matching label in PDF"
                >
                  Next ›
                </button>
              )}
              {onClearFocus && (
                <button
                  type="button"
                  onClick={onClearFocus}
                  className="px-1.5 py-0.5 rounded text-slate-500 hover:text-rose-600 dark:text-slate-400 dark:hover:text-rose-300 font-bold cursor-pointer"
                  title="Clear focus banner"
                >
                  ✕
                </button>
              )}
            </div>
          </div>
        )}

        {/* Scrollable Multi-Page Thermal Preview (tracks 1/N live & jumps cleanly while Print uses vector Blob PDF) */}
        <div
          ref={scrollContainerRef}
          onScroll={handlePreviewScroll}
          className="w-full flex-1 overflow-y-auto px-3 sm:px-6 py-4 space-y-5 bg-slate-100 dark:bg-[#0e1320] custom-scrollbar"
        >
          {Array.from({ length: safeTotalPages }, (_, idx) => {
            const pageNum = idx + 1;
            const meta = outputPageMetaMap.get(pageNum);
            const widthPt = meta?.widthPt || 288;
            const heightPt = meta?.heightPt || 432;
            const isNearViewport = safeTotalPages <= 25 || Math.abs(pageNum - currentPage) <= 10;
            const isFocused = Boolean(focusInfo && focusInfo.page === pageNum);
            const basePreviewUrl = getPagePreviewUrl(result.job_id, pageNum);
            const imgSrc = `${basePreviewUrl}${basePreviewUrl.includes("?") ? "&" : "?"}v=${encodeURIComponent(pdfVersionKey)}`;

            return (
              <div
                key={`preview-page-${pageNum}`}
                ref={(el) => {
                  pageRefs.current[idx] = el;
                }}
                className={`mx-auto w-full max-w-[560px] rounded-xl transition-all ${
                  isFocused
                    ? "ring-2 ring-indigo-500 shadow-lg shadow-indigo-500/20"
                    : "ring-1 ring-slate-300/80 dark:ring-slate-700/80 shadow-md"
                } bg-white overflow-hidden`}
              >
                <div className="flex items-center justify-between px-3 py-1.5 bg-slate-50 dark:bg-slate-900 border-b border-slate-200 dark:border-slate-800 text-[10px] font-mono">
                  <span className="font-bold text-slate-700 dark:text-slate-200">
                    Page {pageNum} of {safeTotalPages}
                  </span>
                  <div className="flex items-center space-x-2 text-slate-500 dark:text-slate-400 truncate">
                    {meta?.sku && <span className="truncate max-w-[200px]">{meta.sku}</span>}
                    {meta?.courier && (
                      <span className="px-1.5 py-0.2 rounded bg-slate-200/80 dark:bg-slate-800 text-slate-700 dark:text-slate-300 font-semibold">
                        {meta.courier}
                      </span>
                    )}
                  </div>
                </div>

                <div
                  className="relative w-full bg-white flex items-center justify-center"
                  style={{ aspectRatio: `${widthPt} / ${heightPt}` }}
                >
                  {isNearViewport ? (
                    failedPages[pageNum] ? (
                      <div className="text-center p-4 space-y-2">
                        <p className="text-xs font-medium text-slate-500">Preview unavailable for page {pageNum}</p>
                        <button
                          type="button"
                          onClick={() =>
                            setFailedPages((prev) => {
                              const next = { ...prev };
                              delete next[pageNum];
                              return next;
                            })
                          }
                          className="px-2.5 py-1 rounded bg-slate-100 hover:bg-slate-200 text-slate-700 text-[11px] font-semibold cursor-pointer"
                        >
                          Retry
                        </button>
                      </div>
                    ) : (
                      <>
                        {!loadedPages[pageNum] && (
                          <div className="absolute inset-0 flex items-center justify-center bg-slate-50 animate-pulse">
                            <span className="text-[11px] font-mono text-slate-400">Rendering page {pageNum}...</span>
                          </div>
                        )}
                        {/* eslint-disable-next-line @next/next/no-img-element */}
                        <img
                          src={imgSrc}
                          alt={`Shipping Label Page ${pageNum}`}
                          loading={pageNum <= 3 ? "eager" : "lazy"}
                          onLoad={() => setLoadedPages((prev) => ({ ...prev, [pageNum]: true }))}
                          onError={() => setFailedPages((prev) => ({ ...prev, [pageNum]: true }))}
                          className={`w-full h-full object-contain transition-opacity duration-150 ${
                            loadedPages[pageNum] ? "opacity-100" : "opacity-0"
                          }`}
                        />
                      </>
                    )
                  ) : (
                    <span className="text-[11px] font-mono text-slate-400">Page {pageNum}</span>
                  )}
                </div>
              </div>
            );
          })}
        </div>

        {/* Hidden 1x1 same-origin print frame for crisp 100% vector native Print Dialog */}
        <iframe
          ref={printIframeRef}
          aria-hidden="true"
          tabIndex={-1}
          style={{
            position: "fixed",
            right: 0,
            bottom: 0,
            width: "1px",
            height: "1px",
            opacity: 0,
            pointerEvents: "none",
            border: 0,
          }}
          title="Hidden Thermal Print Frame"
        />

        {/* Collapsible Details Drawer */}
        {showInsightsDrawer && (
          <div className="absolute top-0 right-0 bottom-0 w-80 bg-white/95 dark:bg-[#0B1220]/95 backdrop-blur-md border-l border-slate-200 dark:border-slate-800 p-5 overflow-y-auto space-y-4 shadow-2xl z-20 animate-in slide-in-from-right duration-200">
            <div className="flex items-center justify-between pb-3 border-b border-slate-200 dark:border-slate-800">
              <h3 className="font-bold text-slate-900 dark:text-white text-sm">Batch Details</h3>
              <button
                type="button"
                onClick={() => setShowInsightsDrawer(false)}
                className="text-slate-500 hover:text-slate-800 dark:text-slate-400 dark:hover:text-white text-base leading-none p-1 rounded hover:bg-slate-100 dark:hover:bg-slate-800"
              >
                ✕
              </button>
            </div>

            {/* Courier Breakdown */}
            <div className="space-y-2">
              <h4 className="text-[11px] font-bold text-slate-500 dark:text-slate-400 uppercase tracking-wider">
                Couriers Detected
              </h4>
              <div className="space-y-1.5">
                {result.courier_breakdown.map((c) => (
                  <div
                    key={c.courier}
                    className="flex items-center justify-between text-xs py-2 px-3 rounded-lg bg-slate-50 dark:bg-slate-900/80 border border-slate-200 dark:border-slate-800"
                  >
                    <span className="text-slate-800 dark:text-slate-200 font-medium">{c.courier}</span>
                    <span className="font-mono text-violet-600 dark:text-violet-400 font-bold">
                      {c.label_count} ({c.percentage}%)
                    </span>
                  </div>
                ))}
              </div>
            </div>

            {/* Picklist Summary */}
            {result.picklist_items && result.picklist_items.length > 0 && (
              <div className="space-y-2 pt-2 border-t border-slate-200 dark:border-slate-800">
                <div className="flex items-center justify-between">
                  <h4 className="text-[11px] font-bold text-slate-500 dark:text-slate-400 uppercase tracking-wider">
                    SKU Picklist ({result.picklist_items.length})
                  </h4>
                  {picklistCsvUrl && (
                    <a
                      href={picklistCsvUrl}
                      download
                      className="text-[11px] text-violet-600 dark:text-violet-400 hover:underline font-medium"
                    >
                      Download CSV
                    </a>
                  )}
                </div>
                <div className="max-h-56 overflow-y-auto space-y-1 pr-1">
                  {result.picklist_items.map((item, idx) => (
                    <div
                      key={idx}
                      className="flex items-center justify-between text-[11px] p-2 rounded-lg bg-slate-50 dark:bg-slate-900/80 border border-slate-200 dark:border-slate-800"
                    >
                      <span className="font-mono text-slate-800 dark:text-slate-200 truncate pr-2">{item.sku}</span>
                      <span className="text-slate-500 dark:text-slate-400 shrink-0 font-medium">{item.total_quantity} qty</span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Ambiguity / Safety Warnings if any */}
            {result.total_pages_flagged > 0 && (
              <div className="p-3 rounded-xl bg-amber-50 dark:bg-amber-950/40 border border-amber-300 dark:border-amber-500/40 text-amber-900 dark:text-amber-200 text-xs space-y-1">
                <span className="font-bold text-amber-700 dark:text-amber-300 block">
                  {result.total_pages_flagged} Page(s) Flagged
                </span>
                <p className="text-[11px] text-amber-800 dark:text-amber-300/80 leading-relaxed">
                  Pages with ambiguous layouts or address blocks near the invoice line were preserved in full to prevent parcel delivery loss.
                </p>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Subtle Bottom Status Bar */}
      <div className="px-4 py-1.5 bg-slate-100 dark:bg-[#090E1A] border-t border-slate-200 dark:border-slate-800/80 flex items-center justify-between text-[11px] text-slate-600 dark:text-slate-400 shrink-0">
        <div className="flex items-center space-x-2">
          <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 dark:bg-emerald-400"></span>
          <span>4×6 inch Thermal Format</span>
          <span className="text-slate-400 dark:text-slate-600">•</span>
          <span className="font-mono text-[10px] text-slate-500 dark:text-slate-400">Auto-Fit ({fitZoom}%)</span>
        </div>
        <div className="hidden sm:flex items-center space-x-3 text-[10px] text-slate-500 dark:text-slate-400 font-mono">
          <span>Ctrl+P to Print</span>
          <span>Ctrl+S to Save</span>
          <span>Esc to Close</span>
        </div>
      </div>
    </div>
  );
};
