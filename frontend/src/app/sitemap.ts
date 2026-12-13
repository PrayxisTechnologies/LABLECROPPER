import { MetadataRoute } from "next";
import { BLOG_POSTS } from "@/lib/blogs";

const LAST_MAJOR_UPDATE = new Date("2026-12-13T00:00:00Z");

async function fetchDynamicBlogSlugs(): Promise<Array<{ slug: string; updated_at?: string }>> {
  const apiUrl =
    process.env.NEXT_PUBLIC_API_URL ||
    process.env.BACKEND_INTERNAL_URL ||
    "https://lablecropper.onrender.com/api/v1";
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 2500);
    const res = await fetch(`${apiUrl}/seo/blogs`, {
      signal: controller.signal,
      next: { revalidate: 300 },
    });
    clearTimeout(timer);
    if (!res.ok) return [];
    const data = await res.json();
    if (!Array.isArray(data?.items)) return [];
    return data.items
      .filter((item: { slug?: string }) => typeof item?.slug === "string" && item.slug.trim())
      .map((item: { slug: string; updated_at?: string }) => ({
        slug: item.slug.trim(),
        updated_at: item.updated_at,
      }));
  } catch {
    return [];
  }
}

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const baseUrl = process.env.NEXT_PUBLIC_SITE_URL || "https://labelcropper.prayxis.in";

  const staticRoutes: MetadataRoute.Sitemap = [
    {
      url: `${baseUrl}`,
      lastModified: LAST_MAJOR_UPDATE,
      changeFrequency: "daily",
      priority: 1.0,
    },
    {
      url: `${baseUrl}/meesho-label-cropper`,
      lastModified: LAST_MAJOR_UPDATE,
      changeFrequency: "daily",
      priority: 1.0,
    },
    {
      url: `${baseUrl}/flipkart-label-cropper`,
      lastModified: LAST_MAJOR_UPDATE,
      changeFrequency: "daily",
      priority: 1.0,
    },
    {
      url: `${baseUrl}/snapdeal-label-cropper`,
      lastModified: LAST_MAJOR_UPDATE,
      changeFrequency: "daily",
      priority: 0.95,
    },
    {
      url: `${baseUrl}/4x6-thermal-label-generator`,
      lastModified: LAST_MAJOR_UPDATE,
      changeFrequency: "weekly",
      priority: 0.9,
    },
    {
      url: `${baseUrl}/sku-courier-label-sorter`,
      lastModified: LAST_MAJOR_UPDATE,
      changeFrequency: "weekly",
      priority: 0.9,
    },
    {
      url: `${baseUrl}/remove-tax-invoice-from-shipping-label`,
      lastModified: LAST_MAJOR_UPDATE,
      changeFrequency: "weekly",
      priority: 0.9,
    },
    {
      url: `${baseUrl}/warehouse-picklist-generator`,
      lastModified: LAST_MAJOR_UPDATE,
      changeFrequency: "weekly",
      priority: 0.9,
    },
    {
      url: `${baseUrl}/features`,
      lastModified: LAST_MAJOR_UPDATE,
      changeFrequency: "weekly",
      priority: 0.85,
    },
    {
      url: `${baseUrl}/blogs`,
      lastModified: LAST_MAJOR_UPDATE,
      changeFrequency: "daily",
      priority: 0.95,
    },
    {
      url: `${baseUrl}/about`,
      lastModified: LAST_MAJOR_UPDATE,
      changeFrequency: "monthly",
      priority: 0.7,
    },
    {
      url: `${baseUrl}/contact`,
      lastModified: LAST_MAJOR_UPDATE,
      changeFrequency: "monthly",
      priority: 0.7,
    },
    {
      url: `${baseUrl}/privacy-policy`,
      lastModified: LAST_MAJOR_UPDATE,
      changeFrequency: "monthly",
      priority: 0.5,
    },
    {
      url: `${baseUrl}/terms-of-service`,
      lastModified: LAST_MAJOR_UPDATE,
      changeFrequency: "monthly",
      priority: 0.5,
    },
    {
      url: `${baseUrl}/disclaimer`,
      lastModified: LAST_MAJOR_UPDATE,
      changeFrequency: "monthly",
      priority: 0.5,
    },
  ];

  const seenSlugs = new Set<string>();
  const blogRoutes: MetadataRoute.Sitemap = [];

  for (const post of BLOG_POSTS) {
    if (seenSlugs.has(post.slug)) continue;
    seenSlugs.add(post.slug);
    const parsedDate = Date.parse(post.date);
    blogRoutes.push({
      url: `${baseUrl}/blogs/${post.slug}`,
      lastModified: Number.isNaN(parsedDate) ? LAST_MAJOR_UPDATE : new Date(parsedDate),
      changeFrequency: "weekly",
      priority: 0.9,
    });
  }

  const dynamicBlogs = await fetchDynamicBlogSlugs();
  for (const d of dynamicBlogs) {
    if (seenSlugs.has(d.slug)) continue;
    seenSlugs.add(d.slug);
    const parsedDate = d.updated_at ? Date.parse(d.updated_at) : NaN;
    blogRoutes.push({
      url: `${baseUrl}/blogs/${d.slug}`,
      lastModified: Number.isNaN(parsedDate) ? LAST_MAJOR_UPDATE : new Date(parsedDate),
      changeFrequency: "weekly",
      priority: 0.9,
    });
  }

  return [...staticRoutes, ...blogRoutes];
}
