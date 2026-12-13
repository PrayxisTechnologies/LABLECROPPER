"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useAuth } from "@/lib/auth-context";
import { UserSettings } from "@/lib/types";

export default function SettingsPage() {
  const { user, updateSettings } = useAuth();

  const [form, setForm] = useState<UserSettings>({
    default_sort_mode: "sku_courier",
    default_invoice_removal: true,
    default_picklist: true,
    sku_matching_sensitivity: "medium",
    auto_save_to_drive: true,
    low_stock_warning_enabled: true,
    default_low_stock_threshold: 10,
    auto_deduct_stock_on_crop: true,
    notify_out_of_stock_only: false,
    duplicate_order_warning_enabled: true,
    stock_deduction_toast_enabled: true,
  });

  const [saving, setSaving] = useState<boolean>(false);
  const [savedNotice, setSavedNotice] = useState<string | null>(null);
  const [errorNotice, setErrorNotice] = useState<string | null>(null);

  useEffect(() => {
    if (user?.settings) {
      setForm({
        default_sort_mode: user.settings.default_sort_mode ?? "sku_courier",
        default_invoice_removal: user.settings.default_invoice_removal ?? true,
        default_picklist: user.settings.default_picklist ?? true,
        sku_matching_sensitivity: user.settings.sku_matching_sensitivity ?? "medium",
        auto_save_to_drive: user.settings.auto_save_to_drive ?? true,
        low_stock_warning_enabled: user.settings.low_stock_warning_enabled ?? true,
        default_low_stock_threshold: user.settings.default_low_stock_threshold ?? 10,
        auto_deduct_stock_on_crop: user.settings.auto_deduct_stock_on_crop ?? true,
        notify_out_of_stock_only: user.settings.notify_out_of_stock_only ?? false,
        duplicate_order_warning_enabled: user.settings.duplicate_order_warning_enabled ?? true,
        stock_deduction_toast_enabled: user.settings.stock_deduction_toast_enabled ?? true,
      });
    }
  }, [user]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setSavedNotice(null);
    setErrorNotice(null);

    try {
      await updateSettings(form);
      if (typeof window !== "undefined") {
        window.dispatchEvent(new Event("labelflow-stock-updated"));
      }
      setSavedNotice("Settings & notification preferences saved!");
      setTimeout(() => setSavedNotice(null), 4000);
    } catch (err: unknown) {
      setErrorNotice(err instanceof Error ? err.message : "Failed to save settings.");
    } finally {
      setSaving(false);
    }
  };

  const ToggleRow = ({
    label,
    desc,
    checked,
    onChange,
  }: {
    label: string;
    desc: string;
    checked: boolean;
    onChange: (val: boolean) => void;
  }) => (
    <div className="flex items-center justify-between gap-4 py-3.5 border-b border-slate-100 dark:border-navy-800/80 last:border-0">
      <div className="space-y-0.5">
        <div className="text-xs sm:text-sm font-bold text-slate-900 dark:text-white">{label}</div>
        <div className="text-[11px] sm:text-xs text-slate-500 dark:text-slate-400">{desc}</div>
      </div>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        onClick={() => onChange(!checked)}
        className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200 ${
          checked ? "bg-cyan-500 dark:bg-cyan-neon" : "bg-slate-300 dark:bg-navy-700"
        }`}
      >
        <span
          className={`pointer-events-none inline-block h-5 w-5 transform rounded-full bg-white dark:bg-navy-950 shadow transition duration-200 ${
            checked ? "translate-x-5" : "translate-x-0"
          }`}
        />
      </button>
    </div>
  );

  return (
    <form onSubmit={handleSave} className="max-w-4xl space-y-6">
      {/* Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-2xl font-extrabold text-slate-900 dark:text-white tracking-tight">
            Settings &amp; Notifications
          </h1>
          <p className="text-xs sm:text-sm text-slate-600 dark:text-slate-400 mt-1">
            Control site-wide low stock warnings, automatic order stock deduction, and seller notification preferences.
          </p>
        </div>

        <Link
          href="/dashboard/stock"
          className="px-3.5 py-2 rounded-xl bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-700 text-xs font-bold text-slate-700 dark:text-slate-200 hover:border-cyan-500 transition-colors self-start"
        >
          📦 Go to Stock Management →
        </Link>
      </div>

      {savedNotice && (
        <div className="p-3.5 rounded-xl bg-emerald-50 dark:bg-emerald-950/60 border border-emerald-300 dark:border-emerald-500/40 text-xs sm:text-sm text-emerald-800 dark:text-emerald-200">
          ✓ {savedNotice}
        </div>
      )}
      {errorNotice && (
        <div className="p-3.5 rounded-xl bg-rose-50 dark:bg-rose-950/60 border border-rose-300 dark:border-rose-500/40 text-xs sm:text-sm text-rose-800 dark:text-rose-200">
          ⚠️ {errorNotice}
        </div>
      )}

      {/* Section 1: Low Stock & Inventory Notifications */}
      <section className="rounded-2xl bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 p-5 sm:p-6 shadow-sm space-y-2">
        <div className="flex items-center space-x-2 pb-2 border-b border-slate-200 dark:border-navy-800">
          <span className="text-base">⚠️</span>
          <h2 className="text-sm sm:text-base font-extrabold text-slate-900 dark:text-white">
            Stock &amp; Low-Inventory Warnings
          </h2>
        </div>

        <ToggleRow
          label="Show Low Stock Warning on Site"
          desc="Site open karte hi upar warning banner dikhaye jab kisi product ka stock kam ya 0 ho jaye."
          checked={Boolean(form.low_stock_warning_enabled)}
          onChange={(v) => setForm((p) => ({ ...p, low_stock_warning_enabled: v }))}
        />

        <ToggleRow
          label="Auto-Deduct Stock When Labels Are Cropped"
          desc="Har unique Order ID ke liye product quantity (e.g. Flipkart Net Qty 10) automatic stock se minus kare."
          checked={Boolean(form.auto_deduct_stock_on_crop)}
          onChange={(v) => setForm((p) => ({ ...p, auto_deduct_stock_on_crop: v }))}
        />

        <ToggleRow
          label="Alert Only When Out of Stock (0 Units)"
          desc="ON karne par sirf tab warning dikhegi jab stock 0 ho jaye, threshold se pehle nahi."
          checked={Boolean(form.notify_out_of_stock_only)}
          onChange={(v) => setForm((p) => ({ ...p, notify_out_of_stock_only: v }))}
        />

        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 pt-3">
          <div>
            <div className="text-xs sm:text-sm font-bold text-slate-900 dark:text-white">
              Default Low-Stock Threshold
            </div>
            <div className="text-[11px] text-slate-500 dark:text-slate-400">
              Minimum units threshold used when a product does not have a custom threshold.
            </div>
          </div>
          <input
            type="number"
            min={0}
            max={100000}
            value={form.default_low_stock_threshold ?? 10}
            onChange={(e) =>
              setForm((p) => ({
                ...p,
                default_low_stock_threshold: Math.max(0, parseInt(e.target.value || "0", 10) || 0),
              }))
            }
            className="w-28 px-3 py-2 rounded-xl bg-slate-50 dark:bg-navy-950 border border-slate-300 dark:border-navy-700 text-sm font-mono font-bold text-slate-900 dark:text-white"
          />
        </div>
      </section>

      {/* Section 2: Order & Batch Alerts */}
      <section className="rounded-2xl bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 p-5 sm:p-6 shadow-sm space-y-2">
        <div className="flex items-center space-x-2 pb-2 border-b border-slate-200 dark:border-navy-800">
          <span className="text-base">🔔</span>
          <h2 className="text-sm sm:text-base font-extrabold text-slate-900 dark:text-white">
            Order &amp; Batch Notifications
          </h2>
        </div>

        <ToggleRow
          label="Duplicate Order Detection Warnings"
          desc="Pehle print/crop ho chuke order labels dobara upload karne par warning banner dikhaye."
          checked={Boolean(form.duplicate_order_warning_enabled)}
          onChange={(v) => setForm((p) => ({ ...p, duplicate_order_warning_enabled: v }))}
        />

        <ToggleRow
          label="Live Stock Deduction Notifications"
          desc="PDF crop hote hi turant bataye ki kitne orders aur units stock se minus hue."
          checked={Boolean(form.stock_deduction_toast_enabled)}
          onChange={(v) => setForm((p) => ({ ...p, stock_deduction_toast_enabled: v }))}
        />
      </section>

      {/* Section 3: Default Cropping & Backup Preferences */}
      <section className="rounded-2xl bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 p-5 sm:p-6 shadow-sm space-y-3">
        <div className="flex items-center space-x-2 pb-2 border-b border-slate-200 dark:border-navy-800">
          <span className="text-base">⚙️</span>
          <h2 className="text-sm sm:text-base font-extrabold text-slate-900 dark:text-white">
            Default Processing &amp; Backup Preferences
          </h2>
        </div>

        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 py-2 border-b border-slate-100 dark:border-navy-800/80">
          <div>
            <div className="text-xs sm:text-sm font-bold text-slate-900 dark:text-white">Default Sorting Mode</div>
            <div className="text-[11px] text-slate-500 dark:text-slate-400">Default label sequence when opening a batch</div>
          </div>
          <select
            value={form.default_sort_mode}
            onChange={(e) => setForm((p) => ({ ...p, default_sort_mode: e.target.value }))}
            className="px-3 py-2 rounded-xl bg-slate-50 dark:bg-navy-950 border border-slate-300 dark:border-navy-700 text-xs font-semibold text-slate-900 dark:text-white"
          >
            <option value="sku_courier">SKU + Delivery Partner</option>
            <option value="sku">SKU Only</option>
            <option value="courier_partner">Delivery Partner Only</option>
            <option value="original_order">Original PDF Order</option>
          </select>
        </div>

        <ToggleRow
          label="Auto-Remove Customer Tax Invoices"
          desc="Keep only 4×6 shipping labels and strip tax invoices by default."
          checked={Boolean(form.default_invoice_removal)}
          onChange={(v) => setForm((p) => ({ ...p, default_invoice_removal: v }))}
        />

        <ToggleRow
          label="Generate Warehouse SKU Picklist CSV"
          desc="Automatically prepare a consolidated item picking list for each batch."
          checked={Boolean(form.default_picklist)}
          onChange={(v) => setForm((p) => ({ ...p, default_picklist: v }))}
        />

        <ToggleRow
          label="Auto-Backup Batches to Google Drive"
          desc="Automatically save generated PDFs & picklists if Google Drive is linked."
          checked={Boolean(form.auto_save_to_drive)}
          onChange={(v) => setForm((p) => ({ ...p, auto_save_to_drive: v }))}
        />
      </section>

      <div className="flex justify-end">
        <button
          type="submit"
          disabled={saving}
          className="px-6 py-3 rounded-xl bg-gradient-to-r from-cyan-neon to-purple-brand text-navy-950 font-extrabold text-xs sm:text-sm shadow-glow hover:brightness-110 active:scale-95 transition-all cursor-pointer disabled:opacity-50"
        >
          {saving ? "Saving Settings..." : "Save Settings & Notification Preferences"}
        </button>
      </div>
    </form>
  );
}
