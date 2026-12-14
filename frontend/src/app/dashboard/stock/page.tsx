"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  apiCreateInventoryItem,
  apiGetInventory,
  apiGetStockTransactions,
  apiUpdateInventoryItem,
} from "@/lib/api-auth";
import {
  InventoryItem,
  InventorySummaryMetrics,
  StockTransactionItem,
} from "@/lib/types";

export default function StockManagementPage() {
  const [items, setItems] = useState<InventoryItem[]>([]);
  const [summary, setSummary] = useState<InventorySummaryMetrics>({
    total_skus: 0,
    tracked_skus: 0,
    total_units_in_stock: 0,
    low_stock_count: 0,
    out_of_stock_count: 0,
    total_deducted_units: 0,
    total_deducted_orders: 0,
  });
  const [transactions, setTransactions] = useState<StockTransactionItem[]>([]);
  const [txTotal, setTxTotal] = useState<number>(0);

  const [activeView, setActiveView] = useState<"inventory" | "ledger">("inventory");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [loading, setLoading] = useState<boolean>(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const hasLoadedOnceRef = useRef<boolean>(false);
  const toastTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Add / Set SKU Stock Modal state
  const [showAddModal, setShowAddModal] = useState<boolean>(false);
  const [newSkuCode, setNewSkuCode] = useState<string>("");
  const [newStockQty, setNewStockQty] = useState<string>("100");
  const [newThreshold, setNewThreshold] = useState<string>("10");
  const [newUnit, setNewUnit] = useState<string>("pcs");
  const [newNotes, setNewNotes] = useState<string>("");
  const [isSubmittingAdd, setIsSubmittingAdd] = useState<boolean>(false);

  // Edit / Update Stock Modal state
  const [editingItem, setEditingItem] = useState<InventoryItem | null>(null);
  const [editMode, setEditMode] = useState<"add" | "set">("add");
  const [editAddQty, setEditAddQty] = useState<string>("");
  const [editQty, setEditQty] = useState<string>("0");
  const [editThreshold, setEditThreshold] = useState<string>("10");
  const [editUnit, setEditUnit] = useState<string>("pcs");
  const [editNotes, setEditNotes] = useState<string>("");
  const [editTrackStock, setEditTrackStock] = useState<boolean>(true);
  const [isSavingEdit, setIsSavingEdit] = useState<boolean>(false);

  const notifyBannerRefresh = () => {
    if (typeof window !== "undefined") {
      window.dispatchEvent(new Event("labelflow-stock-updated"));
    }
  };

  const applySummaryDelta = (prev: InventorySummaryMetrics, oldItem: InventoryItem, newItem: InventoryItem): InventorySummaryMetrics => {
    const oldWasTracked = Boolean(oldItem.track_stock && oldItem.stock_qty !== null);
    const newIsTracked = Boolean(newItem.track_stock && newItem.stock_qty !== null);
    const oldQty = oldWasTracked ? Number(oldItem.stock_qty || 0) : 0;
    const newQty = newIsTracked ? Number(newItem.stock_qty || 0) : 0;
    const oldLow = oldItem.status === "low_stock" ? 1 : 0;
    const newLow = newItem.status === "low_stock" ? 1 : 0;
    const oldOut = oldItem.status === "out_of_stock" ? 1 : 0;
    const newOut = newItem.status === "out_of_stock" ? 1 : 0;

    return {
      ...prev,
      tracked_skus: prev.tracked_skus + (newIsTracked ? 1 : 0) - (oldWasTracked ? 1 : 0),
      total_units_in_stock: Math.max(0, prev.total_units_in_stock + (newQty - oldQty)),
      low_stock_count: Math.max(0, prev.low_stock_count + (newLow - oldLow)),
      out_of_stock_count: Math.max(0, prev.out_of_stock_count + (newOut - oldOut)),
    };
  };

  const loadData = useCallback(async (silent = false) => {
    if (!silent && !hasLoadedOnceRef.current) {
      setLoading(true);
    }
    setErrorMsg(null);
    try {
      const [invRes, txRes] = await Promise.all([
        apiGetInventory({
          search: searchQuery.trim() || undefined,
          status_filter: statusFilter,
        }),
        apiGetStockTransactions({ page: 1, size: 50 }),
      ]);
      hasLoadedOnceRef.current = true;
      setItems(invRes.items || []);
      setSummary(invRes.summary);
      setTransactions(txRes.items || []);
      setTxTotal(txRes.total || 0);
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to load inventory data.");
    } finally {
      setLoading(false);
    }
  }, [searchQuery, statusFilter]);

  useEffect(() => {
    loadData(hasLoadedOnceRef.current);
  }, [loadData]);

  const showToast = (msg: string) => {
    if (toastTimerRef.current) {
      clearTimeout(toastTimerRef.current);
    }
    setSuccessMsg(msg);
    toastTimerRef.current = setTimeout(() => setSuccessMsg(null), 3500);
  };

  const handleOpenEdit = (item: InventoryItem) => {
    const isAlreadyTracked = Boolean(item.track_stock && item.stock_qty !== null);
    setEditingItem(item);
    setEditMode(isAlreadyTracked ? "add" : "set");
    setEditAddQty("");
    setEditQty(String(item.stock_qty ?? 0));
    setEditThreshold(String(item.low_stock_threshold ?? 10));
    setEditUnit(item.unit || "pcs");
    setEditNotes("");
    setEditTrackStock(true);
  };

  const handleSaveEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingItem) return;

    setIsSavingEdit(true);
    setErrorMsg(null);
    try {
      const parsedThresh = Math.max(0, parseInt(editThreshold || "10", 10) || 0);
      const cleanUnit = editUnit.trim() || "pcs";
      const parsedDelta = Math.max(0, parseInt(editAddQty || "0", 10) || 0);
      const parsedExact = Math.max(0, parseInt(editQty || "0", 10) || 0);
      const currentQty = Number(editingItem.stock_qty ?? 0);
      const predictedQty = editMode === "add" ? currentQty + parsedDelta : parsedExact;

      const payload: {
        stock_qty?: number;
        restock_delta?: number;
        low_stock_threshold: number;
        track_stock: boolean;
        unit: string;
        notes?: string;
      } = {
        low_stock_threshold: parsedThresh,
        track_stock: editTrackStock,
        unit: cleanUnit,
        notes: editNotes.trim() || (editMode === "add" && parsedDelta > 0 ? `Added +${parsedDelta} ${cleanUnit}` : undefined),
      };

      if (editMode === "add") {
        if (parsedDelta > 0) {
          payload.restock_delta = parsedDelta;
        }
      } else {
        payload.stock_qty = parsedExact;
      }

      const updated = await apiUpdateInventoryItem(editingItem.id, payload);

      setItems((prev) => prev.map((row) => (row.id === editingItem.id ? updated : row)));
      setSummary((prev) => applySummaryDelta(prev, editingItem, updated));
      setEditingItem(null);
      void loadData(true);
      notifyBannerRefresh();
      showToast(
        editMode === "add" && parsedDelta > 0
          ? `${editingItem.sku_code}: +${parsedDelta} ${cleanUnit} added (New Stock: ${updated.stock_qty ?? predictedQty} ${cleanUnit}).`
          : `${editingItem.sku_code} stock updated (${updated.stock_qty ?? predictedQty} ${cleanUnit}).`
      );
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to update SKU stock.");
    } finally {
      setIsSavingEdit(false);
    }
  };

  const handleAddProduct = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleanSku = newSkuCode.trim().toUpperCase();
    if (!cleanSku) return;

    setIsSubmittingAdd(true);
    setErrorMsg(null);
    try {
      const parsedQty = Math.max(0, parseInt(newStockQty || "0", 10) || 0);
      const parsedThresh = Math.max(0, parseInt(newThreshold || "10", 10) || 0);

      await apiCreateInventoryItem({
        sku_code: cleanSku,
        stock_qty: parsedQty,
        low_stock_threshold: parsedThresh,
        unit: newUnit.trim() || "pcs",
        notes: newNotes.trim() || undefined,
      });

      setShowAddModal(false);
      setNewSkuCode("");
      setNewStockQty("100");
      setNewThreshold("10");
      setNewUnit("pcs");
      setNewNotes("");
      await loadData(true);
      notifyBannerRefresh();
      showToast(`SKU '${cleanSku}' stock saved (${parsedQty} ${newUnit.trim() || "pcs"})!`);
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to save SKU stock.");
    } finally {
      setIsSubmittingAdd(false);
    }
  };

  const getStatusBadge = (status: InventoryItem["status"]) => {
    switch (status) {
      case "out_of_stock":
        return (
          <span className="px-2 py-0.5 rounded-full text-[10px] font-extrabold bg-rose-100 dark:bg-rose-500/20 text-rose-700 dark:text-rose-300 border border-rose-300 dark:border-rose-500/40 uppercase">
            Out of Stock
          </span>
        );
      case "low_stock":
        return (
          <span className="px-2 py-0.5 rounded-full text-[10px] font-extrabold bg-amber-100 dark:bg-amber-500/20 text-amber-800 dark:text-amber-300 border border-amber-300 dark:border-amber-500/40 uppercase">
            Low Stock
          </span>
        );
      case "healthy":
        return (
          <span className="px-2 py-0.5 rounded-full text-[10px] font-extrabold bg-emerald-100 dark:bg-emerald-500/20 text-emerald-700 dark:text-emerald-300 border border-emerald-300 dark:border-emerald-500/40 uppercase">
            In Stock
          </span>
        );
      default:
        return (
          <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-slate-100 dark:bg-navy-800 text-slate-600 dark:text-slate-400 border border-slate-200 dark:border-navy-700 uppercase">
            Not Tracked
          </span>
        );
    }
  };

  return (
    <div className="space-y-6">
      {/* Header Row */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-extrabold text-slate-900 dark:text-white tracking-tight">
            Stock Management &amp; Auto Inventory
          </h1>
          <p className="text-xs sm:text-sm text-slate-600 dark:text-slate-400 mt-1">
            Har unique Order ID par sirf ek baar automatic stock minus hota hai (multi-quantity orders jaise Flipkart Net Qty 10 ke liye poori quantity deduct hoti hai).
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 shrink-0">
          <Link
            href="/dashboard/settings"
            className="px-3.5 py-2 rounded-xl bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-700 text-xs font-bold text-slate-700 dark:text-slate-200 hover:border-cyan-500 transition-colors"
          >
            ⚙️ Alert Settings
          </Link>
          <button
            type="button"
            onClick={() => {
              if (!newSkuCode && items.length > 0) {
                setNewSkuCode(items[0].sku_code);
              }
              setShowAddModal(true);
            }}
            className="px-4 py-2 rounded-xl bg-gradient-to-r from-cyan-500 to-purple-brand text-white dark:text-navy-950 font-extrabold text-xs shadow-md hover:brightness-110 active:scale-95 transition-all cursor-pointer"
          >
            + Set SKU Stock
          </button>
        </div>
      </div>

      {/* Notifications */}
      {errorMsg && (
        <div className="p-3.5 rounded-xl bg-rose-50 dark:bg-rose-950/60 border border-rose-300 dark:border-rose-500/40 text-xs sm:text-sm text-rose-800 dark:text-rose-200 flex items-center justify-between">
          <span>⚠️ {errorMsg}</span>
          <button type="button" onClick={() => setErrorMsg(null)} className="font-bold px-2">×</button>
        </div>
      )}
      {successMsg && (
        <div className="p-3.5 rounded-xl bg-emerald-50 dark:bg-emerald-950/60 border border-emerald-300 dark:border-emerald-500/40 text-xs sm:text-sm text-emerald-800 dark:text-emerald-200 flex items-center justify-between">
          <span>✓ {successMsg}</span>
          <button type="button" onClick={() => setSuccessMsg(null)} className="font-bold px-2">×</button>
        </div>
      )}

      {/* KPI Metrics */}
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3.5">
        <div className="p-4 rounded-2xl bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 shadow-sm">
          <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400">Catalog SKUs</span>
          <div className="mt-1.5 text-2xl font-black text-slate-900 dark:text-white">{summary.total_skus}</div>
          <span className="text-[10px] text-slate-400">{summary.tracked_skus} tracked</span>
        </div>

        <div className="p-4 rounded-2xl bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 shadow-sm">
          <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400">Total Units Available</span>
          <div className="mt-1.5 text-2xl font-black text-cyan-600 dark:text-cyan-neon">{summary.total_units_in_stock}</div>
          <span className="text-[10px] text-slate-400">Across tracked SKUs</span>
        </div>

        <div className="p-4 rounded-2xl bg-white dark:bg-navy-900 border border-amber-200 dark:border-amber-500/30 shadow-sm">
          <span className="text-[11px] font-semibold text-amber-700 dark:text-amber-300">Low Stock Warnings</span>
          <div className="mt-1.5 text-2xl font-black text-amber-600 dark:text-amber-400">{summary.low_stock_count}</div>
          <span className="text-[10px] text-slate-400">At/below threshold</span>
        </div>

        <div className="p-4 rounded-2xl bg-white dark:bg-navy-900 border border-rose-200 dark:border-rose-500/30 shadow-sm">
          <span className="text-[11px] font-semibold text-rose-700 dark:text-rose-300">Out of Stock</span>
          <div className="mt-1.5 text-2xl font-black text-rose-600 dark:text-rose-400">{summary.out_of_stock_count}</div>
          <span className="text-[10px] text-slate-400">0 units left</span>
        </div>

        <div className="p-4 rounded-2xl bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 shadow-sm col-span-2 lg:col-span-1">
          <span className="text-[11px] font-semibold text-slate-500 dark:text-slate-400">Dispatched by Labels</span>
          <div className="mt-1.5 text-2xl font-black text-emerald-600 dark:text-emerald-400">{summary.total_deducted_units}</div>
          <span className="text-[10px] text-slate-400">{summary.total_deducted_orders} unique orders</span>
        </div>
      </div>

      {/* View Switcher & Filters */}
      <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-3 bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 rounded-2xl p-3.5 shadow-sm">
        <div className="flex items-center space-x-2">
          <button
            type="button"
            onClick={() => setActiveView("inventory")}
            className={`px-3.5 py-1.5 rounded-xl text-xs font-bold transition-all cursor-pointer ${
              activeView === "inventory"
                ? "bg-cyan-500/15 text-cyan-700 dark:text-cyan-neon border border-cyan-400/40"
                : "text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-navy-800"
            }`}
          >
            📦 SKU Stock ({items.length})
          </button>
          <button
            type="button"
            onClick={() => setActiveView("ledger")}
            className={`px-3.5 py-1.5 rounded-xl text-xs font-bold transition-all cursor-pointer ${
              activeView === "ledger"
                ? "bg-cyan-500/15 text-cyan-700 dark:text-cyan-neon border border-cyan-400/40"
                : "text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-navy-800"
            }`}
          >
            📜 Order Deductions &amp; Ledger ({txTotal})
          </button>
        </div>

        {activeView === "inventory" && (
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search SKU..."
              className="px-3 py-1.5 rounded-xl text-xs bg-slate-50 dark:bg-navy-950 border border-slate-200 dark:border-navy-700 text-slate-900 dark:text-white focus:outline-none focus:border-cyan-500"
            />
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="px-3 py-1.5 rounded-xl text-xs bg-slate-50 dark:bg-navy-950 border border-slate-200 dark:border-navy-700 text-slate-800 dark:text-slate-200 focus:outline-none focus:border-cyan-500"
            >
              <option value="all">All SKUs</option>
              <option value="tracked">Tracked Only</option>
              <option value="alerts">Low &amp; Out of Stock</option>
              <option value="out_of_stock">Out of Stock (0)</option>
              <option value="untracked">Not Tracked Yet</option>
            </select>
          </div>
        )}
      </div>

      {/* Main Content */}
      {activeView === "inventory" ? (
        <div className="bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 rounded-2xl overflow-hidden shadow-sm">
          {loading ? (
            <div className="p-10 text-center text-xs text-slate-500">Loading stock inventory...</div>
          ) : items.length === 0 ? (
            <div className="p-10 text-center space-y-3">
              <p className="text-sm font-semibold text-slate-700 dark:text-slate-300">
                No SKUs found matching this filter.
              </p>
              <button
                type="button"
                onClick={() => setShowAddModal(true)}
                className="px-4 py-2 rounded-xl bg-cyan-500 text-white font-bold text-xs cursor-pointer"
              >
                + Add Your First Product Stock
              </button>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-navy-800 bg-slate-50 dark:bg-navy-950/60 text-[11px] uppercase tracking-wider text-slate-500 dark:text-slate-400">
                    <th className="py-3 px-4">SKU</th>
                    <th className="py-3 px-4">Status</th>
                    <th className="py-3 px-4">Available Stock</th>
                    <th className="py-3 px-4">Alert Threshold</th>
                    <th className="py-3 px-4">Orders / Units Used</th>
                    <th className="py-3 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-navy-800/80 text-xs">
                  {items.map((item) => (
                    <tr key={item.id} className="hover:bg-slate-50/80 dark:hover:bg-navy-800/30 transition-colors">
                      <td className="py-3.5 px-4">
                        <div className="font-mono font-extrabold text-slate-900 dark:text-white text-sm">
                          {item.sku_code}
                        </div>
                      </td>

                      <td className="py-3.5 px-4">{getStatusBadge(item.status)}</td>

                      <td className="py-3.5 px-4">
                        {item.track_stock && item.stock_qty !== null ? (
                          <div className="flex items-baseline space-x-1">
                            <span
                              className={`text-lg font-mono font-black ${
                                item.status === "out_of_stock"
                                  ? "text-rose-600 dark:text-rose-400"
                                  : item.status === "low_stock"
                                  ? "text-amber-600 dark:text-amber-400"
                                  : "text-emerald-600 dark:text-emerald-400"
                              }`}
                            >
                              {item.stock_qty}
                            </span>
                            <span className="text-[11px] text-slate-500">{item.unit}</span>
                          </div>
                        ) : (
                          <span className="text-[11px] text-slate-400 italic">Click Set Stock to track</span>
                        )}
                      </td>

                      <td className="py-3.5 px-4 font-mono text-slate-600 dark:text-slate-300">
                        ≤ {item.low_stock_threshold} {item.unit}
                      </td>

                      <td className="py-3.5 px-4">
                        <div className="font-mono font-bold text-slate-800 dark:text-slate-200">
                          {item.total_deducted_units} {item.unit}
                        </div>
                        <div className="text-[10px] text-slate-400">
                          {item.total_deducted_orders} unique orders
                        </div>
                      </td>

                      <td className="py-3.5 px-4 text-right">
                        <button
                          type="button"
                          onClick={() => handleOpenEdit(item)}
                          className="px-3.5 py-1.5 rounded-lg bg-cyan-50 dark:bg-cyan-neon/15 border border-cyan-300 dark:border-cyan-neon/30 text-cyan-700 dark:text-cyan-neon font-bold text-[11px] hover:bg-cyan-100 dark:hover:bg-cyan-neon/25 cursor-pointer transition-colors"
                        >
                          {item.track_stock ? "Update Stock" : "Set Stock"}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      ) : (
        <div className="bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 rounded-2xl overflow-hidden shadow-sm">
          {transactions.length === 0 ? (
            <div className="p-10 text-center text-xs text-slate-500">
              No stock deductions or updates recorded yet. Jab aap tracked SKU ke labels crop karenge, har unique Order ID yahan dikhega.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-navy-800 bg-slate-50 dark:bg-navy-950/60 text-[11px] uppercase tracking-wider text-slate-500 dark:text-slate-400">
                    <th className="py-3 px-4">Date &amp; Time</th>
                    <th className="py-3 px-4">SKU</th>
                    <th className="py-3 px-4">Type</th>
                    <th className="py-3 px-4">Order / Note</th>
                    <th className="py-3 px-4">Change</th>
                    <th className="py-3 px-4">Balance After</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-navy-800/80 text-xs">
                  {transactions.map((tx) => (
                    <tr key={tx.id} className="hover:bg-slate-50/80 dark:hover:bg-navy-800/30">
                      <td className="py-3 px-4 text-slate-500 dark:text-slate-400 whitespace-nowrap">
                        {new Date(tx.created_at).toLocaleString()}
                      </td>
                      <td className="py-3 px-4 font-mono font-bold text-slate-900 dark:text-white">
                        {tx.sku_code}
                      </td>
                      <td className="py-3 px-4">
                        <span
                          className={`px-2 py-0.5 rounded-full text-[10px] font-bold uppercase ${
                            tx.transaction_type === "order_deduction"
                              ? "bg-indigo-100 dark:bg-indigo-500/20 text-indigo-700 dark:text-indigo-300"
                              : "bg-emerald-100 dark:bg-emerald-500/20 text-emerald-700 dark:text-emerald-300"
                          }`}
                        >
                          {tx.transaction_type.replace("_", " ")}
                        </span>
                      </td>
                      <td className="py-3 px-4 text-slate-700 dark:text-slate-300">
                        {tx.order_id && (
                          <span className="font-mono font-semibold text-cyan-700 dark:text-cyan-neon mr-2">
                            {tx.order_id}
                          </span>
                        )}
                        <span className="text-[11px] text-slate-500">{tx.note}</span>
                      </td>
                      <td
                        className={`py-3 px-4 font-mono font-extrabold ${
                          tx.delta < 0
                            ? "text-rose-600 dark:text-rose-400"
                            : "text-emerald-600 dark:text-emerald-400"
                        }`}
                      >
                        {tx.delta > 0 ? `+${tx.delta}` : tx.delta}
                      </td>
                      <td className="py-3 px-4 font-mono font-bold text-slate-800 dark:text-slate-200">
                        {tx.balance_after}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* Set SKU Stock Modal */}
      {showAddModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-navy-950/75 backdrop-blur-sm">
          <form
            onSubmit={handleAddProduct}
            className="w-full max-w-lg rounded-2xl bg-white dark:bg-navy-900 border border-slate-200 dark:border-cyan-neon/30 p-6 shadow-2xl space-y-4"
          >
            <div className="flex items-center justify-between border-b border-slate-200 dark:border-navy-800 pb-3">
              <h3 className="text-base font-extrabold text-slate-900 dark:text-white">
                Set SKU Stock
              </h3>
              <button type="button" onClick={() => setShowAddModal(false)} className="text-slate-400 hover:text-white text-xl cursor-pointer">
                ×
              </button>
            </div>

            <div className="text-xs">
              <label className="font-bold text-slate-700 dark:text-slate-300 block mb-1">SKU *</label>
              {items.length > 0 ? (
                <select
                  required
                  value={newSkuCode}
                  onChange={(e) => setNewSkuCode(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-navy-950 border border-slate-300 dark:border-navy-700 font-mono uppercase text-slate-900 dark:text-white"
                >
                  <option value="" disabled>Select SKU...</option>
                  {items.map((skuItem) => (
                    <option key={skuItem.id} value={skuItem.sku_code}>
                      {skuItem.sku_code}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  required
                  value={newSkuCode}
                  onChange={(e) => setNewSkuCode(e.target.value)}
                  placeholder="e.g. BROWN"
                  className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-navy-950 border border-slate-300 dark:border-navy-700 font-mono uppercase"
                />
              )}
            </div>

            <div className="grid grid-cols-3 gap-3 text-xs">
              <div>
                <label className="font-bold text-slate-700 dark:text-slate-300 block mb-1">Initial Stock *</label>
                <input
                  type="number"
                  min={0}
                  required
                  value={newStockQty}
                  onChange={(e) => setNewStockQty(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-navy-950 border border-slate-300 dark:border-navy-700 font-mono font-bold"
                />
              </div>
              <div>
                <label className="font-bold text-slate-700 dark:text-slate-300 block mb-1">Low Stock Limit</label>
                <input
                  type="number"
                  min={0}
                  required
                  value={newThreshold}
                  onChange={(e) => setNewThreshold(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-navy-950 border border-slate-300 dark:border-navy-700 font-mono"
                />
              </div>
              <div>
                <label className="font-bold text-slate-700 dark:text-slate-300 block mb-1">Unit</label>
                <input
                  value={newUnit}
                  onChange={(e) => setNewUnit(e.target.value)}
                  placeholder="pcs"
                  className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-navy-950 border border-slate-300 dark:border-navy-700"
                />
              </div>
            </div>

            <div className="text-xs">
              <label className="font-bold text-slate-700 dark:text-slate-300 block mb-1">Warehouse Note (optional)</label>
              <input
                value={newNotes}
                onChange={(e) => setNewNotes(e.target.value)}
                placeholder="e.g. Rack A2 Opening Stock"
                className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-navy-950 border border-slate-300 dark:border-navy-700"
              />
            </div>

            <div className="flex justify-end space-x-2 pt-2 border-t border-slate-200 dark:border-navy-800">
              <button
                type="button"
                onClick={() => setShowAddModal(false)}
                className="px-4 py-2 rounded-xl bg-slate-100 dark:bg-navy-800 text-xs font-semibold cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={isSubmittingAdd}
                className="px-5 py-2 rounded-xl bg-cyan-500 hover:bg-cyan-600 text-white font-bold text-xs cursor-pointer disabled:opacity-50"
              >
                {isSubmittingAdd ? "Saving..." : "Save Stock"}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Update Stock Modal */}
      {editingItem && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-navy-950/75 backdrop-blur-sm">
          <form
            onSubmit={handleSaveEdit}
            className="w-full max-w-lg rounded-2xl bg-white dark:bg-navy-900 border border-slate-200 dark:border-cyan-neon/30 p-6 shadow-2xl space-y-4"
          >
            <div className="flex items-center justify-between border-b border-slate-200 dark:border-navy-800 pb-3">
              <div>
                <h3 className="text-base font-extrabold text-slate-900 dark:text-white">
                  Update Stock: <span className="font-mono text-cyan-600 dark:text-cyan-neon">{editingItem.sku_code}</span>
                </h3>
              </div>
              <button type="button" onClick={() => setEditingItem(null)} className="text-slate-400 hover:text-white text-xl cursor-pointer">
                ×
              </button>
            </div>

            {/* Mode Switcher: Add Stock vs Set Exact Stock */}
            <div className="grid grid-cols-2 gap-2 p-1 rounded-xl bg-slate-100 dark:bg-navy-950 border border-slate-200 dark:border-navy-800">
              <button
                type="button"
                onClick={() => setEditMode("add")}
                className={`py-2 px-3 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                  editMode === "add"
                    ? "bg-emerald-500 text-white shadow-sm"
                    : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white"
                }`}
              >
                + Add Stock
              </button>
              <button
                type="button"
                onClick={() => setEditMode("set")}
                className={`py-2 px-3 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                  editMode === "set"
                    ? "bg-cyan-500 text-white dark:text-navy-950 shadow-sm"
                    : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white"
                }`}
              >
                Set Exact Stock
              </button>
            </div>

            {editMode === "add" && (
              <div className="px-3.5 py-2.5 rounded-xl bg-emerald-50/70 dark:bg-emerald-950/30 border border-emerald-200 dark:border-emerald-500/30 flex items-center justify-between text-xs">
                <span className="text-slate-600 dark:text-slate-300">
                  Available: <strong className="font-mono text-slate-900 dark:text-white">{editingItem.stock_qty ?? 0} {editUnit || "pcs"}</strong>
                </span>
                <span className="font-mono font-bold text-emerald-700 dark:text-emerald-300">
                  New Total: {(editingItem.stock_qty ?? 0) + (Math.max(0, parseInt(editAddQty || "0", 10) || 0))} {editUnit || "pcs"}
                </span>
              </div>
            )}

            <div className="grid grid-cols-3 gap-3 text-xs">
              <div>
                {editMode === "add" ? (
                  <>
                    <label className="font-bold text-emerald-700 dark:text-emerald-300 block mb-1">
                      Add Quantity
                    </label>
                    <input
                      type="number"
                      min={0}
                      autoFocus
                      placeholder="e.g. 25"
                      value={editAddQty}
                      onChange={(e) => setEditAddQty(e.target.value)}
                      className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-navy-950 border border-emerald-400 dark:border-emerald-500/60 font-mono font-bold text-base focus:outline-none focus:ring-2 focus:ring-emerald-500/30"
                    />
                  </>
                ) : (
                  <>
                    <label className="font-bold text-slate-700 dark:text-slate-300 block mb-1">
                      Total Stock *
                    </label>
                    <input
                      type="number"
                      min={0}
                      required
                      autoFocus
                      value={editQty}
                      onChange={(e) => setEditQty(e.target.value)}
                      className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-navy-950 border border-slate-300 dark:border-navy-700 font-mono font-bold text-base"
                    />
                  </>
                )}
              </div>
              <div>
                <label className="font-bold text-slate-700 dark:text-slate-300 block mb-1">Low Alert At</label>
                <input
                  type="number"
                  min={0}
                  required
                  value={editThreshold}
                  onChange={(e) => setEditThreshold(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-navy-950 border border-slate-300 dark:border-navy-700 font-mono"
                />
              </div>
              <div>
                <label className="font-bold text-slate-700 dark:text-slate-300 block mb-1">Unit</label>
                <input
                  value={editUnit}
                  onChange={(e) => setEditUnit(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-navy-950 border border-slate-300 dark:border-navy-700"
                />
              </div>
            </div>

            <div className="text-xs">
              <label className="font-bold text-slate-700 dark:text-slate-300 block mb-1">Update Reason / Note</label>
              <input
                value={editNotes}
                onChange={(e) => setEditNotes(e.target.value)}
                placeholder="e.g. New factory batch received"
                className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-navy-950 border border-slate-300 dark:border-navy-700"
              />
            </div>

            <label className="flex items-center space-x-2 text-xs font-semibold text-slate-700 dark:text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={editTrackStock}
                onChange={(e) => setEditTrackStock(e.target.checked)}
                className="rounded border-slate-400"
              />
              <span>Track stock &amp; auto-deduct when orders for this SKU are cropped</span>
            </label>

            <div className="flex justify-end space-x-2 pt-2 border-t border-slate-200 dark:border-navy-800">
              <button
                type="button"
                onClick={() => setEditingItem(null)}
                className="px-4 py-2 rounded-xl bg-slate-100 dark:bg-navy-800 text-xs font-semibold cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={isSavingEdit}
                className="px-5 py-2 rounded-xl bg-cyan-500 hover:bg-cyan-600 text-white font-bold text-xs cursor-pointer disabled:opacity-50"
              >
                {isSavingEdit ? "Updating..." : "Save Stock Changes"}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
