"use client";

import React, { useMemo, useState } from "react";
import Link from "next/link";
import type { BlogPost } from "@/lib/blogs";

export function BlogDirectoryClient({ posts }: { posts: BlogPost[] }) {
  const [selectedCategory, setSelectedCategory] = useState<string>("All");
  const [searchQuery, setSearchQuery] = useState<string>("");

  const categories = useMemo(() => {
    const set = new Set<string>(["All"]);
    for (const p of posts) {
      if (p.category) set.add(p.category);
    }
    return Array.from(set);
  }, [posts]);

  const filteredPosts = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return posts.filter((p) => {
      if (selectedCategory !== "All" && p.category !== selectedCategory) return false;
      if (!q) return true;
      return (
        p.title.toLowerCase().includes(q) ||
        p.excerpt.toLowerCase().includes(q) ||
        (p.keywords || []).some((k) => k.toLowerCase().includes(q))
      );
    });
  }, [posts, selectedCategory, searchQuery]);

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 bg-white dark:bg-navy-850/70 border border-slate-200 dark:border-navy-700/70 rounded-2xl p-3.5">
        <div className="flex flex-wrap gap-2">
          {categories.map((cat) => (
            <button
              key={cat}
              type="button"
              onClick={() => setSelectedCategory(cat)}
              className={`px-3 py-1.5 rounded-xl text-xs font-semibold transition-all cursor-pointer ${
                selectedCategory === cat
                  ? "bg-cyan-500 text-white dark:bg-cyan-neon dark:text-navy-950 font-bold"
                  : "bg-slate-100 dark:bg-navy-900 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-navy-800"
              }`}
            >
              {cat}
            </button>
          ))}
        </div>
        <input
          type="text"
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          placeholder="Search Meesho, Flipkart, printer..."
          className="px-3.5 py-2 rounded-xl bg-slate-50 dark:bg-navy-950 border border-slate-300 dark:border-navy-700 text-xs text-slate-900 dark:text-white focus:outline-none focus:border-cyan-500 min-w-[220px]"
        />
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {filteredPosts.map((post) => (
          <article
            key={post.slug}
            className="p-6 rounded-2xl bg-white dark:bg-navy-850/80 border border-slate-200 dark:border-navy-700/80 hover:border-cyan-500/50 dark:hover:border-cyan-neon/50 transition-all shadow-sm dark:shadow-card flex flex-col justify-between group"
          >
            <div className="space-y-3">
              <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
                <span className="px-2.5 py-1 rounded-md bg-cyan-50 dark:bg-cyan-neon/10 text-cyan-600 dark:text-cyan-neon border border-cyan-200 dark:border-cyan-neon/20 font-semibold">
                  {post.category}
                </span>
                <span>{post.readTime}</span>
              </div>

              <h2 className="text-xl font-bold text-slate-900 dark:text-white group-hover:text-cyan-600 dark:group-hover:text-cyan-neon transition-colors leading-snug">
                <Link href={`/blogs/${post.slug}`}>{post.title}</Link>
              </h2>

              <p className="text-xs sm:text-sm text-slate-600 dark:text-slate-300 leading-relaxed line-clamp-3">
                {post.excerpt}
              </p>
            </div>

            <div className="pt-5 mt-5 border-t border-slate-100 dark:border-navy-700/60 flex items-center justify-between">
              <span className="text-xs text-slate-400">{post.updatedAt || post.date}</span>
              <Link
                href={`/blogs/${post.slug}`}
                className="inline-flex items-center space-x-1.5 text-xs font-bold text-cyan-600 dark:text-cyan-neon hover:text-cyan-700 dark:hover:text-white transition-colors"
              >
                <span>Read Full Article</span>
                <svg className="w-3.5 h-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5">
                  <line x1="5" y1="12" x2="19" y2="12" />
                  <polyline points="12 5 19 12 12 19" />
                </svg>
              </Link>
            </div>
          </article>
        ))}
      </div>
    </div>
  );
}
