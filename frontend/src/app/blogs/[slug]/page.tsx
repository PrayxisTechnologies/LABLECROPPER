import React from "react";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Header } from "@/components/Header";
import { Footer } from "@/components/Footer";
import { BLOG_POSTS } from "@/lib/blogs";
import { getAllPublishedBlogs, getPublishedBlogBySlug } from "@/lib/seo-blogs-api";

export const revalidate = 60;

interface Props {
  params: Promise<{ slug: string }> | { slug: string };
}

export async function generateStaticParams() {
  return BLOG_POSTS.map((post) => ({
    slug: post.slug,
  }));
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const resolved = await Promise.resolve(params);
  const post = await getPublishedBlogBySlug(resolved.slug);
  if (!post) {
    return { title: "Article Not Found" };
  }

  const canonicalUrl = `/blogs/${post.slug}`;
  return {
    title: post.seoTitle || post.title,
    description: post.excerpt,
    keywords: post.keywords,
    alternates: {
      canonical: canonicalUrl,
    },
    openGraph: {
      title: post.seoTitle || post.title,
      description: post.excerpt,
      type: "article",
      url: canonicalUrl,
      publishedTime: post.date,
      modifiedTime: post.updatedAt || post.date,
      authors: [post.author],
    },
    twitter: {
      card: "summary_large_image",
      title: post.seoTitle || post.title,
      description: post.excerpt,
    },
  };
}

