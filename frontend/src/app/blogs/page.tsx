import type { Metadata } from "next";
import Link from "next/link";
import { Header } from "@/components/Header";
import { Footer } from "@/components/Footer";
import { getAllPublishedBlogs } from "@/lib/seo-blogs-api";
import { BlogDirectoryClient } from "@/components/BlogDirectoryClient";

export const revalidate = 60;

export const metadata: Metadata = {
  title: "E-Commerce Shipping & 4×6 Label Cropping Guides — LabelCropper Blog",
  description:
    "Step-by-step guides, thermal printer setup tutorials, barcode DPI troubleshooting, and SKU sorting strategies for Meesho, Flipkart & Snapdeal sellers.",
  alternates: {
    canonical: "/blogs",
  },
  openGraph: {
    title: "E-Commerce Shipping & 4×6 Label Cropping Guides | LabelCropper",
    description:
      "Master 4×6 thermal cropping, tax invoice stripping, Valmo/Ekart courier sorting, and warehouse picklists.",
    type: "website",
    url: "/blogs",
  },
};

export default async function BlogsPage() {
  const posts = await getAllPublishedBlogs();

  return (
    <div className="min-h-screen bg-slate-50 dark:bg-navy-900 text-slate-900 dark:text-white flex flex-col justify-between transition-colors duration-200">
      <Header />

      <main className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 py-12 space-y-10 w-full flex-1">
        <nav aria-label="Breadcrumb" className="flex items-center space-x-2 text-xs text-slate-500 dark:text-slate-400">
          <Link href="/" className="hover:text-cyan-600 dark:hover:text-cyan-neon">Home</Link>
          <span>/</span>
          <span className="text-slate-800 dark:text-slate-200">Blogs &amp; Guides</span>
        </nav>

        <div className="space-y-3 text-center max-w-2xl mx-auto">
          <div className="inline-flex items-center space-x-2 px-3 py-1 rounded-full bg-cyan-50 dark:bg-cyan-neon/10 border border-cyan-200 dark:border-cyan-neon/30 text-xs font-semibold text-cyan-600 dark:text-cyan-neon">
            <span>Seller Knowledge Base &amp; Guides</span>
          </div>
          <h1 className="text-3xl sm:text-5xl font-extrabold text-slate-900 dark:text-white tracking-tight">
            E-Commerce Fulfillment &amp; Labeling Guides
          </h1>
          <p className="text-sm sm:text-base text-slate-600 dark:text-slate-300 leading-relaxed">
            Master 4×6 thermal label cropping, tax invoice removal, multi-courier sorting, barcode DPI calibration, and fast SKU packing for Meesho, Flipkart &amp; Snapdeal sellers.
          </p>
        </div>

        <BlogDirectoryClient posts={posts} />
      </main>

      <Footer />
    </div>
  );
}
