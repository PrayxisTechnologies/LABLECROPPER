"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useAuth } from "@/lib/auth-context";
import { apiGetStockAlerts } from "@/lib/api-auth";
import { StockAlertsResponse } from "@/lib/types";

export const LowStockBanner: React.FC = () => {
  const { user, isAuthenticated } = useAuth();
  const [alerts, setAlerts] = useState<StockAlertsResponse | null>(null);
  const [dismissed, setDismissed] = useState<boolean>(false);

  const warningEnabled = user?.settings?.low_stock_warning_enabled !== false;

  const loadAlerts = useCallback(async () => {
    if (!isAuthenticated || !warningEnabled) {
      setAlerts(null);
      return;
    }
    try {
      const data = await apiGetStockAlerts();
      setAlerts(data);
      if (data.total_alerts > 0) {
        setDismissed(false);
      }
    } catch {
      // Non-blocking fail-safe
    }
  }, [isAuthenticated, warningEnabled]);

  useEffect(() => {
    loadAlerts();
  }, [loadAlerts]);

  useEffect(() => {
    const handleRefresh = () => {
      loadAlerts();
    };
    window.addEventListener("labelflow-stock-updated", handleRefresh);
    return () => {
      window.removeEventListener("labelflow-stock-updated", handleRefresh);
    };
  }, [loadAlerts]);

  if (!isAuthenticated || !warningEnabled || dismissed || !alerts || !alerts.warning_enabled || alerts.total_alerts === 0) {
    return null;
  }

  const previewItems = alerts.alert_items.slice(0, 4);
  const extraCount = alerts.total_alerts - previewItems.length;
  const hasOutOfStock = alerts.out_of_stock_count > 0;

  return (
    <div
      role="status"
      className={`w-full border-b px-4 sm:px-6 lg:px-8 py-2.5 text-xs sm:text-sm transition-colors ${
        hasOutOfStock
          ? "bg-rose-50 dark:bg-rose-950/75 border-rose-300 dark:border-rose-500/40 text-rose-900 dark:text-rose-100"
          : "bg-amber-50 dark:bg-amber-950/70 border-amber-300 dark:border-amber-500/40 text-amber-950 dark:text-amber-100"
      }`}
    >
      <div className="max-w-7xl mx-auto flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div className="flex items-start sm:items-center gap-2.5 flex-wrap">
          <span
            className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-extrabold uppercase tracking-wide shrink-0 ${
              hasOutOfStock
                ? "bg-rose-600 text-white"
                : "bg-amber-500 text-navy-950"
            }`}
          >
            <span>{hasOutOfStock ? "🚨 Out / Low Stock" : "⚠️ Low Stock Alert"}</span>
            <span>({alerts.total_alerts})</span>
          </span>

          <span className="font-medium text-xs sm:text-[13px]">
            Aapka stock low ho raha hai:
          </span>

          <div className="flex flex-wrap items-center gap-1.5">
            {previewItems.map((it) => (
              <span
                key={it.id}
                className={`px-2 py-0.5 rounded-md font-mono text-[11px] font-bold border ${
                  it.stock_qty <= 0
                    ? "bg-rose-100 dark:bg-rose-900/60 border-rose-300 dark:border-rose-500/50 text-rose-800 dark:text-rose-200"
                    : "bg-white/90 dark:bg-navy-900/80 border-amber-300 dark:border-amber-600/50 text-amber-900 dark:text-amber-200"
                }`}
              >
                {it.sku_code}: {it.stock_qty} {it.unit}
              </span>
            ))}
            {extraCount > 0 && (
              <span className="text-[11px] font-semibold opacity-80">
                +{extraCount} more
              </span>
            )}
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <Link
            href="/dashboard/stock"
            className="px-3 py-1 rounded-lg bg-slate-900 dark:bg-cyan-neon text-white dark:text-navy-950 font-bold text-[11px] hover:opacity-90 transition-opacity"
          >
            Update Stock →
          </Link>
          <Link
            href="/dashboard/settings"
            className="px-2.5 py-1 rounded-lg bg-white/80 dark:bg-navy-900/80 border border-slate-300 dark:border-navy-700 text-slate-700 dark:text-slate-200 font-semibold text-[11px] hover:border-cyan-500 transition-colors"
            title="Turn low stock warning ON/OFF"
          >
            Settings
          </Link>
          <button
            type="button"
            onClick={() => setDismissed(true)}
            className="p-1 text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-white text-sm leading-none cursor-pointer"
            aria-label="Dismiss stock warning"
            title="Hide for now"
          >
            ×
          </button>
        </div>
      </div>
    </div>
  );
};
