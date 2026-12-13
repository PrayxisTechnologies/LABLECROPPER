"use client";

import React from "react";
import Link from "next/link";
import { ProcessingJobResponse, User } from "@/lib/types";

interface StockDeductionBannerProps {
  user: User | null;
  summary?: ProcessingJobResponse["stock_deduction_summary"];
}

export const StockDeductionBanner: React.FC<StockDeductionBannerProps> = ({
  user,
  summary,
}) => {
  if (
    user?.settings?.stock_deduction_toast_enabled === false ||
    !summary ||
    (summary.deducted_units || 0) <= 0
  ) {
    return null;
  }

  return (
    <div className="px-4 py-2.5 rounded-xl bg-emerald-50 dark:bg-emerald-950/50 border border-emerald-300 dark:border-emerald-500/40 text-xs sm:text-sm text-emerald-900 dark:text-emerald-200 flex flex-wrap items-center justify-between gap-2">
      <span>
        📦 Auto Stock Updated: <strong>-{summary.deducted_units}</strong> unit(s) deducted across{" "}
        <strong>{summary.deducted_orders}</strong> new unique order(s)
        {(summary.skipped_duplicate_orders || 0) > 0 && (
          <span className="opacity-80">
            {" "}({summary.skipped_duplicate_orders} duplicate order skipped)
          </span>
        )}
      </span>
      <Link
        href="/dashboard/stock"
        className="font-bold text-emerald-700 dark:text-emerald-300 underline text-xs"
      >
        View Stock Ledger →
      </Link>
    </div>
  );
};
