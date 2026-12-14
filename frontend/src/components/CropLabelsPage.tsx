"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { Header } from "@/components/Header";
import { Footer } from "@/components/Footer";
import { MeeshoSeoContent } from "@/components/MeeshoSeoContent";
import { FlipkartSeoContent } from "@/components/FlipkartSeoContent";
import { SnapdealSeoContent } from "@/components/SnapdealSeoContent";
import { DropZone } from "@/components/DropZone";
import { FileList } from "@/components/FileList";
import { AdvancedOptions } from "@/components/AdvancedOptions";
import { LabelPreviewer } from "@/components/LabelPreviewer";
import { UploadSummaryCard } from "@/components/UploadSummaryCard";
import { AmbiguityResolverModal } from "@/components/AmbiguityResolverModal";
import { LabelProcessingHistory } from "@/components/LabelProcessingHistory";
import { DuplicateLabelsAlert } from "@/components/DuplicateLabelsAlert";
import { ExtensionSyncPanel } from "@/components/ExtensionSyncPanel";
import { StockDeductionBanner } from "@/components/StockDeductionBanner";
import {
  UploadedFileItem,
  ProcessingConfig,
  ProcessingJobResponse,
  SortOption,
} from "@/lib/types";
import { useAuth } from "@/lib/auth-context";
import { formatBytes, generateFileId } from "@/lib/utils";
import {
  checkBackendHealth,
  getDownloadPdfUrl,
  getViewPdfUrl,
  processLabelsOnBackend,
} from "@/lib/api";
import {
  apiClaimLocalHistory,
  apiDeleteJob,
  apiGetJobHistory,
  apiResolveAmbiguity,
} from "@/lib/api-auth";
import { DEFAULT_CONFIG, loadSavedConfig, saveUserConfig } from "@/lib/storage";
import { trackSeoEvent } from "@/lib/analytics";
import {
  LocalProcessingItem,
  clearLocalProcessingHistory,
  getLocalProcessingHistory,
  removeLocalProcessingItem,
  saveLocalProcessingItem,
  syncServerJobsToLocalHistory,
} from "@/lib/localHistory";

export interface PlatformCropperProps {
  platformName?: string;
  platformTitle?: string;
  platformSubtitle?: string;
}

