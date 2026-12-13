import type { Metadata } from "next";
import CropLabelsPage from "@/components/CropLabelsPage";

const siteUrl = process.env.NEXT_PUBLIC_SITE_URL || "https://labelcropper.prayxis.in";

export const metadata: Metadata = {
  title: "Snapdeal Label Cropper Online — 4×6 Thermal Labels & GST Invoice Remover",
  description:
    "Free online Snapdeal shipping label cropper. Isolate Snapdeal side-by-side packslips into 4×6 thermal vector labels, remove GST invoices, extract Seller SKUs, and sort by Delhivery & Shadowfax.",
  keywords: [
    "Snapdeal label cropper",
    "Crop Snapdeal label online",
    "Snapdeal shipping label 4x6",
    "Snapdeal thermal printer label",
    "Snapdeal remove tax invoice",
    "Snapdeal packslip crop 4x6",
    "Snapdeal Delhivery label cropper",
  ],
  alternates: {
    canonical: "/snapdeal-label-cropper",
  },
  openGraph: {
    title: "Snapdeal Label Cropper Online — 4×6 Thermal Labels & Separate Invoices",
    description:
      "Separate customer GST invoices and crop Snapdeal shipping packslips to 4×6 thermal rolls with 100% vector barcode fidelity.",
    type: "website",
    url: "/snapdeal-label-cropper",
  },
  twitter: {
    card: "summary_large_image",
    title: "Snapdeal Label Cropper — Free 4×6 Thermal Roll Labels",
    description:
      "Fast online Snapdeal shipping label cropper for Delhivery, Shadowfax & Xpressbees dispatch.",
  },
};

export default function SnapdealLabelCropperPage() {
  const jsonLd = {
    "@context": "https://schema.org",
    "@graph": [
      {
        "@type": "SoftwareApplication",
        name: "Snapdeal Label Cropper Online by LabelCropper",
        url: `${siteUrl}/snapdeal-label-cropper`,
        applicationCategory: "BusinessApplication",
        operatingSystem: "Web Browser",
        offers: { "@type": "Offer", price: "0", priceCurrency: "INR" },
        description:
          "Crop Snapdeal combined A4 invoice-packslips to 4x6 direct thermal vector stickers, remove side GST tax invoices, and sort by Delhivery & Shadowfax.",
      },
      {
        "@type": "BreadcrumbList",
        itemListElement: [
          { "@type": "ListItem", position: 1, name: "Home", item: `${siteUrl}/` },
          { "@type": "ListItem", position: 2, name: "Snapdeal Label Cropper", item: `${siteUrl}/snapdeal-label-cropper` },
        ],
      },
    ],
  };

  return (
    <>
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd) }}
      />
      <CropLabelsPage
        platformName="Snapdeal"
        platformTitle="Snapdeal Shipping Label Cropper (4×6 Thermal)"
        platformSubtitle="Upload your Snapdeal invoice-packslip PDF to crop 4×6 thermal rolls, remove customer GST invoices, organize by delivery partner, and manage SKUs."
      />
    </>
  );
}
