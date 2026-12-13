# LabelFlow — Keyword Research & Keyword-to-URL SEO Architecture

> **Data Integrity Note:** Paid keyword APIs (Ahrefs, Semrush, Google Ads Keyword Planner) are not connected in this environment. Rather than fabricating search volumes or numeric Keyword Difficulty scores, this architecture classifies observed competitor presence from live Google search checks and maps every distinct intent to one canonical target URL to prevent keyword cannibalization.

---

## 1. Keyword Clusters by Search Intent (Categories A–K)

| Cluster | Category | Target Keywords | Search Intent | Competition (Observed in SERPs) | Recommended Target URL |
|---|---|---|---|---|---|
| **Broad Core Tool** | Primary & Secondary | `shipping label cropper`, `label cropper online`, `free label cropper`, `pdf label cropper`, `bulk label cropper`, `automatic label cropper` | Transactional | High (`ecropper.in`, `elabelcropper.in`, `pdfcropper.in`, `lablecropper.in`) | `/` (Homepage) |
| **Meesho Cropper** | Marketplace (India) | `meesho label cropper`, `meesho shipping label crop 4x6`, `crop meesho label online free`, `valmo courier label sorter`, `shadowfax meesho label` | Transactional | High (`ecropper.in`, `meeship.in`, `ecomsarthi.com`, `pi7.org`) | `/meesho-label-cropper` |
| **Flipkart Cropper** | Marketplace (India) | `flipkart label cropper`, `ekart label cropper`, `crop flipkart label online`, `flipkart shipping label 4x6`, `shopsy label cropper` | Transactional | High (`ecropper.in`, `toollab.in`, `labelsathi.in`, `secureship.in`) | `/flipkart-label-cropper` |
| **Snapdeal Cropper** | Marketplace (India) | `snapdeal label cropper`, `snapdeal shipping label 4x6`, `crop snapdeal label online`, `snapdeal packslip crop 4x6` | Transactional | Medium (`sellerio.in`, `labelinvoice.com`, `ecomsarthi.com`) | `/snapdeal-label-cropper` |
| **Thermal Sizing** | Feature-Specific | `thermal label generator`, `4x6 label generator`, `shipping label pdf converter`, `100x150mm thermal label pdf` | Transactional | High | `/4x6-thermal-label-generator` |
| **SKU & Courier Sort** | Feature-Specific & Emerging | `sku wise label sorting`, `courier wise label sorting`, `valmo label sorter`, `auto sort shipping labels by sku` | Transactional / Commercial | Low–Medium (Strong LabelFlow differentiator) | `/sku-courier-label-sorter` |
| **Invoice Stripping** | Problem-Solving | `remove tax invoice from shipping label`, `crop label without invoice`, `separate gst invoice shipping label pdf` | Transactional / Problem | Medium | `/remove-tax-invoice-from-shipping-label` |
| **Picklist Automation** | Feature-Specific | `warehouse picklist generator`, `generate picklist from shipping labels`, `sku summary csv ecommerce labels` | Transactional | Low (Untapped niche) | `/warehouse-picklist-generator` |
| **Platform Suite** | Commercial Intent | `shipping label cropping software`, `e-commerce shipping label software`, `shipping label processing tool`, `bulk pdf processing` | Commercial Evaluation | Medium | `/features` |
| **Hinglish & How-To** | Long-Tail & Question | `meesho label crop kaise kare`, `meesho 4x6 label print setting`, `why thermal barcode is blurry` | Informational | Low–Medium (`gstwali.in`, `fastlabelcrop.com`) | `/blogs/*` cluster |
| **Future Marketplaces** | Emerging | `amazon easy ship label cropper`, `myntra shipping label cropper` | Future Expansion | High | `/amazon`, `/myntra` (`noindex` until live) |

---

## 2. Anti-Cannibalization Rules

1. **One Canonical URL per Search Intent**:
   - `/meesho` permanently redirects (`308`) to `/meesho-label-cropper`.
   - `/flipkart` permanently redirects (`308`) to `/flipkart-label-cropper`.
   - `/snapdeal` permanently redirects (`308`) to `/snapdeal-label-cropper`.
   - Sitemap ONLY lists the primary canonical slugs.
2. **Never Index Private App Routes**:
   - `/dashboard/*`, `/login`, `/register`, `/auth/*` are blocked in `robots.ts` and omitted from `sitemap.xml`.
3. **Distinct Blog Intents**:
   - Tutorial guides (`how-to-crop-meesho-shipping-labels-4x6-thermal-printer`) target step-by-step setup & Hinglish troubleshooting.
   - Hardware comparisons (`best-thermal-printers-for-ecommerce-sellers-in-india`) target commercial printer research.
   - Sorting & picklists (`how-sku-courier-sorting-saves-time-in-warehouse`) link directly into `/sku-courier-label-sorter` and `/warehouse-picklist-generator`.
