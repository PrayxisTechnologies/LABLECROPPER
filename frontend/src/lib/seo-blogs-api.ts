import { BLOG_POSTS, BlogPost } from "@/lib/blogs";

const getBackendApiUrl = (): string => {
  return (
    process.env.NEXT_PUBLIC_API_URL ||
    process.env.BACKEND_INTERNAL_URL ||
    "https://lablecropper.onrender.com/api/v1"
  );
};

interface BackendBlogDoc {
  slug: string;
  title: string;
  seo_title?: string;
  excerpt: string;
  date?: string;
  updated_at?: string;
  read_time?: string;
  category?: string;
  author?: string;
  primary_keyword?: string;
  keywords?: string[];
  faqs?: Array<{ question: string; answer: string }>;
  content: string;
}

function mapBackendBlog(doc: BackendBlogDoc): BlogPost {
  const formattedDate = doc.date
    ? doc.date
    : doc.updated_at
    ? new Date(doc.updated_at).toLocaleDateString("en-US", {
        month: "long",
        day: "numeric",
        year: "numeric",
      })
    : "December 13, 2026";
  return {
    slug: doc.slug,
    title: doc.title,
    seoTitle: doc.seo_title || doc.title,
    excerpt: doc.excerpt,
    date: formattedDate,
    updatedAt: doc.updated_at || formattedDate,
    readTime: doc.read_time || "5 min read",
    category: doc.category || "E-Commerce Guides",
    author: doc.author || "LabelCropper Editorial Team",
    primaryKeyword: doc.primary_keyword,
    keywords: Array.isArray(doc.keywords) ? doc.keywords : [],
    faqs: Array.isArray(doc.faqs) ? doc.faqs : [],
    content: doc.content,
  };
}

export async function getAllPublishedBlogs(): Promise<BlogPost[]> {
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 2500);
    const res = await fetch(`${getBackendApiUrl()}/seo/blogs`, {
      signal: controller.signal,
      next: { revalidate: 60 },
    });
    clearTimeout(timer);
    if (!res.ok) return BLOG_POSTS;

    const data = await res.json();
    const remoteItems: BackendBlogDoc[] = Array.isArray(data?.items) ? data.items : [];
    if (remoteItems.length === 0) return BLOG_POSTS;

    const mergedMap = new Map<string, BlogPost>();
    for (const remote of remoteItems) {
      if (remote?.slug) {
        mergedMap.set(remote.slug, mapBackendBlog(remote));
      }
    }
    for (const localPost of BLOG_POSTS) {
      if (!mergedMap.has(localPost.slug)) {
        mergedMap.set(localPost.slug, localPost);
      }
    }
    return Array.from(mergedMap.values());
  } catch {
    return BLOG_POSTS;
  }
}

export async function getPublishedBlogBySlug(slug: string): Promise<BlogPost | undefined> {
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 2500);
    const res = await fetch(`${getBackendApiUrl()}/seo/blogs/${encodeURIComponent(slug)}`, {
      signal: controller.signal,
      next: { revalidate: 60 },
    });
    clearTimeout(timer);
    if (res.ok) {
      const doc: BackendBlogDoc = await res.json();
      if (doc?.slug) return mapBackendBlog(doc);
    }
  } catch {
    // Fall back gracefully to built-in blog posts
  }
  return BLOG_POSTS.find((p) => p.slug === slug);
}
