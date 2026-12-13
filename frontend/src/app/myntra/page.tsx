import type { Metadata } from "next";
import { UpcomingPlatformPage } from "@/components/UpcomingPlatformPage";

export const metadata: Metadata = {
  title: "Myntra Shipping Label Cropper (Upcoming) — 4×6 Thermal Logistics Labels",
  description:
    "Dedicated Myntra 4×6 thermal shipping label cropper is coming soon on LabelCropper. Meanwhile use our free Meesho, Flipkart & Snapdeal croppers.",
  robots: {
    index: false,
    follow: true,
  },
  alternates: {
    canonical: "/myntra",
  },
};

export default function MyntraCropperPage() {
  return (
    <UpcomingPlatformPage
      platformName="Myntra"
      description="We are engineering dedicated vector cropping, fashion SKU barcode extraction, and carrier sorting for Myntra PPMP & seller portal labels. Launching shortly!"
      plannedFeatures={[
        "Myntra Logistics 4×6 Thermal Crop",
        "Style & Fashion SKU Extraction",
        "Courier & Dispatch Bag Sorting",
        "Consolidated Warehouse Picklist CSV",
      ]}
    />
  );
}
