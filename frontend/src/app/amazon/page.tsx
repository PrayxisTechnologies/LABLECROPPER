import type { Metadata } from "next";
import { UpcomingPlatformPage } from "@/components/UpcomingPlatformPage";

export const metadata: Metadata = {
  title: "Amazon Shipping Label Cropper (Upcoming) — 4×6 Easy Ship Thermal Labels",
  description:
    "Dedicated Amazon India Easy Ship & FBA 4×6 shipping label cropper is coming soon on LabelCropper. Meanwhile use our free Meesho, Flipkart & Snapdeal croppers.",
  robots: {
    index: false,
    follow: true,
  },
  alternates: {
    canonical: "/amazon",
  },
};

export default function AmazonCropperPage() {
  return (
    <UpcomingPlatformPage
      platformName="Amazon"
      description="We are currently building dedicated vector boundary detection and automated tax-invoice separation for Amazon Easy Ship, Self-Ship, and FBA shipping labels. Launching shortly!"
      plannedFeatures={[
        "Amazon Easy Ship 4×6 Vector Crop",
        "Automated Tax Invoice Separation",
        "ATS / Tracking Barcode Protection",
        "Automated SKU & Picklist Grouping",
      ]}
    />
  );
}
