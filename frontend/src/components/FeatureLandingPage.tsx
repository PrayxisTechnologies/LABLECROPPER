import React from "react";
import Link from "next/link";
import { Header } from "@/components/Header";
import { Footer } from "@/components/Footer";

export interface FeatureStep {
  title: string;
  description: string;
}

export interface FeatureCard {
  title: string;
  description: string;
}

export interface FeatureFAQ {
  question: string;
  answer: string;
}

export interface FeatureGuideLink {
  title: string;
  href: string;
}

export interface FeatureLandingProps {
  badge: string;
  h1: string;
  subtitle: string;
  canonicalPath: string;
  primaryCtaLabel: string;
  primaryCtaHref: string;
  stepsTitle: string;
  steps: FeatureStep[];
  benefitsTitle: string;
  benefits: FeatureCard[];
  faqs: FeatureFAQ[];
  relatedGuides: FeatureGuideLink[];
}

export function FeatureLandingPage({
  badge,
  h1,
  subtitle,
  canonicalPath,
  primaryCtaLabel,
  primaryCtaHref,
  stepsTitle,
  steps,
  benefitsTitle,
  benefits,
  faqs,
  relatedGuides,
}: FeatureLandingProps) {
  const siteUrl = process.env.NEXT_PUBLIC_SITE_URL || "https://labelcropper.prayxis.in";
  const pageUrl = `${siteUrl}${canonicalPath}`;

  const jsonLd = {
    "@context": "https://schema.org",
    "@graph": [
      {
        "@type": "SoftwareApplication",
        name: h1,
        url: pageUrl,
        applicationCategory: "BusinessApplication",
        operatingSystem: "Web Browser",
        offers: { "@type": "Offer", price: "0", priceCurrency: "INR" },
        description: subtitle,
      },
      {
        "@type": "HowTo",
        name: stepsTitle,
        step: steps.map((s, idx) => ({
          "@type": "HowToStep",
          position: idx + 1,
          name: s.title,
          text: s.description,
        })),
      },
      {
        "@type": "BreadcrumbList",
        itemListElement: [
          { "@type": "ListItem", position: 1, name: "Home", item: `${siteUrl}/` },
          { "@type": "ListItem", position: 2, name: "Features", item: `${siteUrl}/features` },
          { "@type": "ListItem", position: 3, name: badge, item: pageUrl },
        ],
      },
      {
        "@type": "FAQPage",
        mainEntity: faqs.map((f) => ({
          "@type": "Question",
          name: f.question,
          acceptedAnswer: { "@type": "Answer", text: f.answer },
        })),
      },
    ],
  };

  return (
    <div className="min-h-screen bg-slate-50 dark:bg-navy-900 text-slate-900 dark:text-white flex flex-col justify-between transition-colors duration-200">
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd) }}
      />
      <Header />

      <main className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 py-10 space-y-14 w-full flex-1">
        <nav aria-label="Breadcrumb" className="flex items-center space-x-2 text-xs text-slate-500 dark:text-slate-400">
          <Link href="/" className="hover:text-cyan-600 dark:hover:text-cyan-neon">Home</Link>
          <span>/</span>
          <Link href="/features" className="hover:text-cyan-600 dark:hover:text-cyan-neon">Features</Link>
          <span>/</span>
          <span className="text-slate-800 dark:text-slate-200">{badge}</span>
        </nav>

        {/* Hero */}
        <section className="space-y-5 text-center max-w-3xl mx-auto">
          <div className="inline-flex items-center space-x-2 px-3.5 py-1 rounded-full bg-cyan-50 dark:bg-cyan-neon/10 border border-cyan-200 dark:border-cyan-neon/30 text-xs font-bold text-cyan-700 dark:text-cyan-neon">
            <span>{badge}</span>
          </div>
          <h1 className="text-3xl sm:text-5xl font-black text-slate-900 dark:text-white tracking-tight leading-tight">
            {h1}
          </h1>
          <p className="text-sm sm:text-base text-slate-600 dark:text-slate-300 leading-relaxed">
            {subtitle}
          </p>
          <div className="pt-2 flex flex-wrap justify-center gap-3">
            <Link
              href={primaryCtaHref}
              className="px-6 py-3 rounded-xl bg-gradient-to-r from-cyan-neon to-purple-brand text-navy-950 font-extrabold text-sm shadow-glow hover:brightness-110 transition-all"
            >
              {primaryCtaLabel}
            </Link>
            <Link
              href="/meesho-label-cropper"
              className="px-5 py-3 rounded-xl bg-white dark:bg-navy-850 border border-slate-300 dark:border-navy-700 text-slate-900 dark:text-white font-semibold text-sm hover:border-cyan-500 transition-colors"
            >
              Meesho Cropper
            </Link>
            <Link
              href="/flipkart-label-cropper"
              className="px-5 py-3 rounded-xl bg-white dark:bg-navy-850 border border-slate-300 dark:border-navy-700 text-slate-900 dark:text-white font-semibold text-sm hover:border-cyan-500 transition-colors"
            >
              Flipkart Cropper
            </Link>
          </div>
        </section>

        {/* Step-by-Step Workflow */}
        <section className="space-y-6">
          <h2 className="text-2xl font-extrabold text-slate-900 dark:text-white text-center">
            {stepsTitle}
          </h2>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
            {steps.map((step, idx) => (
              <div
                key={idx}
                className="p-5 rounded-2xl bg-white dark:bg-navy-850/70 border border-slate-200 dark:border-navy-700/70 shadow-sm space-y-2"
              >
                <span className="inline-flex items-center justify-center w-7 h-7 rounded-lg bg-cyan-500/15 text-cyan-700 dark:text-cyan-neon font-black text-xs border border-cyan-400/30">
                  {idx + 1}
                </span>
                <h3 className="text-base font-bold text-slate-900 dark:text-white">
                  {step.title}
                </h3>
                <p className="text-xs sm:text-sm text-slate-600 dark:text-slate-300 leading-relaxed">
                  {step.description}
                </p>
              </div>
            ))}
          </div>
        </section>

        {/* Key Capabilities */}
        <section className="space-y-6">
          <h2 className="text-2xl font-extrabold text-slate-900 dark:text-white text-center">
            {benefitsTitle}
          </h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-5">
            {benefits.map((card, idx) => (
              <div
                key={idx}
                className="p-6 rounded-2xl bg-white dark:bg-navy-850/70 border border-slate-200 dark:border-navy-700/70 shadow-sm space-y-2"
              >
                <h3 className="text-base font-bold text-slate-900 dark:text-white">
                  {card.title}
                </h3>
                <p className="text-xs sm:text-sm text-slate-600 dark:text-slate-300 leading-relaxed">
                  {card.description}
                </p>
              </div>
            ))}
          </div>
        </section>

        {/* FAQs */}
        <section className="space-y-5 max-w-4xl mx-auto">
          <h2 className="text-2xl font-extrabold text-slate-900 dark:text-white text-center">
            Frequently Asked Questions
          </h2>
          <div className="space-y-3">
            {faqs.map((faq, idx) => (
              <div
                key={idx}
                className="p-5 rounded-2xl bg-white dark:bg-navy-850/70 border border-slate-200 dark:border-navy-700/70 space-y-1.5"
              >
                <h3 className="text-sm sm:text-base font-bold text-slate-900 dark:text-white">
                  {faq.question}
                </h3>
                <p className="text-xs sm:text-sm text-slate-600 dark:text-slate-300 leading-relaxed">
                  {faq.answer}
                </p>
              </div>
            ))}
          </div>
        </section>

        {/* Related Guides */}
        <section className="p-6 sm:p-8 rounded-2xl bg-gradient-to-tr from-cyan-950/15 via-purple-950/15 to-navy-900/40 border border-slate-200 dark:border-navy-700/70 space-y-4">
          <h2 className="text-lg font-bold text-slate-900 dark:text-white">
            Related Seller Tools &amp; Step-by-Step Guides
          </h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs sm:text-sm">
            {relatedGuides.map((g, idx) => (
              <Link
                key={idx}
                href={g.href}
                className="p-3.5 rounded-xl bg-white/80 dark:bg-navy-850/80 border border-slate-200 dark:border-navy-700 hover:border-cyan-500 transition-all font-medium flex items-center justify-between"
              >
                <span>{g.title}</span>
                <span className="text-cyan-500">→</span>
              </Link>
            ))}
          </div>
        </section>
      </main>

      <Footer />
    </div>
  );
}
