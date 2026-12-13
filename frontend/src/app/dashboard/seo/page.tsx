"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useAuth } from "@/lib/auth-context";
import {
  AdminSeoAuditReport,
  AdminSeoBlog,
  AdminSeoBlogPayload,
  AdminSeoFaq,
  AdminSeoKeywordMap,
  apiAdminCreateSeoBlog,
  apiAdminDeleteSeoBlog,
  apiAdminDeleteSeoKeyword,
  apiAdminGetSeoAudit,
  apiAdminGetSeoBlogs,
  apiAdminGetSeoKeywords,
  apiAdminUpdateSeoBlog,
  apiAdminUpsertSeoKeyword,
} from "@/lib/api-auth";

const ADMIN_EMAILS = new Set([
  "prayxistechnologies@gmail.com",
  "info@prayxis.in",
  "prashantnandera@gmail.com",
]);

const INTERNAL_LINK_SNIPPETS = [
  { label: "Meesho Cropper", md: "[Meesho Label Cropper](/meesho-label-cropper)" },
  { label: "Flipkart Cropper", md: "[Flipkart Label Cropper](/flipkart-label-cropper)" },
  { label: "Snapdeal Cropper", md: "[Snapdeal Label Cropper](/snapdeal-label-cropper)" },
  { label: "4x6 Thermal", md: "[4x6 Thermal Label Generator](/4x6-thermal-label-generator)" },
  { label: "SKU & Courier Sort", md: "[SKU & Courier Label Sorter](/sku-courier-label-sorter)" },
  { label: "Invoice Removal", md: "[Remove Tax Invoice Guide](/remove-tax-invoice-from-shipping-label)" },
  { label: "Picklist Generator", md: "[Warehouse Picklist Generator](/warehouse-picklist-generator)" },
];

const BLOG_CATEGORIES = [
  "Meesho Guides",
  "Flipkart Guides",
  "Thermal Printing",
  "Warehouse & Inventory",
  "E-commerce Growth",
];

function slugify(value: string): string {
  return value
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9\s-]/g, "")
    .replace(/\s+/g, "-")
    .replace(/-+/g, "-")
    .replace(/^-|-$/g, "");
}

const EMPTY_BLOG_FORM: AdminSeoBlogPayload = {
  slug: "",
  title: "",
  seo_title: "",
  excerpt: "",
  category: "Meesho Guides",
  author: "Prayxis Editorial Team",
  read_time: "5 min read",
  primary_keyword: "",
  keywords: [],
  canonical_url: "",
  status: "draft",
  scheduled_at: "",
  faqs: [{ question: "", answer: "" }],
  content: "",
};

