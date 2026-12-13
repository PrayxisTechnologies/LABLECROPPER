"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Header } from "@/components/Header";
import { getApiBaseUrl } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

const ADMIN_EMAILS = new Set([
  "prayxistechnologies@gmail.com",
  "info@prayxis.in",
  "prashantnandera@gmail.com",
]);

export function DashboardShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, loading, isAuthenticated, refreshUser } = useAuth();
  const [dbFallbackNotice, setDbFallbackNotice] = useState<{
    error: string | null;
  } | null>(null);
  const [reconnectingDb, setReconnectingDb] = useState(false);

  useEffect(() => {
    if (!loading && !isAuthenticated) {
      router.push("/login");
    }
  }, [loading, isAuthenticated, router]);

  useEffect(() => {
    if (!isAuthenticated) return;
    let cancelled = false;
    const checkDbStatus = async () => {
      try {
        const res = await fetch(`${getApiBaseUrl()}/health`, { cache: "no-store" });
        if (!res.ok) return;
        const data = await res.json();
        if (!cancelled) {
          if (data.database_connected === false) {
            setDbFallbackNotice({ error: data.database_error || null });
          } else {
            setDbFallbackNotice(null);
          }
        }
      } catch {
        // Ignore transient network errors
      }
    };
    checkDbStatus();
    return () => {
      cancelled = true;
    };
  }, [isAuthenticated]);

  const handleReconnectAtlas = async () => {
    setReconnectingDb(true);
    try {
      const res = await fetch(`${getApiBaseUrl()}/health/reconnect-db`, {
        method: "POST",
        cache: "no-store",
      });
      if (res.ok) {
        const data = await res.json();
        if (data.database_connected) {
          setDbFallbackNotice(null);
          await refreshUser();
          window.location.reload();
          return;
        }
        setDbFallbackNotice({ error: data.database_error || "Connection still failed." });
      }
    } catch {
      // Keep notice visible
    } finally {
      setReconnectingDb(false);
    }
  };

  if (loading) {
    return (
      <div className="min-h-screen flex flex-col bg-slate-50 dark:bg-navy-950 text-slate-900 dark:text-white transition-colors duration-200">
        <Header />
        <div className="flex-1 flex items-center justify-center">
          <div className="flex flex-col items-center space-y-3">
            <div className="w-8 h-8 border-2 border-cyan-neon border-t-transparent rounded-full animate-spin" />
            <p className="text-xs text-slate-500 dark:text-slate-400">Loading your seller dashboard...</p>
          </div>
        </div>
      </div>
    );
  }

  if (!isAuthenticated || !user) {
    return null;
  }

  const isAdmin = Boolean(
    (user as { is_admin?: boolean }).is_admin ||
      (user.email && ADMIN_EMAILS.has(user.email.trim().toLowerCase()))
  );

  const tabs = [
    { label: "Overview", href: "/dashboard" },
    { label: "Personal SKUs", href: "/dashboard/skus" },
    { label: "Stock Management", href: "/dashboard/stock" },
    { label: "Master Sheet", href: "/dashboard/master-sheet" },
    { label: "Processing History", href: "/dashboard/history" },
    { label: "Settings", href: "/dashboard/settings" },
    ...(isAdmin ? [{ label: "SEO & Blogs", href: "/dashboard/seo" }] : []),
  ];

  return (
    <div className="min-h-screen flex flex-col bg-slate-50 dark:bg-navy-950 text-slate-900 dark:text-white transition-colors duration-200">
      <Header />

      {/* Dashboard Sub-Header / Navigation Tabs */}
      <div className="border-b border-slate-200 dark:border-navy-800 bg-white/80 dark:bg-navy-900/60 backdrop-blur-sm px-4 sm:px-8 py-3 transition-colors">
        <div className="max-w-7xl mx-auto flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
          <div className="flex items-center space-x-3">
            {user.google_picture ? (
              <img
                src={user.google_picture}
                alt={user.name || "User Avatar"}
                className="w-9 h-9 rounded-xl object-cover border border-cyan-neon/30"
              />
            ) : (
              <div className="w-9 h-9 rounded-xl bg-gradient-to-tr from-cyan-neon/20 to-purple-brand/20 border border-cyan-neon/30 flex items-center justify-center text-cyan-600 dark:text-cyan-neon font-bold text-sm">
                {(user.name || user.email)[0].toUpperCase()}
              </div>
            )}
            <div>
              <div className="flex items-center space-x-2">
                <h2 className="text-sm font-bold text-slate-900 dark:text-white leading-tight">
                  {user.name || "Seller Dashboard"}
                </h2>
              </div>
              <p className="text-[11px] text-slate-500 dark:text-slate-400">{user.email}</p>
            </div>
          </div>

          <div className="flex items-center space-x-1.5 overflow-x-auto pb-1 sm:pb-0">
            {tabs.map((tab) => {
              const active =
                tab.href === "/dashboard"
                  ? pathname === "/dashboard"
                  : pathname.startsWith(tab.href);
              return (
                <Link
                  key={tab.href}
                  href={tab.href}
                  className={`text-xs font-semibold px-3 py-1.5 rounded-lg transition-all whitespace-nowrap ${
                    active
                      ? "bg-cyan-50 dark:bg-cyan-neon/15 text-cyan-600 dark:text-cyan-neon border border-cyan-300 dark:border-cyan-neon/30 shadow-[0_0_12px_rgba(0,209,255,0.1)]"
                      : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white hover:bg-slate-100 dark:hover:bg-navy-800"
                  }`}
                >
                  {tab.label}
                </Link>
              );
            })}
          </div>
        </div>
      </div>

      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-8 py-6">
        {dbFallbackNotice && (
          <div className="mb-4 rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-3 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
            <div className="text-xs text-amber-800 dark:text-amber-200 space-y-1">
              <div className="font-semibold text-amber-700 dark:text-amber-300">
                Local Fallback DB Active (MongoDB Atlas Disconnected)
              </div>
              <p className="text-amber-900/80 dark:text-amber-100/80">
                Abhi localhost cloud MongoDB Atlas se connect nahi ho paya, isliye local fallback file (&apos;1 Total: GREEN&apos;, bina Google logo) dikh raha hai.
                {dbFallbackNotice.error ? ` Error: ${dbFallbackNotice.error}` : ""}
              </p>
            </div>
            <button
              type="button"
              onClick={handleReconnectAtlas}
              disabled={reconnectingDb}
              className="shrink-0 px-3 py-1.5 rounded-lg bg-amber-400 hover:bg-amber-300 text-slate-950 font-semibold text-xs disabled:opacity-60 cursor-pointer"
            >
              {reconnectingDb ? "Connecting Atlas..." : "Retry Atlas Connection"}
            </button>
          </div>
        )}
        {children}
      </main>
    </div>
  );
}
