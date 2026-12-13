import type { Metadata } from "next";
import CropLabelsPage from "@/components/CropLabelsPage";

const siteUrl = process.env.NEXT_PUBLIC_SITE_URL || "https://labelcropper.prayxis.in";

export const metadata: Metadata = {
  title: "Meesho Label Cropper Online — 1-Click 4×6 Thermal Label Crop & Sorter (Free)",
  description:
    "Free online Meesho label cropper for 4×6 thermal printers. Automatically remove tax invoices, crop A4 Meesho PDFs to 100×150 mm vector labels, sort by Valmo, Shadowfax & Delhivery, and generate SKU picklists.",
  keywords: [
    "Meesho label cropper",
    "Meesho label crop online",
    "Meesho shipping label crop 4x6",
    "Free Meesho label cropper",
    "Crop Meesho label online free",
    "Meesho thermal printer label",
    "Remove tax invoice Meesho",
    "Valmo courier label sorter",
    "Shadowfax Meesho label",
    "Meesho label crop kaise kare",
  ],
  alternates: {
    canonical: "/meesho-label-cropper",
  },
  openGraph: {
    title: "Meesho Label Cropper Online — 1-Click 4×6 Thermal Roll Labels",
    description:
      "Free 1-click vector cropping for Meesho shipping labels. Separate tax invoices, sort by Valmo/Shadowfax/Delhivery, and print crisp 4×6 thermal labels.",
    type: "website",
    url: "/meesho-label-cropper",
  },
  twitter: {
    card: "summary_large_image",
    title: "Meesho Label Cropper Online — Free 4×6 Thermal Labels",
    description:
      "Instant 1-click Meesho shipping label crop, invoice removal, and Valmo/Shadowfax courier sorting.",
  },
};

export default function MeeshoLabelCropperPage() {
  const jsonLd = {
    "@context": "https://schema.org",
    "@graph": [
      {
        "@type": "SoftwareApplication",
        name: "Meesho Label Cropper Online by LabelCropper",
        url: `${siteUrl}/meesho-label-cropper`,
        applicationCategory: "BusinessApplication",
        operatingSystem: "Web Browser",
        offers: { "@type": "Offer", price: "0", priceCurrency: "INR" },
        description:
          "Crop Meesho Supplier Panel A4 PDFs into 4x6 thermal roll labels, strip tax invoices automatically, and sort by Valmo, Shadowfax, Delhivery & SKU.",
      },
      {
        "@type": "HowTo",
        name: "How to Crop Meesho Shipping Labels Online (4x6 Thermal)",
        step: [
          {
            "@type": "HowToStep",
            position: 1,
            name: "Download Meesho Label PDF",
            text: "Open Meesho Supplier Panel > Orders > Ready to Ship and download your shipping label PDF batch.",
          },
          {
            "@type": "HowToStep",
            position: 2,
            name: "Upload to LabelCropper",
            text: "Drag and drop one or multiple Meesho PDFs into the Meesho Label Cropper to auto-remove tax invoices and isolate 4x6 stickers.",
          },
          {
            "@type": "HowToStep",
            position: 3,
            name: "Print Sorted 4x6 Stickers",
            text: "Review SKU and courier grouping (Valmo, Shadowfax, Delhivery, Xpressbees), download the picklist, and print directly at 4x6 size.",
          },
        ],
      },
      {
        "@type": "BreadcrumbList",
        itemListElement: [
          { "@type": "ListItem", position: 1, name: "Home", item: `${siteUrl}/` },
          { "@type": "ListItem", position: 2, name: "Meesho Label Cropper", item: `${siteUrl}/meesho-label-cropper` },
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
        platformName="Meesho"
        platformTitle="Meesho Shipping Label Cropper (4×6 Thermal)"
        platformSubtitle="Upload your Meesho supplier PDF to crop 4×6 thermal labels, remove tax invoices, and sort by SKU, Valmo, Shadowfax & Delhivery."
      />
    </>
  );
}