export default function AdminSeoPage() {
  const { user, loading: authLoading } = useAuth();
  const isAdmin = useMemo(() => {
    if (!user) return false;
    const email = (user.email || "").toLowerCase().trim();
    return Boolean((user as unknown as { is_admin?: boolean }).is_admin) || ADMIN_EMAILS.has(email);
  }, [user]);

  const [activeTab, setActiveTab] = useState<"blogs" | "keywords" | "audit">("blogs");
  const [blogs, setBlogs] = useState<AdminSeoBlog[]>([]);
  const [keywords, setKeywords] = useState<AdminSeoKeywordMap[]>([]);
  const [audit, setAudit] = useState<AdminSeoAuditReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Blog editor state
  const [editingBlogId, setEditingBlogId] = useState<string | null>(null);
  const [isEditorOpen, setIsEditorOpen] = useState(false);
  const [blogForm, setBlogForm] = useState<AdminSeoBlogPayload>(EMPTY_BLOG_FORM);
  const [keywordsInput, setKeywordsInput] = useState("");

  // Keyword mapping form state
  const [kwForm, setKwForm] = useState({
    keyword: "",
    category: "Primary",
    intent: "Commercial / Tool",
    target_url: "/meesho-label-cropper",
    priority: "P0",
    notes: "",
  });

  const loadAll = useCallback(async () => {
    if (!isAdmin) return;
    setLoading(true);
    setError(null);
    try {
      const [blogsRes, kwRes, auditRes] = await Promise.all([
        apiAdminGetSeoBlogs(),
        apiAdminGetSeoKeywords(),
        apiAdminGetSeoAudit(),
      ]);
      setBlogs(blogsRes);
      setKeywords(kwRes);
      setAudit(auditRes);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load SEO management data.");
    } finally {
      setLoading(false);
    }
  }, [isAdmin]);

  useEffect(() => {
    if (!authLoading && isAdmin) {
      loadAll();
    } else if (!authLoading) {
      setLoading(false);
    }
  }, [authLoading, isAdmin, loadAll]);

  const openNewBlog = () => {
    setEditingBlogId(null);
    setBlogForm(EMPTY_BLOG_FORM);
    setKeywordsInput("");
    setIsEditorOpen(true);
    setError(null);
    setNotice(null);
  };

  const openEditBlog = (blog: AdminSeoBlog) => {
    setEditingBlogId(blog.id);
    setBlogForm({
      slug: blog.slug,
      title: blog.title,
      seo_title: blog.seo_title || "",
      excerpt: blog.excerpt,
      category: blog.category,
      author: blog.author || "Prayxis Editorial Team",
      read_time: blog.read_time || "5 min read",
      primary_keyword: blog.primary_keyword || "",
      keywords: blog.keywords || [],
      canonical_url: blog.canonical_url || "",
      status: blog.status,
      scheduled_at: blog.scheduled_at || "",
      faqs: blog.faqs?.length ? blog.faqs : [{ question: "", answer: "" }],
      content: blog.content,
    });
    setKeywordsInput((blog.keywords || []).join(", "));
    setIsEditorOpen(true);
    setError(null);
    setNotice(null);
  };

  const handleSaveBlog = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const parsedKeywords = keywordsInput
        .split(",")
        .map((k) => k.trim())
        .filter(Boolean);
      const cleanedFaqs: AdminSeoFaq[] = (blogForm.faqs || []).filter(
        (f) => f.question.trim() && f.answer.trim()
      );
      const payload: AdminSeoBlogPayload = {
        ...blogForm,
        slug: slugify(blogForm.slug || blogForm.title),
        seo_title: blogForm.seo_title?.trim() || null,
        primary_keyword: blogForm.primary_keyword?.trim() || null,
        canonical_url: blogForm.canonical_url?.trim() || null,
        scheduled_at: blogForm.status === "scheduled" ? blogForm.scheduled_at || null : null,
        keywords: parsedKeywords,
        faqs: cleanedFaqs,
      };
      if (editingBlogId) {
        await apiAdminUpdateSeoBlog(editingBlogId, payload);
        setNotice("Article updated successfully.");
      } else {
        await apiAdminCreateSeoBlog(payload);
        setNotice("Article created successfully.");
      }
      setIsEditorOpen(false);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save article.");
    } finally {
      setSaving(false);
    }
  };

  const handleQuickStatusToggle = async (blog: AdminSeoBlog, nextStatus: "draft" | "published") => {
    setError(null);
    try {
      await apiAdminUpdateSeoBlog(blog.id, { status: nextStatus });
      setNotice(`Article "${blog.title}" set to ${nextStatus}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update article status.");
    }
  };

  const handleDeleteBlog = async (blog: AdminSeoBlog) => {
    if (!window.confirm(`Delete article "${blog.title}" permanently?`)) return;
    setError(null);
    try {
      await apiAdminDeleteSeoBlog(blog.id);
      setNotice(`Deleted "${blog.title}".`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete article.");
    }
  };

  const handleSaveKeyword = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!kwForm.keyword.trim() || !kwForm.target_url.trim()) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      await apiAdminUpsertSeoKeyword(kwForm);
      setKwForm({ ...kwForm, keyword: "", notes: "" });
      setNotice("Keyword-to-URL mapping saved.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save keyword mapping.");
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteKeyword = async (kwId: string) => {
    setError(null);
    try {
      await apiAdminDeleteSeoKeyword(kwId);
      setNotice("Keyword mapping removed.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete keyword mapping.");
    }
  };

  const appendInternalLink = (md: string) => {
    setBlogForm((prev) => ({
      ...prev,
      content: prev.content ? `${prev.content}\n\nHelpful guide: ${md}` : `Helpful guide: ${md}`,
    }));
  };

  if (authLoading || loading) {
    return (
      <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-navy-900 p-8 text-center text-sm text-slate-500">
        Loading Admin SEO Management Console...
      </div>
    );
  }

  if (!isAdmin) {
    return (
      <div className="rounded-xl border border-amber-200 dark:border-amber-900/40 bg-amber-50 dark:bg-amber-950/20 p-8 text-center">
        <h1 className="text-lg font-bold text-slate-900 dark:text-white mb-2">
          Administrator Access Required
        </h1>
        <p className="text-sm text-slate-600 dark:text-slate-400">
          This SEO &amp; Blog Publishing console is restricted to authorized Prayxis / LabelFlow administrators.
        </p>
      </div>
    );
  }

  const effectiveSeoTitle = (blogForm.seo_title || blogForm.title || "").trim();
  const excerptLen = (blogForm.excerpt || "").trim().length;

  return (
    <div className="space-y-6">
      {/* Header & Stats */}
      <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900 dark:text-white">
            SEO Growth &amp; Blog Publishing Console
          </h1>
          <p className="text-sm text-slate-600 dark:text-slate-400 mt-1">
            Manage blog articles (draft / scheduled / published), keyword-to-URL mapping, and technical SEO readiness.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Link
            href="/blogs"
            target="_blank"
            className="px-3.5 py-2 text-xs font-medium rounded-lg border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:border-cyan-500"
          >
            View Public Blogs
          </Link>
          <button
            type="button"
            onClick={openNewBlog}
            className="px-4 py-2 text-xs font-semibold rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white transition"
          >
            + New SEO Article
          </button>
        </div>
      </div>

      {error && (
        <div className="p-3.5 rounded-lg border border-red-300 dark:border-red-900/60 bg-red-50 dark:bg-red-950/30 text-sm text-red-700 dark:text-red-300">
          {error}
        </div>
      )}
      {notice && (
        <div className="p-3.5 rounded-lg border border-emerald-300 dark:border-emerald-900/60 bg-emerald-50 dark:bg-emerald-950/30 text-sm text-emerald-700 dark:text-emerald-300">
          {notice}
        </div>
      )}

      {/* Summary KPI Row */}
      {audit && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
          <div className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-navy-900">
            <div className="text-xs text-slate-500">Published CMS Blogs</div>
            <div className="text-2xl font-bold text-slate-900 dark:text-white mt-1">
              {audit.cms_blogs_published}
            </div>
            <div className="text-[11px] text-slate-500 mt-0.5">+10 built-in guides live</div>
          </div>
          <div className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-navy-900">
            <div className="text-xs text-slate-500">Draft / Scheduled</div>
            <div className="text-2xl font-bold text-amber-600 dark:text-amber-400 mt-1">
              {audit.cms_blogs_draft} / {audit.cms_blogs_scheduled}
            </div>
            <div className="text-[11px] text-slate-500 mt-0.5">Awaiting review</div>
          </div>
          <div className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-navy-900">
            <div className="text-xs text-slate-500">Tracked Keywords</div>
            <div className="text-2xl font-bold text-cyan-600 dark:text-cyan-neon mt-1">
              {audit.tracked_keyword_mappings}
            </div>
            <div className="text-[11px] text-slate-500 mt-0.5">DB mapped targets</div>
          </div>
          <div className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-navy-900">
            <div className="text-xs text-slate-500">CMS Storage</div>
            <div className="text-lg font-bold text-slate-900 dark:text-white mt-1.5">
              {audit.database_connected ? "MongoDB Connected" : "Local Fallback"}
            </div>
          </div>
        </div>
      )}

      {/* Navigation Tabs */}
      <div className="flex gap-2 border-b border-slate-200 dark:border-slate-800 pb-2">
        {[
          { id: "blogs" as const, label: `Blog CMS (${blogs.length})` },
          { id: "keywords" as const, label: `Keyword-to-URL Map (${keywords.length})` },
          { id: "audit" as const, label: "Technical Audit & GSC/GA4" },
        ].map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setActiveTab(t.id)}
            className={`px-4 py-2 text-xs font-semibold rounded-lg transition ${
              activeTab === t.id
                ? "bg-slate-900 text-white dark:bg-cyan-neon/15 dark:text-cyan-neon border border-cyan-500/30"
                : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {/* TAB 1: BLOG CMS */}
      {activeTab === "blogs" && (
        <div className="space-y-6">
          {isEditorOpen && (
            <form
              onSubmit={handleSaveBlog}
              className="rounded-xl border border-cyan-500/30 bg-white dark:bg-navy-900 p-6 space-y-5 shadow-sm"
            >
              <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 pb-3">
                <h2 className="text-lg font-bold text-slate-900 dark:text-white">
                  {editingBlogId ? "Edit SEO Blog Article" : "Create New SEO Blog Article"}
                </h2>
                <button
                  type="button"
                  onClick={() => setIsEditorOpen(false)}
                  className="text-xs text-slate-500 hover:text-slate-900 dark:hover:text-white"
                >
                  Cancel
                </button>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                    Article H1 Title *
                  </label>
                  <input
                    required
                    value={blogForm.title}
                    onChange={(e) => {
                      const nextTitle = e.target.value;
                      setBlogForm((p) => ({
                        ...p,
                        title: nextTitle,
                        slug: editingBlogId ? p.slug : slugify(nextTitle),
                      }));
                    }}
                    placeholder="e.g., Meesho Label Cropper Online Guide (2026)"
                    className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-navy-950 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                    URL Slug * (/blogs/slug)
                  </label>
                  <input
                    required
                    value={blogForm.slug}
                    onChange={(e) => setBlogForm((p) => ({ ...p, slug: slugify(e.target.value) }))}
                    placeholder="meesho-label-cropper-guide"
                    className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-navy-950 px-3 py-2 text-sm font-mono"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div>
                  <div className="flex items-center justify-between mb-1">
                    <label className="text-xs font-medium text-slate-700 dark:text-slate-300">
                      SEO Meta Title (target 50-60 chars)
                    </label>
                    <span
                      className={`text-[11px] font-mono ${
                        effectiveSeoTitle.length > 62 ? "text-amber-500" : "text-emerald-500"
                      }`}
                    >
                      {effectiveSeoTitle.length}/60
                    </span>
                  </div>
                  <input
                    value={blogForm.seo_title || ""}
                    onChange={(e) => setBlogForm((p) => ({ ...p, seo_title: e.target.value }))}
                    placeholder="Optional SERP title override"
                    className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-navy-950 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                    Primary Target Keyword
                  </label>
                  <input
                    value={blogForm.primary_keyword || ""}
                    onChange={(e) => setBlogForm((p) => ({ ...p, primary_keyword: e.target.value }))}
                    placeholder="e.g., meesho label cropper online"
                    className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-navy-950 px-3 py-2 text-sm"
                  />
                </div>
              </div>

              <div>
                <div className="flex items-center justify-between mb-1">
                  <label className="text-xs font-medium text-slate-700 dark:text-slate-300">
                    Meta Description / Excerpt * (target 135-158 chars)
                  </label>
                  <span
                    className={`text-[11px] font-mono ${
                      excerptLen > 160 ? "text-amber-500" : "text-emerald-500"
                    }`}
                  >
                    {excerptLen}/158
                  </span>
                </div>
                <textarea
                  required
                  rows={2}
                  value={blogForm.excerpt}
                  onChange={(e) => setBlogForm((p) => ({ ...p, excerpt: e.target.value }))}
                  placeholder="Concise search snippet explaining what the seller will learn..."
                  className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-navy-950 px-3 py-2 text-sm"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-4 gap-4">
                <div>
                  <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                    Category
                  </label>
                  <select
                    value={blogForm.category}
                    onChange={(e) => setBlogForm((p) => ({ ...p, category: e.target.value }))}
                    className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-navy-950 px-3 py-2 text-sm"
                  >
                    {BLOG_CATEGORIES.map((c) => (
                      <option key={c} value={c}>
                        {c}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                    Status
                  </label>
                  <select
                    value={blogForm.status}
                    onChange={(e) =>
                      setBlogForm((p) => ({
                        ...p,
                        status: e.target.value as "draft" | "scheduled" | "published",
                      }))
                    }
                    className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-navy-950 px-3 py-2 text-sm"
                  >
                    <option value="draft">Draft (Hidden)</option>
                    <option value="scheduled">Scheduled</option>
                    <option value="published">Published (Live + Sitemap)</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                    Read Time
                  </label>
                  <input
                    value={blogForm.read_time || ""}
                    onChange={(e) => setBlogForm((p) => ({ ...p, read_time: e.target.value }))}
                    placeholder="5 min read"
                    className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-navy-950 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                    Canonical URL (optional)
                  </label>
                  <input
                    value={blogForm.canonical_url || ""}
                    onChange={(e) => setBlogForm((p) => ({ ...p, canonical_url: e.target.value }))}
                    placeholder="Defaults to /blogs/<slug>"
                    className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-navy-950 px-3 py-2 text-sm"
                  />
                </div>
              </div>

              {blogForm.status === "scheduled" && (
                <div>
                  <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                    Scheduled Publish Date/Time (UTC / ISO)
                  </label>
                  <input
                    type="datetime-local"
                    value={blogForm.scheduled_at ? blogForm.scheduled_at.slice(0, 16) : ""}
                    onChange={(e) => setBlogForm((p) => ({ ...p, scheduled_at: e.target.value }))}
                    className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-navy-950 px-3 py-2 text-sm"
                  />
                </div>
              )}

              <div>
                <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                  Secondary Keywords (comma-separated)
                </label>
                <input
                  value={keywordsInput}
                  onChange={(e) => setKeywordsInput(e.target.value)}
                  placeholder="meesho label crop, 4x6 thermal meesho, sku sorting meesho"
                  className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-navy-950 px-3 py-2 text-sm"
                />
              </div>

              {/* Internal Linking Recommendations */}
              <div>
                <div className="flex flex-wrap items-center justify-between gap-2 mb-1.5">
                  <label className="text-xs font-medium text-slate-700 dark:text-slate-300">
                    Markdown Article Body * (Supports H2/H3, lists, tables, bold, links)
                  </label>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-[11px] text-slate-500">Insert internal link:</span>
                    {INTERNAL_LINK_SNIPPETS.map((item) => (
                      <button
                        key={item.label}
                        type="button"
                        onClick={() => appendInternalLink(item.md)}
                        className="px-2 py-0.5 text-[11px] rounded bg-slate-100 dark:bg-navy-800 hover:bg-cyan-500/15 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700"
                      >
                        + {item.label}
                      </button>
                    ))}
                  </div>
                </div>
                <textarea
                  required
                  rows={12}
                  value={blogForm.content}
                  onChange={(e) => setBlogForm((p) => ({ ...p, content: e.target.value }))}
                  placeholder={`## Step 1: Download Meesho PDF\nWrite helpful, practical steps here...`}
                  className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-navy-950 px-3 py-2 text-sm font-mono"
                />
              </div>

              {/* FAQs Builder */}
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <label className="text-xs font-medium text-slate-700 dark:text-slate-300">
                    FAQ Schema Items (Generates FAQPage JSON-LD)
                  </label>
                  <button
                    type="button"
                    onClick={() =>
                      setBlogForm((p) => ({
                        ...p,
                        faqs: [...(p.faqs || []), { question: "", answer: "" }],
                      }))
                    }
                    className="text-xs font-semibold text-cyan-600 dark:text-cyan-neon"
                  >
                    + Add FAQ
                  </button>
                </div>
                {(blogForm.faqs || []).map((faq, idx) => (
                  <div
                    key={idx}
                    className="grid grid-cols-1 md:grid-cols-2 gap-3 p-3 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-navy-950"
                  >
                    <input
                      value={faq.question}
                      onChange={(e) => {
                        const next = [...(blogForm.faqs || [])];
                        next[idx] = { ...next[idx], question: e.target.value };
                        setBlogForm((p) => ({ ...p, faqs: next }));
                      }}
                      placeholder="FAQ Question"
                      className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-navy-900 px-3 py-1.5 text-xs"
                    />
                    <div className="flex gap-2">
                      <input
                        value={faq.answer}
                        onChange={(e) => {
                          const next = [...(blogForm.faqs || [])];
                          next[idx] = { ...next[idx], answer: e.target.value };
                          setBlogForm((p) => ({ ...p, faqs: next }));
                        }}
                        placeholder="FAQ Answer"
                        className="flex-1 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-navy-900 px-3 py-1.5 text-xs"
                      />
                      <button
                        type="button"
                        onClick={() =>
                          setBlogForm((p) => ({
                            ...p,
                            faqs: (p.faqs || []).filter((_, i) => i !== idx),
                          }))
                        }
                        className="px-2 text-xs text-red-500 hover:underline"
                      >
                        Remove
                      </button>
                    </div>
                  </div>
                ))}
              </div>

              <div className="flex justify-end gap-3 pt-2">
                <button
                  type="button"
                  onClick={() => setIsEditorOpen(false)}
                  className="px-4 py-2 text-xs font-medium rounded-lg border border-slate-300 dark:border-slate-700"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={saving}
                  className="px-5 py-2 text-xs font-semibold rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white disabled:opacity-50"
                >
                  {saving ? "Saving..." : editingBlogId ? "Update Article" : "Save Article"}
                </button>
              </div>
            </form>
          )}

          {/* CMS Articles List */}
          <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-navy-900 overflow-hidden">
            <div className="px-5 py-4 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
              <h2 className="text-sm font-bold text-slate-900 dark:text-white">
                Dynamic CMS Articles (Merged live into /blogs and /sitemap.xml)
              </h2>
              <span className="text-xs text-slate-500">10 built-in editorial guides also live in repo</span>
            </div>
            {blogs.length === 0 ? (
              <div className="p-8 text-center text-sm text-slate-500">
                No custom CMS articles saved yet. Click &ldquo;+ New SEO Article&rdquo; to draft, schedule, or publish a new blog post.
              </div>
            ) : (
              <div className="divide-y divide-slate-200 dark:divide-slate-800">
                {blogs.map((b) => (
                  <div
                    key={b.id}
                    className="p-4 flex flex-col md:flex-row md:items-center justify-between gap-4 hover:bg-slate-50/70 dark:hover:bg-navy-800/30"
                  >
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span
                          className={`px-2 py-0.5 text-[11px] font-semibold rounded-full ${
                            b.status === "published"
                              ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400"
                              : b.status === "scheduled"
                              ? "bg-amber-500/15 text-amber-600 dark:text-amber-400"
                              : "bg-slate-200 dark:bg-slate-800 text-slate-600 dark:text-slate-300"
                          }`}
                        >
                          {b.status.toUpperCase()}
                        </span>
                        <span className="text-xs font-medium text-cyan-600 dark:text-cyan-neon">
                          {b.category}
                        </span>
                        {b.primary_keyword && (
                          <span className="text-[11px] text-slate-500 font-mono">
                            KW: {b.primary_keyword}
                          </span>
                        )}
                      </div>
                      <div className="font-semibold text-sm text-slate-900 dark:text-white">
                        {b.title}
                      </div>
                      <div className="text-xs text-slate-500 font-mono">/blogs/{b.slug}</div>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      {b.status === "published" ? (
                        <>
                          <Link
                            href={`/blogs/${b.slug}`}
                            target="_blank"
                            className="px-2.5 py-1.5 text-xs rounded border border-slate-200 dark:border-slate-700 hover:border-cyan-500"
                          >
                            View
                          </Link>
                          <button
                            type="button"
                            onClick={() => handleQuickStatusToggle(b, "draft")}
                            className="px-2.5 py-1.5 text-xs rounded border border-slate-200 dark:border-slate-700 text-amber-600"
                          >
                            Unpublish
                          </button>
                        </>
                      ) : (
                        <button
                          type="button"
                          onClick={() => handleQuickStatusToggle(b, "published")}
                          className="px-2.5 py-1.5 text-xs font-semibold rounded bg-emerald-600 text-white hover:bg-emerald-500"
                        >
                          Approve &amp; Publish
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => openEditBlog(b)}
                        className="px-2.5 py-1.5 text-xs rounded border border-slate-200 dark:border-slate-700 hover:border-cyan-500"
                      >
                        Edit
                      </button>
                      <button
                        type="button"
                        onClick={() => handleDeleteBlog(b)}
                        className="px-2.5 py-1.5 text-xs rounded border border-red-200 dark:border-red-900/50 text-red-600 dark:text-red-400"
                      >
                        Delete
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 2: KEYWORD-TO-URL MAP */}
      {activeTab === "keywords" && (
        <div className="space-y-6">
          <form
            onSubmit={handleSaveKeyword}
            className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-navy-900 p-5 space-y-4"
          >
            <h2 className="text-sm font-bold text-slate-900 dark:text-white">
              Add / Update Keyword-to-URL Target Mapping
            </h2>
            <div className="grid grid-cols-1 md:grid-cols-5 gap-3">
              <input
                required
                value={kwForm.keyword}
                onChange={(e) => setKwForm((p) => ({ ...p, keyword: e.target.value }))}
                placeholder="Target keyword"
                className="md:col-span-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-navy-950 px-3 py-2 text-xs"
              />
              <input
                required
                value={kwForm.target_url}
                onChange={(e) => setKwForm((p) => ({ ...p, target_url: e.target.value }))}
                placeholder="/meesho-label-cropper"
                className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-navy-950 px-3 py-2 text-xs font-mono"
              />
              <select
                value={kwForm.priority}
                onChange={(e) => setKwForm((p) => ({ ...p, priority: e.target.value }))}
                className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-navy-950 px-3 py-2 text-xs"
              >
                <option value="P0">P0 - Core Money Page</option>
                <option value="P1">P1 - High Growth</option>
                <option value="P2">P2 - Supporting Cluster</option>
              </select>
              <button
                type="submit"
                disabled={saving}
                className="rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white text-xs font-semibold px-4 py-2"
              >
                Save Mapping
              </button>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <input
                value={kwForm.category}
                onChange={(e) => setKwForm((p) => ({ ...p, category: e.target.value }))}
                placeholder="Cluster (e.g., Marketplace, Feature, Hinglish)"
                className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-navy-950 px-3 py-2 text-xs"
              />
              <input
                value={kwForm.intent}
                onChange={(e) => setKwForm((p) => ({ ...p, intent: e.target.value }))}
                placeholder="Intent (Commercial / Informational)"
                className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-navy-950 px-3 py-2 text-xs"
              />
              <input
                value={kwForm.notes}
                onChange={(e) => setKwForm((p) => ({ ...p, notes: e.target.value }))}
                placeholder="Notes (avoid cannibalization)"
                className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-navy-950 px-3 py-2 text-xs"
              />
            </div>
          </form>

          <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-navy-900 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 dark:bg-navy-950 text-slate-600 dark:text-slate-400 border-b border-slate-200 dark:border-slate-800">
                <tr>
                  <th className="p-3 font-semibold">Keyword</th>
                  <th className="p-3 font-semibold">Target URL</th>
                  <th className="p-3 font-semibold">Category / Intent</th>
                  <th className="p-3 font-semibold">Priority</th>
                  <th className="p-3 font-semibold text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                {keywords.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="p-6 text-center text-slate-500">
                      No custom mappings added in DB yet. Core 35 keyword clusters are documented in docs/seo/02-keyword-research-report.csv.
                    </td>
                  </tr>
                ) : (
                  keywords.map((kw) => (
                    <tr key={kw.id}>
                      <td className="p-3 font-medium text-slate-900 dark:text-white">{kw.keyword}</td>
                      <td className="p-3 font-mono text-cyan-600 dark:text-cyan-neon">{kw.target_url}</td>
                      <td className="p-3 text-slate-500">
                        {kw.category} · {kw.intent}
                      </td>
                      <td className="p-3">{kw.priority}</td>
                      <td className="p-3 text-right">
                        <button
                          type="button"
                          onClick={() => handleDeleteKeyword(kw.id)}
                          className="text-red-500 hover:underline"
                        >
                          Delete
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TAB 3: TECHNICAL AUDIT & GSC/GA4 */}
      {activeTab === "audit" && audit && (
        <div className="space-y-6">
          <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-navy-900 p-5 space-y-3">
            <h2 className="text-sm font-bold text-slate-900 dark:text-white">
              Technical SEO &amp; Indexing Checklist
            </h2>
            <div className="space-y-2.5">
              {audit.checklist.map((entry, idx) => {
                const isPass = entry.status === "pass" || entry.status === "ok";
                const isAction = entry.status === "action_needed" || entry.status === "warning";
                return (
                  <div
                    key={entry.id || idx}
                    className="p-3 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-navy-950 flex items-start justify-between gap-4"
                  >
                    <div>
                      <div className="text-xs font-semibold text-slate-900 dark:text-white">
                        {entry.item || entry.label}
                      </div>
                      {entry.detail && (
                        <div className="text-xs text-slate-500 mt-0.5">{entry.detail}</div>
                      )}
                    </div>
                    <span
                      className={`px-2 py-0.5 text-[11px] font-semibold rounded-full shrink-0 ${
                        isPass
                          ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400"
                          : isAction
                          ? "bg-amber-500/15 text-amber-600 dark:text-amber-400"
                          : "bg-cyan-500/15 text-cyan-600 dark:text-cyan-neon"
                      }`}
                    >
                      {entry.status === "action_needed" ? "ACTION NEEDED" : entry.status.toUpperCase()}
                    </span>
                  </div>
                );
              })}
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-navy-900 p-5 space-y-3">
            <h2 className="text-sm font-bold text-slate-900 dark:text-white">
              Google Search Console &amp; GA4 Setup Variables
            </h2>
            <p className="text-xs text-slate-600 dark:text-slate-400">
              Add these environment variables in your frontend hosting provider (Vercel/Render) and redeploy. Private customer filenames, addresses, order IDs, and PDF contents are automatically stripped before any analytics event is sent.
            </p>
            <pre className="p-3.5 rounded-lg bg-slate-900 text-slate-100 text-xs overflow-x-auto">
{`NEXT_PUBLIC_SITE_URL=https://labelcropper.prayxis.in
NEXT_PUBLIC_GSC_VERIFICATION=<your-google-site-verification-token>
NEXT_PUBLIC_GA_MEASUREMENT_ID=G-XXXXXXXXXX`}
            </pre>
          </div>
        </div>
      )}
    </div>
  );
}