export default function CropLabelsPage({
  platformName = "Meesho",
  platformTitle,
  platformSubtitle,
}: PlatformCropperProps) {
  const { user, isAuthenticated } = useAuth();
  const [files, setFiles] = useState<UploadedFileItem[]>([]);
  const [backendOnline, setBackendOnline] = useState<boolean | null>(null);
  const [backendVersion, setBackendVersion] = useState<string>("1.0.0");
  const [isProcessing, setIsProcessing] = useState<boolean>(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [uploadProgress, setUploadProgress] = useState<number>(0);
  const [processingStage, setProcessingStage] = useState<string>("Ready");
  const [progressTelemetry, setProgressTelemetry] = useState<import("@/lib/api").JobTelemetry | null>(null);

  // Auto-loaded from localStorage (Default: SKU + Delivery partner)
  const [processingConfig, setProcessingConfig] = useState<ProcessingConfig>(DEFAULT_CONFIG);

  const [processingResult, setProcessingResult] =
    useState<ProcessingJobResponse | null>(null);
  const [showAmbiguityModal, setShowAmbiguityModal] = useState<boolean>(false);
  const [localHistory, setLocalHistory] = useState<LocalProcessingItem[]>([]);
  const [previewFocusState, setPreviewFocusState] = useState<{
    label: string;
    pages: number[];
    activeIdx: number;
    nonce: number;
  } | null>(null);

  useEffect(() => {
    setPreviewFocusState(null);
  }, [processingResult?.job_id]);

  const handleJumpToPdfPages = (targetPages: number[], label: string) => {
    if (!targetPages || targetPages.length === 0) return;
    setPreviewFocusState((prev) => {
      const isSameTarget =
        prev &&
        prev.label === label &&
        prev.pages.length === targetPages.length &&
        prev.pages[0] === targetPages[0];
      const nextIdx = isSameTarget ? (prev.activeIdx + 1) % targetPages.length : 0;
      return {
        label,
        pages: targetPages,
        activeIdx: nextIdx,
        nonce: (prev?.nonce || 0) + 1,
      };
    });
  };

  const handleStepPreviewFocus = (delta: number) => {
    setPreviewFocusState((prev) => {
      if (!prev || prev.pages.length === 0) return prev;
      const len = prev.pages.length;
      const nextIdx = (prev.activeIdx + delta + len) % len;
      return {
        ...prev,
        activeIdx: nextIdx,
        nonce: prev.nonce + 1,
      };
    });
  };

  // Load saved preferences & local 48-hour history on mount
  useEffect(() => {
    const saved = loadSavedConfig();
    setProcessingConfig(saved);
    setLocalHistory(getLocalProcessingHistory());
  }, []);

  // Sync server history and claim local guest items when authenticated
  useEffect(() => {
    if (isAuthenticated) {
      (async () => {
        try {
          const localItems = getLocalProcessingHistory();
          const jobIds = localItems.map((i) => i.job_id).filter(Boolean);
          if (jobIds.length > 0) {
            await apiClaimLocalHistory(jobIds);
          }
          const serverRes = await apiGetJobHistory(1, 20);
          if (serverRes && Array.isArray(serverRes.items)) {
            const synced = syncServerJobsToLocalHistory(serverRes.items);
            setLocalHistory(synced);
          }
        } catch {
          // Keep current local history on offline or error
        }
      })();
    }
  }, [isAuthenticated]);

  const handleRemoveHistoryItem = (jobId: string) => {
    const updated = removeLocalProcessingItem(jobId);
    setLocalHistory(updated);
    if (isAuthenticated) {
      apiDeleteJob(jobId).catch(() => {});
    }
  };

  const handleClearHistory = () => {
    clearLocalProcessingHistory();
    setLocalHistory([]);
  };

  // Backend health polling
  useEffect(() => {
    let isMounted = true;
    async function probe() {
      const res = await checkBackendHealth();
      if (isMounted) {
        setBackendOnline(res.online);
        if (res.data?.version) setBackendVersion(res.data.version);
      }
    }
    probe();
    return () => {
      isMounted = false;
    };
  }, []);

  // Save config changes to localStorage
  const handleConfigChange = (newConfig: ProcessingConfig) => {
    setProcessingConfig(newConfig);
    saveUserConfig(newConfig);
  };

  /**
   * Fast Single-Step Label Processing
   * Executes directly upon file upload without duplicate scans or two-step waiting.
   */
  const executeProcessing = async (
    rawFiles: File[],
    configToUse: ProcessingConfig
  ) => {
    if (rawFiles.length === 0) return;

    if (backendOnline === false) {
      const isLocal =
        typeof window !== "undefined" &&
        (window.location.hostname === "localhost" ||
          window.location.hostname === "127.0.0.1");
      setErrorMessage(
        isLocal
          ? "Local FastAPI Backend is unreachable at http://localhost:8000. Start it in terminal: python -m uvicorn app.main:app --reload --port 8000"
          : "Backend server is connecting to Render. Please wait a moment and try again."
      );
      return;
    }

    setIsProcessing(true);
    setErrorMessage(null);
    setUploadProgress(1);
    setProcessingStage("Uploading");
    setProgressTelemetry(null);
    trackSeoEvent("label_processing_start", {
      marketplace: platformName || "Meesho",
      file_count: rawFiles.length,
      output_format: configToUse.output_format,
    });

    try {
      const response = await processLabelsOnBackend(
        rawFiles,
        configToUse,
        platformName,
        (pct, stage, telemetry) => {
          setUploadProgress(pct);
          setProcessingStage(stage);
          if (telemetry) setProgressTelemetry(telemetry);
        }
      );
      setProcessingResult(response);
      trackSeoEvent("label_processing_complete", {
        marketplace: response.marketplace || platformName || "Meesho",
        label_count: response.total_labels_generated,
        output_format: response.config.output_format,
      });
      if (typeof window !== "undefined") {
        window.dispatchEvent(new Event("labelflow-stock-updated"));
      }

      // Auto-save guest / local 48-hour processing history
      const totalBytes = rawFiles.reduce((acc, f) => acc + f.size, 0);
      const outputFilename =
        response.formatted_filename ||
        `${(platformName || "meesho").toLowerCase()}1prayxis.pdf`;

      const historyItem: LocalProcessingItem = {
        id: response.job_id,
        job_id: response.job_id,
        filename: outputFilename,
        original_files: rawFiles.map((f) => f.name),
        created_at: Date.now(),
        total_labels: response.total_labels_generated,
        total_files: rawFiles.length,
        formatted_size: formatBytes(totalBytes),
        marketplace: platformName || "Meesho",
        type_badge: response.config.remove_invoice ? "Label Only" : "Full Label",
        download_url: getDownloadPdfUrl(response.job_id),
        view_url: getViewPdfUrl(response.job_id),
      };

      saveLocalProcessingItem(historyItem);
      setLocalHistory(getLocalProcessingHistory());

      // Acknowledge printing to server cloud vault so all connected browsers update immediately!
      try {
        const token =
          typeof window !== "undefined"
            ? localStorage.getItem("labelflow_jwt_token") || localStorage.getItem("labelflow_token")
            : null;
        if (token) {
          const apiBase =
            window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1"
              ? "http://localhost:8000/api/v1"
              : "/api/v1";
          fetch(`${apiBase}/cloud-vault/mark-printed`, {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              Authorization: `Bearer ${token}`,
            },
            body: JSON.stringify({
              filenames: rawFiles.map((f) => f.name),
              job_id: response.job_id,
            }),
          }).catch(() => {});
        }
      } catch {}

      // Broadcast live processing success & history to Chrome Extension
      if (typeof window !== "undefined") {
        window.postMessage(
          {
            source: "LABELFLOW_WEBSITE",
            type: "LABELFLOW_PROCESSING_SUCCESS",
            job_id: response.job_id,
            historyItem: historyItem,
            filenames: rawFiles.map((f) => f.name),
          },
          "*"
        );
      }

      if (
        response.has_ambiguity &&
        response.ambiguous_labels &&
        response.ambiguous_labels.length > 0
      ) {
        setShowAmbiguityModal(true);
      }
      // Update page counts on files if needed
      if (response.total_input_pages > 0) {
        setFiles((prev) =>
          prev.map((f) => ({ ...f, pageCount: response.total_input_pages }))
        );
      }
    } catch (err: unknown) {
      const msg =
        err instanceof Error
          ? err.message
          : "An unexpected error occurred while generating shipping labels.";
      if (msg.toLowerCase().includes("wrong platform")) {
        setFiles([]);
        setProcessingResult(null);
      }
      setErrorMessage(msg);
    } finally {
      setIsProcessing(false);
    }
  };

  const handleFilesSelected = async (newFiles: File[]) => {
    setErrorMessage(null);
    const additions: UploadedFileItem[] = [];
    const existingNames = new Set(files.map((f) => f.name));

    for (const file of newFiles) {
      if (!existingNames.has(file.name)) {
        additions.push({
          id: generateFileId(),
          file,
          name: file.name,
          size: file.size,
          formattedSize: formatBytes(file.size),
          status: "ready",
          pageCount: undefined,
        });
      }
    }

    if (additions.length > 0) {
      const updated = [...files, ...additions];
      setFiles(updated);
      // For a fresh upload, always start with 0 exclusions so all labels are processed
      const cleanConfig: ProcessingConfig = files.length === 0 ? {
        ...processingConfig,
        excluded_main_skus: [],
        excluded_skus: [],
        excluded_couriers: [],
      } : processingConfig;
      if (files.length === 0) {
        setProcessingConfig(cleanConfig);
      }
      executeProcessing(
        updated.map((u) => u.file),
        cleanConfig
      );
    }
  };

  /**
   * Dedicated Chrome Extension 1-Click Vault Import Handler
   * Replaces any existing batch with incoming files directly without duplicate name filtering,
   * resets exclusions, and triggers immediate cropping.
   */
  const handleExtensionImportFiles = async (incomingFiles: File[]) => {
    if (!incomingFiles || incomingFiles.length === 0) return;
    setErrorMessage(null);
    setProcessingResult(null);

    const newAdditions: UploadedFileItem[] = incomingFiles.map((file) => ({
      id: generateFileId(),
      file,
      name: file.name,
      size: file.size,
      formattedSize: formatBytes(file.size),
      status: "ready",
      pageCount: undefined,
    }));

    setFiles(newAdditions);

    const freshConfig: ProcessingConfig = {
      ...processingConfig,
      excluded_main_skus: [],
      excluded_skus: [],
      excluded_couriers: [],
      excluded_order_ids: [],
    };
    setProcessingConfig(freshConfig);

    await executeProcessing(
      newAdditions.map((u) => u.file),
      freshConfig
    );
  };

  // Global Window Message Listener for Chrome Extension (Auto-Cropping on Meesho/Platform Cropper)
  useEffect(() => {
    const handleExtensionMessage = (event: MessageEvent) => {
      if (typeof window === "undefined") return;
      if (event.origin !== window.location.origin) return;

      const data = event.data;
      if (!data || typeof data !== "object") return;

      if (data.type === "LABELFLOW_VAULT_IMPORT") {
        if (data._handledByCropLabelsPage) return;
        data._handledByCropLabelsPage = true;

        const incomingFiles = (data.files || []) as Array<{
          id: string;
          name: string;
          size: number;
          type: string;
          base64?: string;
          buffer?: ArrayBuffer;
        }>;

        if (!incomingFiles || incomingFiles.length === 0) return;

        try {
          const reconstructed: File[] = incomingFiles.map((item) => {
            let blob: Blob;
            if (item.base64 && typeof item.base64 === "string") {
              const binaryString = atob(item.base64);
              const bytes = new Uint8Array(binaryString.length);
              for (let i = 0; i < binaryString.length; i++) {
                bytes[i] = binaryString.charCodeAt(i);
              }
              blob = new Blob([bytes], { type: item.type || "application/pdf" });
            } else if (
              item.buffer &&
              (item.buffer instanceof ArrayBuffer || ArrayBuffer.isView(item.buffer))
            ) {
              blob = new Blob([item.buffer], { type: item.type || "application/pdf" });
            } else {
              throw new Error(`File payload for "${item.name}" has no valid binary data.`);
            }

            return new File([blob], item.name, {
              type: item.type || "application/pdf",
              lastModified: Date.now(),
            });
          });

          if (reconstructed.length > 0) {
            handleExtensionImportFiles(reconstructed);

            const fileIds = incomingFiles.map((i) => i.id).filter(Boolean);
            if (fileIds.length > 0) {
              window.postMessage(
                {
                  source: "LABELFLOW_WEBSITE",
                  type: "LABELFLOW_VAULT_IMPORT_RECEIVED",
                  fileIds: fileIds,
                },
                window.location.origin
              );
            }
          }
        } catch (err) {
          console.error("Failed to reconstruct extension files:", err);
        }
      }
    };

    window.addEventListener("message", handleExtensionMessage);
    window.postMessage({ type: "LABELFLOW_PAGE_READY" }, window.location.origin);

    return () => {
      window.removeEventListener("message", handleExtensionMessage);
    };
  }, [processingConfig]);

  const handleRemoveFile = (id: string) => {
    const remaining = files.filter((item) => item.id !== id);
    setFiles(remaining);
    if (remaining.length > 0) {
      executeProcessing(
        remaining.map((u) => u.file),
        processingConfig
      );
    } else {
      setProcessingResult(null);
    }
  };

  const handleClearAll = () => {
    setFiles([]);
    setProcessingResult(null);
    setErrorMessage(null);
    setProcessingConfig((prev) => ({
      ...prev,
      excluded_main_skus: [],
      excluded_skus: [],
      excluded_couriers: [],
      excluded_order_ids: [],
    }));
  };

  const handleResetBatch = () => {
    setProcessingResult(null);
    setFiles([]);
    setErrorMessage(null);
    setProcessingConfig((prev) => ({
      ...prev,
      excluded_main_skus: [],
      excluded_skus: [],
      excluded_couriers: [],
      excluded_order_ids: [],
    }));
  };

  const handleUpdateBatch = async ({
    sort,
    excluded_main_skus,
    excluded_skus,
    excluded_couriers,
    excluded_marketplaces = [],
    smart_sku_detection,
  }: {
    sort: SortOption;
    excluded_main_skus: string[];
    excluded_skus: string[];
    excluded_couriers: string[];
    excluded_marketplaces?: string[];
    smart_sku_detection?: boolean;
  }) => {
    const updatedConfig: ProcessingConfig = {
      ...processingConfig,
      sort_by: sort,
      enable_sku_picklist:
        sort === "sku" ||
        sort === "sku_courier" ||
        sort === "marketplace_sku_courier" ||
        sort === "sku_marketplace_courier" ||
        sort === "courier_sku_marketplace" ||
        sort === "courier_marketplace_sku" ||
        sort === "sku_courier_marketplace"
          ? true
          : processingConfig.enable_sku_picklist,
      smart_sku_detection:
        smart_sku_detection !== undefined
          ? smart_sku_detection
          : processingConfig.smart_sku_detection,
      excluded_main_skus,
      excluded_skus,
      excluded_couriers,
      excluded_marketplaces,
      excluded_order_ids: processingConfig.excluded_order_ids || [],
    };
    setProcessingConfig(updatedConfig);
    saveUserConfig(updatedConfig);

    if (processingResult?.job_id) {
      setIsProcessing(true);
      setErrorMessage(null);
      try {
        const updated = await apiResolveAmbiguity(
          processingResult.job_id,
          [],
          updatedConfig as unknown as Record<string, unknown>
        );
        setProcessingResult(updated);
        setPreviewFocusState(null);
        if (typeof window !== "undefined") {
          window.dispatchEvent(new Event("labelflow-stock-updated"));
        }
        return;
      } catch {
        // fallback below
      } finally {
        setIsProcessing(false);
      }
    }

    if (files.length > 0) {
      executeProcessing(
        files.map((f) => f.file),
        updatedConfig
      );
    }
  };

  // Exclude all duplicate labels in one click
  const handleExcludeAllDuplicates = () => {
    if (!processingResult || !processingResult.duplicate_labels) return;
    const allDupIds = processingResult.duplicate_labels
      .map((d) => d.order_id || d.wbl_id || "")
      .filter(Boolean);
    const updatedOrderExclusions = Array.from(
      new Set([...(processingConfig.excluded_order_ids || []), ...allDupIds])
    );
    const updatedConfig: ProcessingConfig = {
      ...processingConfig,
      excluded_order_ids: updatedOrderExclusions,
    };
    setProcessingConfig(updatedConfig);
    if (files.length > 0) {
      executeProcessing(
        files.map((f) => f.file),
        updatedConfig
      );
    }
  };

  // Exclude selected duplicate labels from modal
  const handleExcludeSelectedDuplicates = (orderIds: string[]) => {
    const updatedOrderExclusions = Array.from(
      new Set([...(processingConfig.excluded_order_ids || []), ...orderIds])
    );
    const updatedConfig: ProcessingConfig = {
      ...processingConfig,
      excluded_order_ids: updatedOrderExclusions,
    };
    setProcessingConfig(updatedConfig);
    if (files.length > 0) {
      executeProcessing(
        files.map((f) => f.file),
        updatedConfig
      );
    }
  };

  // Restore excluded duplicate labels
  const handleRestoreDuplicates = () => {
    const updatedConfig: ProcessingConfig = {
      ...processingConfig,
      excluded_order_ids: [],
    };
    setProcessingConfig(updatedConfig);
    if (files.length > 0) {
      executeProcessing(
        files.map((f) => f.file),
        updatedConfig
      );
    }
  };

  // Re-generate if user explicitly clicks button or changes options
  const handleManualReProcess = () => {
    if (files.length === 0) return;
    executeProcessing(
      files.map((f) => f.file),
      processingConfig
    );
  };

  const handleConfirmSku = async (
    param:
      | {
          oldSku: string;
          newSku: string;
          keyword: string;
        }
      | {
          resolutions: Array<{
            oldSku: string;
            newSku: string;
            keyword: string;
          }>;
          config?: {
            sort: SortOption;
            excluded_main_skus: string[];
            excluded_skus: string[];
            excluded_couriers: string[];
            excluded_marketplaces?: string[];
            smart_sku_detection?: boolean;
          };
        }
  ) => {
    if (!processingResult) return;
    setIsProcessing(true);
    setErrorMessage(null);

    try {
      let resolutions: Array<{
        raw_product_text: string;
        chosen_sku: string;
        matching_keyword: string;
        remember_rule: boolean;
        job_id: string;
      }> = [];
      let nextConfigPayload: Record<string, unknown> | undefined = undefined;

      if ("resolutions" in param && Array.isArray(param.resolutions)) {
        for (const item of param.resolutions) {
          const kws = (item.keyword || item.oldSku)
            .split(/[,;\n\r]+/)
            .map((k) => k.trim())
            .filter(Boolean);
          const uniqueKws = kws.length > 0 ? Array.from(new Set(kws)) : [item.oldSku];
          for (const kw of uniqueKws) {
            resolutions.push({
              raw_product_text: item.oldSku,
              chosen_sku: item.newSku,
              matching_keyword: kw,
              remember_rule: false,
              job_id: processingResult.job_id,
            });
          }
        }
        if (param.config) {
          const updatedConfig: ProcessingConfig = {
            ...processingConfig,
            sort_by: param.config.sort,
            smart_sku_detection:
              param.config.smart_sku_detection !== undefined
                ? param.config.smart_sku_detection
                : processingConfig.smart_sku_detection,
            excluded_main_skus: param.config.excluded_main_skus,
            excluded_skus: param.config.excluded_skus,
            excluded_couriers: param.config.excluded_couriers,
            excluded_marketplaces: param.config.excluded_marketplaces || [],
            excluded_order_ids: processingConfig.excluded_order_ids || [],
          };
          setProcessingConfig(updatedConfig);
          saveUserConfig(updatedConfig);
          nextConfigPayload = updatedConfig as unknown as Record<string, unknown>;
        }
      } else if ("oldSku" in param) {
        const { oldSku, newSku, keyword } = param;
        const kws = (keyword || oldSku)
          .split(/[,;\n\r]+/)
          .map((k) => k.trim())
          .filter(Boolean);
        const uniqueKws = kws.length > 0 ? Array.from(new Set(kws)) : [oldSku];

        resolutions = uniqueKws.map((kw) => ({
          raw_product_text: oldSku,
          chosen_sku: newSku,
          matching_keyword: kw,
          remember_rule: false,
          job_id: processingResult.job_id,
        }));
      }

      const updated = await apiResolveAmbiguity(
        processingResult.job_id,
        resolutions,
        nextConfigPayload
      );
      setProcessingResult(updated);
      if (typeof window !== "undefined") {
        window.dispatchEvent(new Event("labelflow-stock-updated"));
      }
    } catch (err: unknown) {
      const msg =
        err instanceof Error
          ? err.message
          : "Failed to confirm and update SKU.";
      setErrorMessage(msg);
      throw err;
    } finally {
      setIsProcessing(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-50 dark:bg-navy-900 text-slate-900 dark:text-white flex flex-col justify-between transition-colors duration-200">
      <Header backendOnline={backendOnline} backendVersion={backendVersion} />

      {processingResult ? (
        <div className="w-full flex-1 flex flex-col px-2 sm:px-4 lg:px-8 py-2 space-y-4 animate-in fade-in duration-200">
          {/* Ambiguity Confirmation Banner */}
          {processingResult.has_ambiguity &&
            processingResult.ambiguous_labels &&
            processingResult.ambiguous_labels.length > 0 && (
              <div className="p-4 rounded-2xl bg-amber-50 dark:bg-amber-500/10 border border-amber-300 dark:border-amber-500/40 text-amber-900 dark:text-amber-200 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 shadow-md transition-colors">
                <div className="flex items-center space-x-2.5">
                  <div className="w-8 h-8 rounded-xl bg-amber-100 dark:bg-amber-500/20 border border-amber-300 dark:border-amber-500/40 flex items-center justify-center text-amber-700 dark:text-amber-400 shrink-0">
                    <svg className="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5">
                      <circle cx="12" cy="12" r="10" />
                      <line x1="12" y1="8" x2="12" y2="12" />
                      <line x1="12" y1="16" x2="12.01" y2="16" />
                    </svg>
                  </div>
                  <div>
                    <h4 className="text-xs sm:text-sm font-bold text-slate-900 dark:text-white">
                      {processingResult.ambiguous_labels.length} shipping label(s) have multiple candidate SKUs
                    </h4>
                    <p className="text-[11px] text-amber-800 dark:text-amber-300/80">
                      Confirm the correct product mapping so your labels are sorted with 100% precision.
                    </p>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => setShowAmbiguityModal(true)}
                  className="px-4 py-2 rounded-xl bg-amber-400 hover:bg-amber-300 text-navy-950 font-bold text-xs shadow-md transition-all self-start sm:self-auto"
                >
                  Confirm SKUs Now
                </button>
              </div>
            )}

          {/* Live Stock Deduction Summary Banner */}
          <StockDeductionBanner
            user={user}
            summary={processingResult.stock_deduction_summary}
          />

          {/* Duplicate Orders Detection Banner & Inspector */}
          {user?.settings?.duplicate_order_warning_enabled !== false && (
            <DuplicateLabelsAlert
              duplicateLabels={processingResult.duplicate_labels || []}
              allLabelsDuplicate={Boolean(processingResult.all_labels_duplicate)}
              excludedDuplicatesCount={processingResult.excluded_duplicates_count || 0}
              totalLabelsGenerated={processingResult.total_labels_generated}
              onExcludeAllDuplicates={handleExcludeAllDuplicates}
              onExcludeSelectedDuplicates={handleExcludeSelectedDuplicates}
              onResetBatch={handleResetBatch}
              onRestoreDuplicates={handleRestoreDuplicates}
            />
          )}

          {/* Side-by-side Split Workspace: Left = SKU Filters, Right = Generated 4x6 Label */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 lg:gap-5 items-stretch">
            {/* Left Side: SKU Filters, Delivery Partners & Sort Controls (Half Screen: 6/12) */}
            <div className="lg:col-span-6 xl:col-span-6 flex flex-col h-[calc(100vh-95px)] min-h-[700px]">
              <UploadSummaryCard
                data={{
                  total_files: processingResult.total_files,
                  total_pages: processingResult.total_input_pages,
                  total_labels: processingResult.total_labels_generated,
                  courier_breakdown: processingResult.courier_breakdown,
                  marketplace_breakdown: processingResult.marketplace_breakdown || [],
                  main_skus: processingResult.main_skus || [],
                  all_skus: processingResult.all_skus || [],
                }}
                currentSort={processingConfig.sort_by as SortOption}
                isReSorting={isProcessing}
                activeExcludedMainSkus={processingConfig.excluded_main_skus || []}
                activeExcludedSkus={processingConfig.excluded_skus || []}
                activeExcludedCouriers={processingConfig.excluded_couriers || []}
                activeExcludedMarketplaces={processingConfig.excluded_marketplaces || []}
                smartSkuDetection={Boolean(processingConfig.smart_sku_detection)}
                pages={processingResult.pages || []}
                onJumpToPage={handleJumpToPdfPages}
                onUpdateBatch={handleUpdateBatch}
                onConfirmSku={handleConfirmSku}
              />
            </div>

            {/* Right Side: Generated 4×6 Label Document Workspace (Half Screen: 6/12) */}
            <div className="lg:col-span-6 xl:col-span-6 flex flex-col h-[calc(100vh-95px)] min-h-[700px]">
              <LabelPreviewer
                result={processingResult}
                onReset={handleResetBatch}
                focusPage={previewFocusState ? previewFocusState.pages[previewFocusState.activeIdx] : 1}
                focusNonce={previewFocusState?.nonce || 0}
                focusInfo={
                  previewFocusState
                    ? {
                        label: previewFocusState.label,
                        page: previewFocusState.pages[previewFocusState.activeIdx],
                        index: previewFocusState.activeIdx,
                        total: previewFocusState.pages.length,
                      }
                    : null
                }
                onPrevFocusPage={() => handleStepPreviewFocus(-1)}
                onNextFocusPage={() => handleStepPreviewFocus(1)}
                onClearFocus={() => setPreviewFocusState(null)}
              />
            </div>
          </div>

          {/* Local 48-Hour Processing History */}
          <div className="w-full pt-2">
            <LabelProcessingHistory
              history={localHistory}
              onRemoveItem={handleRemoveHistoryItem}
              onClearAll={handleClearHistory}
            />
          </div>
        </div>
      ) : (
        <main className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-6 w-full">
          <div className="space-y-1">
            <h1 className="text-2xl sm:text-3xl font-extrabold text-slate-900 dark:text-white">
              {platformTitle || `Crop ${platformName} Labels`}
            </h1>
            <p className="text-xs sm:text-sm text-slate-600 dark:text-slate-300">
              {platformSubtitle ||
                `Upload your ${platformName} PDF to automatically crop 4×6 thermal labels and organize by Main SKU & Delivery Partner.`}
            </p>
          </div>

          {errorMessage && (
            <div
              role="alert"
              className="p-4 sm:p-5 rounded-2xl bg-rose-50 dark:bg-rose-950/60 border border-rose-300 dark:border-rose-500/50 text-rose-900 dark:text-rose-100 text-sm flex items-start justify-between space-x-3 shadow-sm animate-in fade-in"
            >
              <div className="flex items-start space-x-3">
                <div className="w-8 h-8 rounded-xl bg-rose-100 dark:bg-rose-500/20 border border-rose-300 dark:border-rose-500/40 flex items-center justify-center text-rose-600 dark:text-rose-400 shrink-0 mt-0.5">
                  <svg className="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5">
                    <circle cx="12" cy="12" r="10" />
                    <line x1="12" y1="8" x2="12" y2="12" />
                    <line x1="12" y1="16" x2="12.01" y2="16" />
                  </svg>
                </div>
                <div className="space-y-2">
                  {errorMessage.toLowerCase().includes("wrong platform") && (
                    <p className="font-bold text-rose-800 dark:text-rose-200 text-sm">
                      Wrong Platform Label Detected
                    </p>
                  )}
                  <p className="text-xs sm:text-sm leading-relaxed text-rose-800 dark:text-rose-200">
                    {errorMessage.replace(/^Wrong Platform Label Detected:\s*/i, "")}
                  </p>
                  {errorMessage.toLowerCase().includes("wrong platform") && (
                    <div className="flex flex-wrap items-center gap-2 pt-1 text-xs font-semibold">
                      <Link
                        href="/"
                        className="px-3 py-1 rounded-lg bg-white dark:bg-navy-900 border border-rose-300 dark:border-rose-500/40 text-slate-800 dark:text-white hover:border-cyan-500 transition-colors"
                      >
                        All-in-One Home Cropper →
                      </Link>
                      {platformName !== "Meesho" && (
                        <Link
                          href="/meesho-label-cropper"
                          className="px-3 py-1 rounded-lg bg-white dark:bg-navy-900 border border-rose-300 dark:border-rose-500/40 text-slate-800 dark:text-white hover:border-cyan-500 transition-colors"
                        >
                          Meesho Cropper
                        </Link>
                      )}
                      {platformName !== "Flipkart" && (
                        <Link
                          href="/flipkart-label-cropper"
                          className="px-3 py-1 rounded-lg bg-white dark:bg-navy-900 border border-rose-300 dark:border-rose-500/40 text-slate-800 dark:text-white hover:border-cyan-500 transition-colors"
                        >
                          Flipkart Cropper
                        </Link>
                      )}
                      {platformName !== "Snapdeal" && (
                        <Link
                          href="/snapdeal-label-cropper"
                          className="px-3 py-1 rounded-lg bg-white dark:bg-navy-900 border border-rose-300 dark:border-rose-500/40 text-slate-800 dark:text-white hover:border-cyan-500 transition-colors"
                        >
                          Snapdeal Cropper
                        </Link>
                      )}
                    </div>
                  )}
                </div>
              </div>
              <button
                type="button"
                onClick={() => setErrorMessage(null)}
                className="text-rose-500 dark:text-rose-400 hover:text-rose-900 dark:hover:text-white text-lg leading-none px-1 cursor-pointer"
                aria-label="Dismiss error"
              >
                ×
              </button>
            </div>
          )}

          <div className="space-y-4">
            <ExtensionSyncPanel
              onImportFiles={handleFilesSelected}
              isProcessing={isProcessing}
            />

            <DropZone
              platformName={platformName}
              onFilesSelected={handleFilesSelected}
              onError={(msg) => setErrorMessage(msg)}
              disabled={isProcessing}
              isProcessing={isProcessing}
              progressPercent={uploadProgress}
              processingStage={processingStage}
              telemetry={progressTelemetry}
            />

            <FileList
              files={files}
              onRemoveFile={handleRemoveFile}
              onClearAll={handleClearAll}
              disabled={isProcessing}
            />

            <AdvancedOptions
              config={processingConfig}
              onChange={handleConfigChange}
              disabled={isProcessing}
            />

            {files.length > 0 && !isProcessing && (
              <div className="flex justify-end pt-1">
                <button
                  type="button"
                  onClick={handleManualReProcess}
                  disabled={isProcessing}
                  className="w-full sm:w-auto px-8 py-3.5 rounded-xl font-bold text-sm bg-gradient-to-r from-cyan-neon to-purple-brand text-navy-950 hover:shadow-glow hover:brightness-110 active:scale-95 cursor-pointer shadow-lg transition-all flex items-center justify-center space-x-2"
                >
                  <span>Re-Generate & Apply Settings</span>
                </button>
              </div>
            )}
          </div>

          {/* Local 48-Hour Processing History Card */}
          <LabelProcessingHistory
            history={localHistory}
            onRemoveItem={handleRemoveHistoryItem}
            onClearAll={handleClearHistory}
          />

          {/* Platform Specific SEO Content */}
          {platformName?.toLowerCase().includes("meesho") && <MeeshoSeoContent />}
          {platformName?.toLowerCase().includes("flipkart") && <FlipkartSeoContent />}
          {platformName?.toLowerCase().includes("snapdeal") && <SnapdealSeoContent />}
        </main>
      )}

      <Footer />

      {/* Ambiguity Confirmation Modal */}
      {showAmbiguityModal && processingResult && processingResult.ambiguous_labels && (
        <AmbiguityResolverModal
          jobId={processingResult.job_id}
          ambiguousLabels={processingResult.ambiguous_labels}
          onResolved={(updated) => {
            setProcessingResult(updated);
            setShowAmbiguityModal(false);
          }}
          onClose={() => setShowAmbiguityModal(false)}
        />
      )}
    </div>
  );
}
