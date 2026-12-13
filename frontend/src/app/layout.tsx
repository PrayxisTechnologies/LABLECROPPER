import type { Metadata } from "next";
import Script from "next/script";
import "./globals.css";
import { AuthProvider } from "@/lib/auth-context";
import { ThemeProvider } from "@/lib/theme-context";

const siteUrl = process.env.NEXT_PUBLIC_SITE_URL || "https://labelcropper.prayxis.in";
const gaMeasurementId = process.env.NEXT_PUBLIC_GA_MEASUREMENT_ID;
const gscVerificationToken = process.env.NEXT_PUBLIC_GSC_VERIFICATION;

export const metadata: Metadata = {
  metadataBase: new URL(siteUrl),
  title: {
    default: "Free Shipping Label Cropper for Meesho, Flipkart & Snapdeal (4×6 Thermal) | LabelCropper",
    template: "%s | LabelCropper by Prayxis",
  },
  description:
    "India's #1 free online 4×6 shipping label cropper for Meesho, Flipkart & Snapdeal sellers. 1-click crop A4 PDFs to 4×6 thermal labels, remove tax invoices, sort by SKU & courier (Valmo, Ekart, Delhivery, Shadowfax), and print crisp barcodes.",
  keywords: [
    "Shipping label cropper",
    "Meesho label cropper",
    "Flipkart label cropper",
    "Snapdeal label cropper",
    "Free label cropper 4x6",
    "Meesho shipping label crop 4x6",
    "Crop Meesho label online free",
    "Flipkart shipping label crop online",
    "Snapdeal shipping label 4x6",
    "Ekart label cropper",
    "Thermal label generator",
    "Remove tax invoice Meesho",
    "Valmo courier label sorter",
    "Shadowfax Meesho label",
    "Delhivery label cropper",
    "SKU picklist generator",
    "Thermal 4x6 PDF crop",
  ],
  authors: [{ name: "Prayxis Technologies" }],
  creator: "Prayxis",
  publisher: "Prayxis Technologies",
  robots: {
    index: true,
    follow: true,
    googleBot: {
      index: true,
      follow: true,
      "max-video-preview": -1,
      "max-image-preview": "large",
      "max-snippet": -1,
    },
  },
  openGraph: {
    type: "website",
    locale: "en_IN",
    url: siteUrl,
    title: "Free Shipping Label Cropper for Meesho, Flipkart & Snapdeal (4×6 Thermal) | LabelCropper",
    description:
      "Instant 1-click vector 4×6 shipping label cropping for Meesho, Flipkart & Snapdeal. Remove tax invoices, sort by Valmo/Ekart/Delhivery/Shadowfax, and generate SKU picklists.",
    siteName: "LabelCropper",
  },
  twitter: {
    card: "summary_large_image",
    title: "Free Shipping Label Cropper — Meesho, Flipkart & Snapdeal (4×6 Thermal)",
    description:
      "Crop Meesho, Flipkart & Snapdeal PDFs to 4×6 thermal labels, remove tax invoices, and group by SKU & courier instantly.",
  },
  alternates: {
    canonical: siteUrl,
  },
  ...(gscVerificationToken
    ? {
        verification: {
          google: gscVerificationToken,
        },
      }
    : {}),
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const jsonLd = {
    "@context": "https://schema.org",
    "@graph": [
      {
        "@type": "WebSite",
        name: "LabelCropper (LabelFlow)",
        alternateName: ["LabelFlow", "LabelCropper by Prayxis"],
        url: siteUrl,
      },
      {
        "@type": "SoftwareApplication",
        name: "LabelCropper",
        alternateName: "LabelFlow",
        url: siteUrl,
        applicationCategory: "BusinessApplication",
        operatingSystem: "Web Browser, Windows, macOS, Android, iOS",
        offers: {
          "@type": "Offer",
          price: "0",
          priceCurrency: "INR",
        },
        description:
          "High-speed online 4x6 shipping label cropper and SKU sorter for Meesho, Flipkart, and Snapdeal sellers. Automatically crops A4 PDFs to 4x6 thermal printer format, removes tax invoices, and groups labels by SKU and delivery partner (Valmo, Ekart, Delhivery, Shadowfax).",
        featureList: [
          "1-Click 4x6 Thermal Label Cropping",
          "Automated Tax Invoice Removal",
          "Courier Sorting (Valmo, Shadowfax, Xpressbees, Ekart, Delhivery)",
          "Main SKU Grouping & Disambiguation",
          "Warehouse Picklist CSV Generation",
          "In-Browser PDF Viewer & Direct Printing",
        ],
      },
      {
        "@type": "Organization",
        name: "Prayxis Technologies",
        url: siteUrl,
        logo: `${siteUrl}/favicon.ico`,
        contactPoint: {
          "@type": "ContactPoint",
          email: "info@prayxis.in",
          contactType: "customer support",
          areaServed: "IN",
          availableLanguage: ["English", "Hindi"],
        },
      },
    ],
  };

  const themeScript = `
    (function() {
      try {
        var stored = localStorage.getItem('theme');
        var prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
        if (stored === 'dark' || (!stored && prefersDark)) {
          document.documentElement.classList.add('dark');
          document.documentElement.classList.remove('light');
        } else {
          document.documentElement.classList.remove('dark');
          document.documentElement.classList.add('light');
        }
      } catch (e) {
        document.documentElement.classList.add('dark');
      }
    })();
  `;

  return (
    <html lang="en" suppressHydrationWarning className="dark">
      <head>
        <script
          dangerouslySetInnerHTML={{ __html: themeScript }}
        />
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd) }}
        />
      </head>
      <body className="min-h-screen selection:bg-cyan-neon selection:text-navy-950 antialiased bg-slate-50 dark:bg-navy-900 text-slate-900 dark:text-white transition-colors duration-200">
        {gaMeasurementId && (
          <>
            <Script
              src={`https://www.googletagmanager.com/gtag/js?id=${gaMeasurementId}`}
              strategy="afterInteractive"
            />
            <Script id="labelflow-ga4-init" strategy="afterInteractive">
              {`window.dataLayer = window.dataLayer || []; function gtag(){dataLayer.push(arguments);} gtag('js', new Date()); gtag('config', '${gaMeasurementId}', { anonymize_ip: true });`}
            </Script>
          </>
        )}
        <ThemeProvider>
          <AuthProvider>{children}</AuthProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}
