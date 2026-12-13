import type { Metadata } from "next";
import { FeatureLandingPage } from "@/components/FeatureLandingPage";

export const metadata: Metadata = {
  title: "Warehouse Picklist Generator from Shipping Label PDFs (CSV Picklist)",
  description:
    "Generate accurate warehouse SKU picklists directly from Meesho, Flipkart & Snapdeal shipping label PDFs. Count exact net quantities, prevent wrong dispatches, and export CSV.",
  alternates: {
    canonical: "/warehouse-picklist-generator",
  },
  openGraph: {
    title: "Warehouse Picklist Generator from Shipping Labels | LabelCropper",
    description:
      "Aggregate SKU quantities across bulk PDF manifests into an instant CSV warehouse picklist.",
    type: "website",
    url: "/warehouse-picklist-generator",
  },
};

export default function WarehousePicklistGeneratorPage() {
  return (
    <FeatureLandingPage
      badge="Warehouse Picklist Generator"
      h1="Generate Warehouse SKU Picklists Directly from Shipping Labels"
      subtitle="Know exactly how many units of every SKU to pull from your shelves before packing starts. Automatically extract net quantities from Meesho, Flipkart, and Snapdeal label PDFs into a clean CSV picklist."
      canonicalPath="/warehouse-picklist-generator"
      primaryCtaLabel="Generate Picklist & Crop Labels"
      primaryCtaHref="/"
      stepsTitle="From Raw Order PDFs to Ready-to-Pick CSV in Seconds"
      steps={[
        {
          title: "Extract SKUs & Multi-Unit Quantities",
          description:
            "Reads every label's SKU table and net item quantity (including multi-quantity Flipkart & Meesho orders).",
        },
        {
          title: "Consolidate Into Parent SKU Totals",
          description:
            "Aggregates parcel counts, net unit counts, order references, and courier partner breakdowns cleanly.",
        },
        {
          title: "Export Picklist CSV & Print Sorted Labels",
          description:
            "Hand your picker the CSV summary while packing tables print the matching SKU-sorted 4×6 stickers.",
        },
      ]}
      benefitsTitle="Built for High-Accuracy Dispatch Operations"
      benefits={[
        {
          title: "Distinguishes Parcels vs Net Item Units",
          description:
            "If one Flipkart order has Qty 5, your picklist reflects 5 units to pull while tracking 1 shipping label.",
        },
        {
          title: "Custom Parent SKU Grouping",
          description:
            "Connect messy marketplace SKU codes to unified warehouse Parent SKUs inside your Personal SKU Database.",
        },
        {
          title: "Duplicate Order Protection",
          description:
            "Detects previously processed Order IDs/AWBs so duplicate batches never inflate pick quantities.",
        },
        {
          title: "Optional Auto Stock Deduction",
          description:
            "Signed-in sellers can enable Stock Management so cropped unique Order IDs automatically deduct warehouse inventory.",
        },
      ]}
      faqs={[
        {
          question: "Do I need an account to download the SKU picklist CSV?",
          answer:
            "No! Instant picklist CSV generation works immediately on your uploaded batch, with optional account features for saving custom SKU rules and stock tracking.",
        },
        {
          question: "Does the picklist work for Flipkart Net Qty > 1 orders?",
          answer:
            "Yes. Both Flipkart multi-quantity Net Qty values and Meesho Qty columns are summed accurately into total item quantities.",
        },
      ]}
      relatedGuides={[
        { title: "SKU & Courier Wise Shipping Label Sorter", href: "/sku-courier-label-sorter" },
        { title: "How SKU & Courier Sorting Saves 3+ Hours Daily", href: "/blogs/how-sku-courier-sorting-saves-time-in-warehouse" },
        { title: "Prevent Duplicate Shipping Label Prints", href: "/blogs/how-to-avoid-duplicate-shipping-label-prints-bulk-orders" },
        { title: "Flipkart Ekart Label Cropper", href: "/flipkart-label-cropper" },
      ]}
    />
  );
}
