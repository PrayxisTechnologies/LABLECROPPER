import type { Metadata } from "next";
import { FeatureLandingPage } from "@/components/FeatureLandingPage";

export const metadata: Metadata = {
  title: "SKU & Courier Wise Shipping Label Sorter (Valmo, Ekart, Delhivery, Shadowfax)",
  description:
    "Automatically sort Meesho, Flipkart & Snapdeal shipping label PDFs by Parent SKU and courier partner (Valmo, Shadowfax, Ekart, Delhivery, Xpressbees) before printing.",
  alternates: {
    canonical: "/sku-courier-label-sorter",
  },
  openGraph: {
    title: "SKU & Courier Wise Shipping Label Sorter | LabelCropper",
    description:
      "Group identical product orders together and separate Valmo, Ekart, Shadowfax & Delhivery bags in 1 click.",
    type: "website",
    url: "/sku-courier-label-sorter",
  },
};

export default function SkuCourierSorterPage() {
  return (
    <FeatureLandingPage
      badge="SKU & Courier Sorter"
      h1="SKU & Courier Wise Shipping Label Sorter for Fast Dispatch"
      subtitle="Stop digging through mixed piles of printed labels. Automatically sort bulk Meesho, Flipkart, and Snapdeal PDFs by Parent SKU and Courier Partner (Valmo, Ekart, Delhivery, Shadowfax, Xpressbees)."
      canonicalPath="/sku-courier-label-sorter"
      primaryCtaLabel="Sort Your Shipping Labels Free"
      primaryCtaHref="/"
      stepsTitle="How SKU & Courier Label Sorting Works"
      steps={[
        {
          title: "Single-Pass PDF Inspection",
          description:
            "Every label is scanned to identify marketplace, tracking AWB, logistics partner (Valmo, Ekart, Delhivery, Shadowfax), and raw SKU line.",
        },
        {
          title: "Smart Parent SKU Matching",
          description:
            "Your Personal SKU keyword rules unify messy seller variants (e.g. different size/lot prefixes) into clean Parent SKU groups.",
        },
        {
          title: "Ordered 4×6 Print Output",
          description:
            "Print labels grouped by SKU + Courier, Courier Only, or SKU Only—ready for instant assembly-line packing.",
        },
      ]}
      benefitsTitle="Warehouse Speed Gains With Automated Sorting"
      benefits={[
        {
          title: "Separate Courier Handover Bags in Seconds",
          description:
            "Keep Valmo, Shadowfax, Ekart, Delhivery, and Xpressbees strictly separated so riders never wait for bag sorting.",
        },
        {
          title: "Zero Lost Labels During Sorting",
          description:
            "Unmatched SKUs stay safely grouped in Other SKUs—you can assign them cleanly or jump to any label directly in preview.",
        },
        {
          title: "Click Any SKU to Preview Label Pages",
          description:
            "Click any SKU or courier chip in the batch summary to jump the live 4×6 preview straight to those exact pages.",
        },
        {
          title: "Custom Disambiguation & Saved Rules",
          description:
            "Assign an unrecognized SKU once and LabelFlow remembers your rule automatically across all future batches.",
        },
      ]}
      faqs={[
        {
          question: "Which courier partners are automatically detected and sorted?",
          answer:
            "LabelFlow detects Valmo, Ekart Logistics, Delhivery, Shadowfax, Xpressbees, Ecom Express, Blue Dart, and DTDC.",
        },
        {
          question: "Can I exclude specific SKUs or couriers before downloading?",
          answer:
            "Yes. Use the interactive batch summary to exclude or include specific SKUs or courier partners and regenerate instantly.",
        },
      ]}
      relatedGuides={[
        { title: "How SKU & Courier Sorting Saves 3+ Hours Daily", href: "/blogs/how-sku-courier-sorting-saves-time-in-warehouse" },
        { title: "Warehouse Picklist CSV Generator", href: "/warehouse-picklist-generator" },
        { title: "Meesho Valmo & Shadowfax Cropper", href: "/meesho-label-cropper" },
        { title: "Prevent Duplicate Shipping Label Prints", href: "/blogs/how-to-avoid-duplicate-shipping-label-prints-bulk-orders" },
      ]}
    />
  );
}
