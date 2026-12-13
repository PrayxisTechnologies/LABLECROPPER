import type { Metadata } from "next";
import CropLabelsPage from "@/components/CropLabelsPage";

const siteUrl = process.env.NEXT_PUBLIC_SITE_URL || "https://labelcropper.prayxis.in";

export const metadata: Metadata = {
  title: "Flipkart Label Cropper Online — 4×6 Thermal Labels & Ekart Barcode Protection",
  description:
    "Free online Flipkart label cropper & Shopsy PDF converter. Crop Flipkart Seller Hub manifests to 4×6 thermal stickers, remove GST invoices cleanly, protect Ekart routing barcodes, and sort by SKU & courier.",
  keywords: [
    "Flipkart label cropper",
    "Crop Flipkart label online",
    "Flipkart shipping label 4x6",
    "Ekart label cropper",
    "Shopsy label cropper",
    "Flipkart thermal printer label",
    "Flipkart remove tax invoice",
    "Ekart logistics label crop 4x6",
  ],
  alternates: {
    canonical: "/flipkart-label-cropper",
  },
  openGraph: {
    title: "Flipkart Label Cropper Online — 4×6 Thermal Labels & Ekart Barcodes",
    description:
      "Separate customer GST invoices and crop Flipkart & Shopsy labels to 4×6 thermal rolls with 100% Ekart barcode scannability.",
    type: "website",
    url: "/flipkart-label-cropper",
  },
  twitter: {
    card: "summary_large_image",
    title: "Flipkart Label Cropper — Free 4×6 Thermal Roll Labels",
    description:
      "Fast online Flipkart shipping label cropper for Ekart, Delhivery & Shadowfax dispatch.",
  },
};

export default function FlipkartLabelCropperPage() {
  const jsonLd = {
    "@context": "https://schema.org",
    "@graph": [
      {
        "@type": "SoftwareApplication",
        name: "Flipkart Label Cropper Online by LabelCropper",
        url: `${siteUrl}/flipkart-label-cropper`,
        applicationCategory: "BusinessApplication",
        operatingSystem: "Web Browser",
        offers: { "@type": "Offer", price: "0", priceCurrency: "INR" },
        description:
          "Crop Flipkart Seller Hub and Shopsy A4 PDFs to 4x6 direct thermal vector stickers, remove GST tax invoices, protect Ekart barcodes, and generate SKU picklists.",
      },
      {
        "@type": "HowTo",
        name: "How to Crop Flipkart Shipping Labels Online (4x6 Ekart)",
        step: [
          {
            "@type": "HowToStep",
            position: 1,
            name: "Download Flipkart Seller Hub Manifest",
            text: "Download your pending dispatch labels PDF from Flipkart Seller Hub or Shopsy.",
          },
          {
            "@type": "HowToStep",
            position: 2,
            name: "Auto-Crop & Strip GST Invoice",
            text: "Drop the PDF into LabelCropper to preserve Ekart conveyor quiet zones and strip the bottom GST invoice.",
          },
          {
            "@type": "HowToStep",
            position: 3,
            name: "Sort & Print 4x6 Thermal Stickers",
            text: "Organize labels by SKU and courier (Ekart, Shadowfax, Delhivery) and print directly onto 4x6 thermal rolls.",
          },
        ],
      },
      {
        "@type": "BreadcrumbList",
        itemListElement: [
          { "@type": "ListItem", position: 1, name: "Home", item: `${siteUrl}/` },
          { "@type": "ListItem", position: 2, name: "Flipkart Label Cropper", item: `${siteUrl}/flipkart-label-cropper` },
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
        platformName="Flipkart"
        platformTitle="Flipkart Shipping Label Cropper (4×6 Thermal)"
        platformSubtitle="Upload your Flipkart or Shopsy label PDF to crop 4×6 thermal rolls, protect Ekart barcodes, remove invoices, and sort by SKU & courier."
      />
    </>
  );
}
