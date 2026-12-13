"use client";

import React from "react";
import Link from "next/link";
import { Header } from "@/components/Header";
import { Footer } from "@/components/Footer";

interface UpcomingPlatformPageProps {
  platformName: string;
  description: string;
  plannedFeatures: string[];
}

export const UpcomingPlatformPage: React.FC<UpcomingPlatformPageProps> = ({
  platformName,
  description,
  plannedFeatures,
}) => {
  return (
    <div className="min-h-screen bg-slate-50 dark:bg-navy-900 text-slate-900 dark:text-white flex flex-col justify-between transition-colors duration-200">
      <Header />

      <main className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 py-14 sm:py-20 w-full space-y-12">
        {/* Upcoming Hero Card */}
        <section className="rounded-3xl bg-white dark:bg-[#0C182B] border border-slate-200 dark:border-navy-700/80 p-8 sm:p-12 shadow-xl text-center space-y-6">
          <div className="inline-flex items-center space-x-2 px-4 py-1.5 rounded-full bg-amber-100 dark:bg-amber-500/15 border border-amber-300 dark:border-amber-500/40 text-amber-800 dark:text-amber-300 text-xs font-extrabold uppercase tracking-wider">
            <span className="w-2 h-2 rounded-full bg-amber-500 animate-pulse" />
            <span>Upcoming • Coming Soon</span>
          </div>

          <h1 className="text-3xl sm:text-5xl font-black tracking-tight text-slate-900 dark:text-white leading-tight">
            {platformName} Shipping Label Cropper{" "}
            <span className="text-transparent bg-clip-text bg-gradient-to-r from-cyan-500 to-purple-brand">
              Coming Soon
            </span>
          </h1>

          <p className="text-sm sm:text-base text-slate-600 dark:text-slate-300 max-w-2xl mx-auto leading-relaxed">
            {description}
          </p>

          {/* Planned Capabilities */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-left max-w-2xl mx-auto pt-2">
            {plannedFeatures.map((feat) => (
              <div
                key={feat}
                className="flex items-center space-x-2.5 p-3 rounded-xl bg-slate-50 dark:bg-navy-900/80 border border-slate-200 dark:border-navy-700/60 text-xs sm:text-sm text-slate-700 dark:text-slate-200"
              >
                <span className="text-cyan-500 font-bold">✦</span>
                <span>{feat}</span>
              </div>
            ))}
          </div>

          <div className="pt-4 flex flex-wrap items-center justify-center gap-3">
            <Link
              href="/"
              className="px-6 py-3 rounded-xl bg-gradient-to-r from-cyan-neon to-purple-brand text-navy-950 font-bold text-sm shadow-glow hover:brightness-110 transition-all"
            >
              Use All-in-One Label Cropper →
            </Link>
            <Link
              href="/blogs"
              className="px-5 py-3 rounded-xl bg-slate-100 dark:bg-navy-800 hover:bg-slate-200 dark:hover:bg-navy-700 text-slate-800 dark:text-slate-200 border border-slate-200 dark:border-navy-700 text-sm font-semibold transition-colors"
            >
              Read Seller Guides
            </Link>
          </div>
        </section>

        {/* Live Active Marketplaces */}
        <section className="space-y-4">
          <div className="text-center space-y-1">
            <h2 className="text-lg sm:text-xl font-bold text-slate-900 dark:text-white">
              Live Dedicated Croppers Ready to Use Right Now
            </h2>
            <p className="text-xs sm:text-sm text-slate-500 dark:text-slate-400">
              100% Free 4×6 thermal cropping, tax invoice removal, SKU grouping, and courier sorting:
            </p>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <Link
              href="/meesho-label-cropper"
              className="p-5 rounded-2xl bg-white dark:bg-[#0C182B] border border-slate-200 dark:border-navy-700/80 hover:border-cyan-500 transition-all shadow-sm space-y-2 group"
            >
              <div className="flex items-center justify-between">
                <span className="text-sm font-extrabold text-slate-900 dark:text-white group-hover:text-cyan-500 transition-colors">
                  Meesho Cropper
                </span>
                <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-emerald-100 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-400">
                  Live
                </span>
              </div>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Valmo, Shadowfax, Delhivery &amp; Xpressbees sorting + 4×6 vector crop.
              </p>
            </Link>

            <Link
              href="/flipkart-label-cropper"
              className="p-5 rounded-2xl bg-white dark:bg-[#0C182B] border border-slate-200 dark:border-navy-700/80 hover:border-cyan-500 transition-all shadow-sm space-y-2 group"
            >
              <div className="flex items-center justify-between">
                <span className="text-sm font-extrabold text-slate-900 dark:text-white group-hover:text-cyan-500 transition-colors">
                  Flipkart Cropper
                </span>
                <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-emerald-100 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-400">
                  Live
                </span>
              </div>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Ekart Logistics 4×6 label cropping, GST invoice removal &amp; SKU picklists.
              </p>
            </Link>

            <Link
              href="/snapdeal-label-cropper"
              className="p-5 rounded-2xl bg-white dark:bg-[#0C182B] border border-slate-200 dark:border-navy-700/80 hover:border-cyan-500 transition-all shadow-sm space-y-2 group"
            >
              <div className="flex items-center justify-between">
                <span className="text-sm font-extrabold text-slate-900 dark:text-white group-hover:text-cyan-500 transition-colors">
                  Snapdeal Cropper
                </span>
                <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-emerald-100 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-400">
                  Live
                </span>
              </div>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Clean packslip cropping, COD/Prepaid SKU extraction &amp; courier sorting.
              </p>
            </Link>
          </div>
        </section>
      </main>

      <Footer />
    </div>
  );
};
