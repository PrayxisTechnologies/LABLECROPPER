import type { Metadata } from "next";
import { FeatureLandingPage } from "@/components/FeatureLandingPage";

export const metadata: Metadata = {
  title: "4×6 Thermal Label Generator & Shipping Label PDF Converter (Free)",
  description:
    "Convert A4 Meesho, Flipkart & Snapdeal PDFs into exact 4×6 inch (288×432 pt / 100×150 mm) thermal roll labels online free. Zero rasterization keeps barcodes crisp at 300+ DPI.",
  alternates: {
    canonical: "/4x6-thermal-label-generator",
  },
  openGraph: {
    title: "4×6 Thermal Label Generator — A4 PDF to 100×150 mm Thermal Stickers",
    description:
      "Vector-preserving 4×6 shipping label generator for TVS, TSC, Xprinter, and Zebra direct thermal printers.",
    type: "website",
    url: "/4x6-thermal-label-generator",
  },
};

export default function ThermalLabelGeneratorPage() {
  return (
    <FeatureLandingPage
      badge="4×6 Thermal Label Generator"
      h1="Free 4×6 Thermal Label Generator & Shipping PDF Converter"
      subtitle="Transform oversized A4 marketplace PDFs from Meesho, Flipkart, and Snapdeal into exact 4×6 inch (288×432 pt / 100×150 mm) direct thermal sticker PDFs with crisp vector barcodes."
      canonicalPath="/4x6-thermal-label-generator"
      primaryCtaLabel="Convert PDF to 4×6 Thermal Now"
      primaryCtaHref="/"
      stepsTitle="How to Generate 4×6 Thermal Shipping Labels in 3 Steps"
      steps={[
        {
          title: "Upload A4 Marketplace PDFs",
          description:
            "Drop single or multi-file PDF manifests from Meesho, Flipkart, or Snapdeal (up to hundreds of labels per batch).",
        },
        {
          title: "Choose 4×6 Thermal or Tight Crop",
          description:
            "Our PyMuPDF vector engine isolates the courier label above the invoice line and formats each sticker to 288×432 pt without distortion.",
        },
        {
          title: "Download or Print Directly",
          description:
            "Print directly from the built-in browser viewer to TVS LP 46, TSC TE244, Xprinter, or Zebra 4×6 thermal rolls.",
        },
      ]}
      benefitsTitle="Why Vector 4×6 Generation Matters"
      benefits={[
        {
          title: "300+ DPI Mathematical Vector Sharpness",
          description:
            "Unlike browser screenshot croppers that blur barcodes at 72 DPI, PDF vector extraction keeps every 1D AWB barcode and QR square razor-sharp.",
        },
        {
          title: "True 4×6 Inch (100×150 mm) Canvas",
          description:
            "Matches standard Indian 4×6 adhesive roll stock with safe hardware padding so thermal rollers never clip quiet zones.",
        },
        {
          title: "Tight Crop Aspect-Ratio Option",
          description:
            "Need exact natural aspect ratio without margins? Toggle tight crop mode cleanly per batch.",
        },
        {
          title: "Works Across Every Thermal Brand",
          description:
            "Tested for TVS, TSC, Xprinter, Retsol, Helett, Zebra, Munbyn, and Rollo 4×6 thermal printers.",
        },
      ]}
      faqs={[
        {
          question: "What dimensions does the 4×6 Thermal Label Generator output?",
          answer:
            "Every label page is formatted to exactly 288 × 432 PDF points (4 × 6 inches / 101.6 × 152.4 mm), preserving full barcode aspect ratio.",
        },
        {
          question: "Can I batch-convert multiple PDFs into one 4×6 print roll?",
          answer:
            "Yes. Upload multiple PDF manifests together and LabelFlow merges them cleanly into one sorted print-ready 4×6 PDF.",
        },
      ]}
      relatedGuides={[
        { title: "Fix Blurry 4×6 Thermal Barcodes (DPI Guide)", href: "/blogs/thermal-barcode-blurry-dpi-fix-meesho-flipkart" },
        { title: "Top 5 Thermal Printers for Indian Sellers", href: "/blogs/best-thermal-printers-for-ecommerce-sellers-in-india" },
        { title: "Meesho 4×6 Shipping Label Cropper", href: "/meesho-label-cropper" },
        { title: "Flipkart Ekart 4×6 Label Cropper", href: "/flipkart-label-cropper" },
      ]}
    />
  );
}
