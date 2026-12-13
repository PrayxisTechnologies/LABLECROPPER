import type { Metadata } from "next";
import Link from "next/link";
import { Header } from "@/components/Header";
import { Footer } from "@/components/Footer";

export const metadata: Metadata = {
  title: "Shipping Label Cropping Software & Warehouse Fulfillment Features",
  description:
    "Explore LabelFlow's automated 4×6 thermal vector cropping, tax invoice removal, SKU & courier sorting (Valmo, Ekart, Delhivery, Shadowfax), duplicate order alerts, and CSV picklist generation.",
  alternates: {
    canonical: "/features",
  },
  openGraph: {
    title: "Shipping Label Cropping Software & Fulfillment Features | LabelCropper",
    description:
      "Vector 4×6 thermal label cropping, courier partner sorting, GST invoice stripping, and warehouse picklists for Indian e-commerce sellers.",
    type: "website",
    url: "/features",
  },
};

export default function FeaturesPage() {
  const features = [
    {
      title: "Smart Label Cropping & Layout Detection",
      description:
        "Automatically identifies Meesho, Flipkart, and Snapdeal split-page layouts. Safely extracts the shipping label and isolates customer tax invoices without clipping barcodes, QR codes, or recipient addresses.",
      tag: "Rule-Based Safety",
      href: "/remove-tax-invoice-from-shipping-label",
      cta: "Explore Invoice Removal →",
    },
    {
      title: "Deterministic Courier Partner Sorting",
      description:
        "Detects logistics partners—including Valmo, Ekart, Delhivery, Shadowfax, Xpressbees, Ecom Express, Blue Dart, and DTDC—and groups print batches by carrier and SKU for fast warehouse handoffs.",
      tag: "Deterministic Carrier Engine",
      href: "/sku-courier-label-sorter",
      cta: "Explore SKU & Courier Sorter →",
    },
    {
      title: "Warehouse SKU Picklist Compilation",
      description:
        "Aggregates order line items across all processed labels to generate a consolidated warehouse picklist CSV. Distinguishes net item quantities from parcel counts so packing teams pick once.",
      tag: "CSV Export",
      href: "/warehouse-picklist-generator",
      cta: "Explore Picklist Generator →",
    },
    {
      title: "Exact 4 × 6 Inch Direct Thermal Formatting",
      description:
        "Outputs strict 288 × 432 pt thermal vector pages using PyMuPDF vector rendering. Preserves aspect ratio, prevents squishing or distortion, and keeps barcodes sharp at 300+ DPI.",
      tag: "Vector Fidelity",
      href: "/4x6-thermal-label-generator",
      cta: "Explore 4×6 Thermal Generator →",
    },
    {
      title: "Multi-Process Bulk PDF Engine & Duplicate Guard",
      description:
        "Processes large 500-file / 1000-label batches rapidly using chunked multi-process PDF workers and detects previously printed AWB/Order IDs to prevent double shipping.",
      tag: "Zero Data Loss",
      href: "/meesho-label-cropper",
      cta: "Try Meesho Bulk Cropper →",
    },
    {
      title: "Live In-Browser Preview & Direct Printing",
      description:
        "Review your cropped 4×6 thermal pages, click any SKU to jump straight to that label in the PDF preview, and trigger direct thermal printing with zero manual steps.",
      tag: "Instant Feedback",
      href: "/",
      cta: "Launch Cropper →",
    },
  ];

  const jsonLd = {
    "@context": "https://schema.org",
    "@type": "BreadcrumbList",
    itemListElement: [
      { "@type": "ListItem", position: 1, name: "Home", item: "https://labelcropper.prayxis.in/" },
      { "@type": "ListItem", position: 2, name: "Features", item: "https://labelcropper.prayxis.in/features" },
    ],
  };

  return (
    <div className="min-h-screen bg-slate-50 dark:bg-navy-900 text-slate-900 dark:text-white flex flex-col justify-between transition-colors duration-200">
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd) }}
      />
      <Header />

      <main className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 py-10 space-y-8 w-full">
        <nav aria-label="Breadcrumb" className="flex items-center space-x-2 text-xs text-slate-500 dark:text-slate-400">
          <Link href="/" className="hover:text-cyan-600 dark:hover:text-cyan-neon">Home</Link>
          <span>/</span>
          <span className="text-slate-800 dark:text-slate-200">Features</span>
        </nav>

        <div className="space-y-2 text-center max-w-2xl mx-auto">
          <div className="inline-flex items-center space-x-2 px-3 py-1 rounded-full bg-cyan-50 dark:bg-cyan-neon/10 border border-cyan-200 dark:border-cyan-neon/30 text-xs font-semibold text-cyan-600 dark:text-cyan-neon">
            <span>Shipping Label Processing Software</span>
          </div>
          <h1 className="text-3xl sm:text-4xl font-extrabold text-slate-900 dark:text-white">
            Built for High-Volume E-Commerce Sellers
          </h1>
          <p className="text-sm text-slate-600 dark:text-slate-300 leading-relaxed">
            Every feature in LabelFlow is engineered to eliminate dispatch friction, reduce thermal paper waste, and prevent warehouse sorting mistakes across Meesho, Flipkart, and Snapdeal.
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6 pt-4">
          {features.map((item, idx) => (
            <div
              key={idx}
              className="p-6 rounded-2xl bg-white dark:bg-navy-850/80 border border-slate-200 dark:border-navy-700/80 hover:border-cyan-500/50 dark:hover:border-cyan-neon/40 transition-all flex flex-col justify-between space-y-4 shadow-sm dark:shadow-card"
            >
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <span className="text-[10px] font-semibold uppercase tracking-wider px-2.5 py-0.5 rounded-full bg-cyan-50 dark:bg-cyan-neon/10 text-cyan-700 dark:text-cyan-neon border border-cyan-200 dark:border-cyan-neon/30">
                    {item.tag}
                  </span>
                </div>
                <h2 className="text-base font-bold text-slate-900 dark:text-white leading-snug">
                  {item.title}
                </h2>
                <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed">
                  {item.description}
                </p>
              </div>
              <Link
                href={item.href}
                className="text-xs font-bold text-cyan-600 dark:text-cyan-neon hover:underline pt-2 inline-block"
              >
                {item.cta}
              </Link>
            </div>
          ))}
        </div>

        <div className="p-8 rounded-2xl bg-gradient-to-r from-slate-100 via-white to-slate-100 dark:from-navy-850 dark:via-navy-800 dark:to-navy-850 border border-slate-300 dark:border-cyan-neon/30 text-center space-y-4 shadow-sm dark:shadow-glow">
          <h2 className="text-xl sm:text-2xl font-bold text-slate-900 dark:text-white">
            Ready to generate your 4×6 thermal labels?
          </h2>
          <p className="text-xs sm:text-sm text-slate-600 dark:text-slate-300 max-w-lg mx-auto">
            Upload your shipping batch now. Zero sign-up required, instant one-click generation.
          </p>
          <div className="pt-2 flex flex-wrap justify-center gap-3">
            <Link
              href="/meesho-label-cropper"
              className="inline-flex px-6 py-3 rounded-xl bg-gradient-to-r from-cyan-neon to-purple-brand text-navy-950 font-bold text-sm shadow-glow hover:brightness-110 active:scale-95 transition-all"
            >
              Meesho Label Cropper
            </Link>
            <Link
              href="/flipkart-label-cropper"
              className="inline-flex px-6 py-3 rounded-xl bg-white dark:bg-navy-900 border border-slate-300 dark:border-navy-700 text-slate-900 dark:text-white font-bold text-sm hover:border-cyan-500 transition-all"
            >
              Flipkart Label Cropper
            </Link>
          </div>
        </div>
      </main>

      <Footer />
    </div>
  );
}
