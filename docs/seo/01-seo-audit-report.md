# LabelFlow (LabelCropper) — Complete Technical & On-Page SEO Audit

**Audit Date:** 2026-12-13  
**Primary Domain Configured:** `https://labelcropper.prayxis.in` (`NEXT_PUBLIC_SITE_URL` default)  
**Brand Names Observed:** LabelFlow / LabelCropper by Prayxis Technologies  

---

## 1. Live Google Index & Domain Equity Findings

| Domain / Property | Live Google Search Check (`search_web`) | Risk / Opportunity |
|---|---|---|
| `site:labelcropper.prayxis.in` | **0 pages indexed** ("subdomain does not appear to be an active or indexed page") | Must verify property in Google Search Console, submit `sitemap.xml`, request indexing on money pages, and link from `prayxis.in`. |
| `prayxis.in` | Indexed for "Prayxis Foundation — Virtual Internships & Engineering Courses" | Root domain topical authority is education, not e-commerce logistics. Internal contextual links + strong standalone topical clusters on `labelcropper.prayxis.in` are required. |
| `site:lablecropper.in` | **Actively indexed** for Meesho, Flipkart & Amazon shipping label cropping | Appears in `backend/.env` `ALLOWED_CORS_ORIGINS` and `backend/app/main.py` CORS list. **Action Required:** Owner must confirm whether `lablecropper.in` is owned by Prayxis. Never run identical un-canonicalized sites on two domains simultaneously — consolidate via canonical or 301 only after verifying domain ownership & Search Console traffic. |

---

## 2. Codebase SEO Issues Identified

### Critical Indexing & Crawl Issues
1. **Private / Auth-Gated URL in `sitemap.ts`**: `/dashboard/skus` (`priority: 0.85`) was exposed in `sitemap.xml` and linked from `Header.tsx` and `Footer.tsx` (`"SKU Picklist Generator"`), even though `/dashboard/*` redirects unauthenticated crawlers/users to `/login`.
2. **Duplicate Route Cannibalization**: Both `/meesho` and `/meesho-label-cropper`, `/flipkart` and `/flipkart-label-cropper`, and `/snapdeal` and `/snapdeal-label-cropper` were listed simultaneously in `sitemap.ts` with overlapping metadata.
3. **Thin "Coming Soon" Routes in Sitemap**: `/amazon` and `/myntra` (`"SOON"`) were indexed and included in `sitemap.ts` (`priority: 0.5`), diluting crawl quality until their cropping engines actually ship.
4. **Missing `Disallow` Rules in `robots.ts`**: `/dashboard/`, `/login`, `/register`, `/auth/`, and `/api/` were not disallowed.
5. **Dynamic `lastModified: new Date()` in `sitemap.ts`**: Setting current timestamp on every request reduces Google's trust in `lastmod` signals.

### On-Page & Structured Data Gaps
1. **Over-Reliance on `<meta name="keywords">`**: Google ignores `meta keywords`; ranking requires unique `<title>`, `<h1>`/`<h2>`/`<h3>` hierarchy, body copy depth, internal anchor text, and schema.
2. **Client-Component Wrappers Without Dedicated Metadata**: `/features` (`frontend/src/app/features/page.tsx`) had `"use client"` at top level and therefore exported **zero** `metadata` (`title`, `description`, `canonical`).
3. **Missing Dedicated Feature Landing Pages**: High-commercial-intent queries like `"4x6 thermal label generator"`, `"sku courier label sorter"`, `"remove tax invoice from shipping label"`, and `"warehouse picklist generator"` lacked dedicated public URLs.
4. **Blog System Gaps (`frontend/src/lib/blogs.ts` & `blogs/[slug]/page.tsx`)**:
   - Missing `alternates.canonical`, `Article` JSON-LD, `BreadcrumbList` JSON-LD, FAQ schema support, and related article internal links.
   - Overlapping/duplicated Meesho and Flipkart articles (`how-to-crop-meesho-shipping-labels-4x6-thermal-printer` vs `meesho-label-cropper-online-free-tool-guide-2026` shared verbatim intro lists).
   - Static-only TS array with no MongoDB CMS, draft/published workflow, or admin editor.
5. **Analytics & Search Console Readiness**: No `NEXT_PUBLIC_GSC_VERIFICATION`, `NEXT_PUBLIC_GA_MEASUREMENT_ID`, or privacy-safe funnel event tracking existed.

---

## 3. Remediation Status Summary

All codebase technical SEO, metadata, sitemap, robots, feature landing pages, deduplicated blog CMS, schema markup, privacy-safe GA4 hooks, and Admin SEO Console fixes are implemented in this project upgrade. Manual external verification (Google Search Console DNS verification, GA4 Measurement ID setup, backlink outreach, and post-deploy Lighthouse runs) is documented in `04-editorial-calendar-and-backlink-strategy.md`.