function renderInlineMarkdown(text: string): React.ReactNode[] {
  const parts: React.ReactNode[] = [];
  const pattern = /(\[([^\]]+)\]\(([^)]+)\)|\*\*([^*]+)\*\*|`([^`]+)`)/g;
  let lastIdx = 0;
  let match: RegExpExecArray | null;
  let keyIdx = 0;

  while ((match = pattern.exec(text)) !== null) {
    if (match.index > lastIdx) {
      parts.push(text.slice(lastIdx, match.index));
    }
    if (match[2] && match[3]) {
      const href = match[3];
      const isInternal = href.startsWith("/");
      parts.push(
        isInternal ? (
          <Link
            key={`lnk-${keyIdx++}`}
            href={href}
            className="text-cyan-600 dark:text-cyan-neon font-semibold hover:underline"
          >
            {match[2]}
          </Link>
        ) : (
          <a
            key={`ext-${keyIdx++}`}
            href={href}
            target="_blank"
            rel="noopener noreferrer"
            className="text-cyan-600 dark:text-cyan-neon font-semibold hover:underline"
          >
            {match[2]}
          </a>
        )
      );
    } else if (match[4]) {
      parts.push(
        <strong key={`b-${keyIdx++}`} className="text-slate-900 dark:text-white font-semibold">
          {match[4]}
        </strong>
      );
    } else if (match[5]) {
      parts.push(
        <code
          key={`c-${keyIdx++}`}
          className="px-1.5 py-0.5 rounded bg-slate-100 dark:bg-navy-800 font-mono text-xs text-cyan-700 dark:text-cyan-300"
        >
          {match[5]}
        </code>
      );
    }
    lastIdx = match.index + match[0].length;
  }

  if (lastIdx < text.length) {
    parts.push(text.slice(lastIdx));
  }
  return parts;
}

export default async function BlogPostPage({ params }: Props) {
  const resolved = await Promise.resolve(params);
  const [post, allPosts] = await Promise.all([
    getPublishedBlogBySlug(resolved.slug),
    getAllPublishedBlogs(),
  ]);

  if (!post) {
    notFound();
  }

  const siteUrl = process.env.NEXT_PUBLIC_SITE_URL || "https://labelcropper.prayxis.in";
  const articleUrl = `${siteUrl}/blogs/${post.slug}`;
  const relatedPosts = allPosts
    .filter((p) => p.slug !== post.slug)
    .sort((a, b) => (a.category === post.category ? -1 : 1) - (b.category === post.category ? -1 : 1))
    .slice(0, 3);

  const schemaGraph: Record<string, unknown>[] = [
    {
      "@type": "Article",
      headline: post.title,
      description: post.excerpt,
      author: {
        "@type": "Organization",
        name: post.author || "Prayxis Technologies",
      },
      publisher: {
        "@type": "Organization",
        name: "Prayxis Technologies",
        url: siteUrl,
      },
      mainEntityOfPage: {
        "@type": "WebPage",
        "@id": articleUrl,
      },
      datePublished: post.date,
      dateModified: post.updatedAt || post.date,
    },
    {
      "@type": "BreadcrumbList",
      itemListElement: [
        { "@type": "ListItem", position: 1, name: "Home", item: `${siteUrl}/` },
        { "@type": "ListItem", position: 2, name: "Blogs", item: `${siteUrl}/blogs` },
        { "@type": "ListItem", position: 3, name: post.title, item: articleUrl },
      ],
    },
  ];

  if (post.faqs && post.faqs.length > 0) {
    schemaGraph.push({
      "@type": "FAQPage",
      mainEntity: post.faqs.map((faq) => ({
        "@type": "Question",
        name: faq.question,
        acceptedAnswer: {
          "@type": "Answer",
          text: faq.answer,
        },
      })),
    });
  }

  const jsonLd = {
    "@context": "https://schema.org",
    "@graph": schemaGraph,
  };

  return (
    <div className="min-h-screen bg-slate-50 dark:bg-navy-900 text-slate-900 dark:text-white flex flex-col justify-between transition-colors duration-200">
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd) }}
      />
      <Header />

      <main className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 py-12 space-y-8 w-full flex-1">
        {/* Breadcrumb Navigation */}
        <nav aria-label="Breadcrumb" className="flex items-center space-x-2 text-xs text-slate-500 dark:text-slate-400">
          <Link href="/" className="hover:text-cyan-600 dark:hover:text-cyan-neon transition-colors">Home</Link>
          <span>/</span>
          <Link href="/blogs" className="hover:text-cyan-600 dark:hover:text-cyan-neon transition-colors">Blogs</Link>
          <span>/</span>
          <span className="text-slate-800 dark:text-slate-200 truncate">{post.title}</span>
        </nav>

        {/* Article Header */}
        <header className="space-y-4 border-b border-slate-200 dark:border-navy-700/60 pb-6">
          <div className="flex flex-wrap items-center gap-2.5 text-xs text-slate-500 dark:text-slate-400">
            <span className="px-2.5 py-1 rounded-md bg-cyan-50 dark:bg-cyan-neon/15 text-cyan-600 dark:text-cyan-neon border border-cyan-200 dark:border-cyan-neon/30 font-semibold">
              {post.category}
            </span>
            <span>•</span>
            <span>{post.readTime}</span>
            <span>•</span>
            <span>Updated {post.updatedAt || post.date}</span>
            <span>•</span>
            <span>By {post.author}</span>
          </div>

          <h1 className="text-2xl sm:text-4xl font-extrabold text-slate-900 dark:text-white leading-tight">
            {post.title}
          </h1>

          <p className="text-sm sm:text-base text-slate-600 dark:text-slate-300 leading-relaxed italic bg-white dark:bg-navy-850/60 p-4 rounded-xl border border-slate-200 dark:border-navy-700/50 shadow-sm dark:shadow-none">
            {post.excerpt}
          </p>
        </header>

        {/* Article Body */}
        <article className="max-w-none space-y-5 text-slate-700 dark:text-slate-200 text-sm sm:text-base leading-relaxed">
          {post.content.split("\n\n").map((block, i) => {
            const trimmed = block.trim();
            if (!trimmed) return null;

            if (trimmed.startsWith("## ")) {
              return (
                <h2 key={i} className="text-xl sm:text-2xl font-bold text-slate-900 dark:text-white pt-4 pb-1 border-b border-slate-200 dark:border-navy-800">
                  {trimmed.replace("## ", "")}
                </h2>
              );
            }
            if (trimmed.startsWith("### ")) {
              const lines = trimmed.split("\n");
              const headingText = lines[0].replace("### ", "");
              const bodyLines = lines.slice(1).filter((l) => l.trim());
              return (
                <div key={i} className="space-y-2">
                  <h3 className="text-lg sm:text-xl font-bold text-cyan-600 dark:text-cyan-neon pt-3 pb-1">
                    {headingText}
                  </h3>
                  {bodyLines.length > 0 && (
                    <ul className="list-disc list-inside space-y-1.5 text-slate-600 dark:text-slate-300 pl-2">
                      {bodyLines.map((bl, idx) => (
                        <li key={idx} className="leading-relaxed">
                          {renderInlineMarkdown(bl.replace(/^(-\s+|\d+\.\s+)/, ""))}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              );
            }
            if (trimmed.startsWith("---")) {
              return <hr key={i} className="border-slate-200 dark:border-navy-700/60 my-6" />;
            }
            if (trimmed.startsWith("|") && trimmed.includes("\n|")) {
              const rows = trimmed
                .split("\n")
                .map((r) => r.trim())
                .filter((r) => r.startsWith("|") && !/^\|[\s\-:|]+\|$/.test(r));
              if (rows.length >= 2) {
                const headers = rows[0].split("|").slice(1, -1).map((c) => c.trim());
                const bodyRows = rows.slice(1).map((r) => r.split("|").slice(1, -1).map((c) => c.trim()));
                return (
                  <div key={i} className="overflow-x-auto rounded-xl border border-slate-200 dark:border-navy-700">
                    <table className="w-full text-left border-collapse text-xs sm:text-sm">
                      <thead className="bg-slate-100 dark:bg-navy-850 text-slate-900 dark:text-white font-bold">
                        <tr>
                          {headers.map((h, hi) => (
                            <th key={hi} className="p-3 border-b border-slate-200 dark:border-navy-700">
                              {h}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-200 dark:divide-navy-800 bg-white dark:bg-navy-900/50">
                        {bodyRows.map((row, ri) => (
                          <tr key={ri}>
                            {row.map((cell, ci) => (
                              <td key={ci} className="p-3 text-slate-700 dark:text-slate-300">
                                {renderInlineMarkdown(cell)}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                );
              }
            }
            if (trimmed.startsWith("- ")) {
              const items = trimmed.split("\n").filter((l) => l.trim().startsWith("- "));
              return (
                <ul key={i} className="list-disc list-inside space-y-2 text-slate-600 dark:text-slate-300 pl-2">
                  {items.map((it, idx) => (
                    <li key={idx} className="leading-relaxed">
                      {renderInlineMarkdown(it.replace(/^- /, ""))}
                    </li>
                  ))}
                </ul>
              );
            }
            if (/^\d+\. /.test(trimmed)) {
              const items = trimmed.split("\n").filter((l) => /^\d+\. /.test(l.trim()));
              return (
                <ol key={i} className="list-decimal list-inside space-y-2 text-slate-600 dark:text-slate-300 pl-2">
                  {items.map((it, idx) => (
                    <li key={idx} className="leading-relaxed">
                      {renderInlineMarkdown(it.trim().replace(/^\d+\. /, ""))}
                    </li>
                  ))}
                </ol>
              );
            }

            return (
              <p key={i} className="leading-relaxed text-slate-600 dark:text-slate-300">
                {renderInlineMarkdown(trimmed)}
              </p>
            );
          })}
        </article>

        {/* Article FAQs */}
        {post.faqs && post.faqs.length > 0 && (
          <section className="space-y-4 pt-4">
            <h2 className="text-xl font-bold text-slate-900 dark:text-white">
              Frequently Asked Questions
            </h2>
            <div className="space-y-3">
              {post.faqs.map((faq, idx) => (
                <div
                  key={idx}
                  className="p-4 rounded-xl bg-white dark:bg-navy-850/70 border border-slate-200 dark:border-navy-700/70 space-y-1.5"
                >
                  <h3 className="text-sm sm:text-base font-bold text-slate-900 dark:text-white">
                    {faq.question}
                  </h3>
                  <p className="text-xs sm:text-sm text-slate-600 dark:text-slate-300 leading-relaxed">
                    {faq.answer}
                  </p>
                </div>
              ))}
            </div>
          </section>
        )}

        {/* Tool CTA Bar */}
        <div className="p-6 rounded-2xl bg-gradient-to-r from-cyan-50 via-purple-50 to-white dark:from-cyan-neon/10 dark:via-purple-brand/10 dark:to-navy-850 border border-cyan-200 dark:border-cyan-neon/30 flex flex-col sm:flex-row items-center justify-between gap-4 mt-8 shadow-sm dark:shadow-none">
          <div>
            <h2 className="font-bold text-slate-900 dark:text-white text-base">
              Ready to crop your 4×6 shipping labels?
            </h2>
            <p className="text-xs text-slate-600 dark:text-slate-300">
              Free online Meesho, Flipkart &amp; Snapdeal vector label cropper with SKU &amp; courier sorting.
            </p>
          </div>
          <div className="flex flex-wrap gap-2 shrink-0">
            <Link
              href="/meesho-label-cropper"
              className="px-4 py-2.5 rounded-xl bg-gradient-to-r from-cyan-neon to-purple-brand text-navy-950 font-bold text-xs shadow-glow hover:brightness-110 transition-all"
            >
              Meesho Cropper
            </Link>
            <Link
              href="/flipkart-label-cropper"
              className="px-4 py-2.5 rounded-xl bg-white dark:bg-navy-900 border border-slate-300 dark:border-navy-700 text-slate-900 dark:text-white font-bold text-xs hover:border-cyan-500 transition-all"
            >
              Flipkart Cropper
            </Link>
          </div>
        </div>

        {/* Related Articles */}
        {relatedPosts.length > 0 && (
          <section className="space-y-4 pt-6 border-t border-slate-200 dark:border-navy-800">
            <h2 className="text-lg font-bold text-slate-900 dark:text-white">
              Related Fulfillment Guides
            </h2>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              {relatedPosts.map((rp) => (
                <Link
                  key={rp.slug}
                  href={`/blogs/${rp.slug}`}
                  className="p-4 rounded-xl bg-white dark:bg-navy-850/70 border border-slate-200 dark:border-navy-700/70 hover:border-cyan-500/60 transition-all space-y-2"
                >
                  <span className="text-[10px] font-bold uppercase text-cyan-600 dark:text-cyan-neon">
                    {rp.category}
                  </span>
                  <h3 className="text-sm font-bold text-slate-900 dark:text-white leading-snug line-clamp-2">
                    {rp.title}
                  </h3>
                  <p className="text-xs text-slate-500 dark:text-slate-400 line-clamp-2">
                    {rp.excerpt}
                  </p>
                </Link>
              ))}
            </div>
          </section>
        )}
      </main>

      <Footer />
    </div>
  );
}
