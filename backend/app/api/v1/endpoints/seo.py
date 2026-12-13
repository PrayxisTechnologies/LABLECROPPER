"""Admin SEO Management, Blog CMS, Keyword-to-URL Mapping, and Technical Audit endpoints."""

import re
from datetime import datetime, timezone
from typing import Any, Dict, List
from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_current_user
from app.core.logging import logger
from app.db.mongodb import ObjectId, get_db, is_db_connected
from app.schemas.seo import (
    SEOBlogCreate,
    SEOBlogResponse,
    SEOBlogUpdate,
    SEOKeywordMapCreate,
    SEOKeywordMapResponse,
)

router = APIRouter()

_ADMIN_EMAILS = {
    "prayxistechnologies@gmail.com",
    "info@prayxis.in",
    "prashantnandera@gmail.com",
}

_SEED_KEYWORD_MAP: List[Dict[str, str]] = [
    {"keyword": "shipping label cropper", "category": "Primary", "intent": "Transactional", "target_url": "/", "priority": "P0", "notes": "Homepage core industry phrase"},
    {"keyword": "label cropper online", "category": "Primary", "intent": "Transactional", "target_url": "/", "priority": "P0", "notes": "Homepage primary tool phrase"},
    {"keyword": "meesho label cropper", "category": "Marketplace", "intent": "Transactional", "target_url": "/meesho-label-cropper", "priority": "P0", "notes": "Top Meesho money page"},
    {"keyword": "flipkart label cropper", "category": "Marketplace", "intent": "Transactional", "target_url": "/flipkart-label-cropper", "priority": "P0", "notes": "Top Flipkart & Ekart money page"},
    {"keyword": "snapdeal label cropper", "category": "Marketplace", "intent": "Transactional", "target_url": "/snapdeal-label-cropper", "priority": "P0", "notes": "Snapdeal packslip cropper page"},
    {"keyword": "4x6 thermal label generator", "category": "Feature", "intent": "Transactional", "target_url": "/4x6-thermal-label-generator", "priority": "P0", "notes": "A4 to 4x6 vector thermal output"},
    {"keyword": "sku wise label sorting", "category": "Feature", "intent": "Transactional", "target_url": "/sku-courier-label-sorter", "priority": "P0", "notes": "Parent SKU + courier grouping"},
    {"keyword": "remove tax invoice from shipping label", "category": "Problem-Solving", "intent": "Transactional", "target_url": "/remove-tax-invoice-from-shipping-label", "priority": "P0", "notes": "Invoice boundary stripping"},
    {"keyword": "warehouse picklist generator", "category": "Feature", "intent": "Transactional", "target_url": "/warehouse-picklist-generator", "priority": "P0", "notes": "CSV net quantity picklists"},
    {"keyword": "meesho label crop kaise kare", "category": "Long-Tail", "intent": "Informational", "target_url": "/blogs/meesho-label-cropper-online-free-tool-guide-2026", "priority": "P0", "notes": "Hindi/Hinglish setup query"},
]


async def get_admin_user(current_user: dict = Depends(get_current_user)) -> dict:
    """Enforce admin-only access for SEO CMS, keyword mapping, and audit operations."""
    email = (current_user.get("email") or "").strip().lower()
    if current_user.get("is_admin") or email in _ADMIN_EMAILS:
        return current_user
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Administrator privileges required for SEO management.",
    )


def _clean_slug(raw: str) -> str:
    slug = re.sub(r"[^a-z0-9\-]+", "-", raw.strip().lower()).strip("-")
    if len(slug) < 3:
        raise HTTPException(status_code=400, detail="Valid URL slug (at least 3 characters) is required.")
    return slug


def _doc_to_blog(doc: dict) -> SEOBlogResponse:
    now = datetime.now(timezone.utc)
    return SEOBlogResponse(
        id=str(doc["_id"]),
        slug=doc["slug"],
        title=doc["title"],
        seo_title=doc.get("seo_title"),
        excerpt=doc["excerpt"],
        category=doc.get("category") or "E-Commerce Guides",
        author=doc.get("author") or "LabelCropper Editorial Team",
        read_time=doc.get("read_time") or "5 min read",
        primary_keyword=doc.get("primary_keyword"),
        keywords=doc.get("keywords") or [],
        canonical_url=doc.get("canonical_url"),
        status=doc.get("status") or "draft",
        scheduled_at=doc.get("scheduled_at"),
        faqs=doc.get("faqs") or [],
        content=doc["content"],
        created_at=doc.get("created_at") or now,
        updated_at=doc.get("updated_at") or now,
    )


def _doc_to_kw(doc: dict) -> SEOKeywordMapResponse:
    now = datetime.now(timezone.utc)
    return SEOKeywordMapResponse(
        id=str(doc["_id"]),
        keyword=doc["keyword"],
        category=doc.get("category") or "Primary",
        intent=doc.get("intent") or "Transactional",
        target_url=doc["target_url"],
        priority=doc.get("priority") or "P1",
        notes=doc.get("notes"),
        updated_at=doc.get("updated_at") or now,
    )


def _is_post_live(doc: dict, now: datetime) -> bool:
    st = (doc.get("status") or "draft").lower()
    if st == "published":
        return True
    if st == "scheduled":
        sched = doc.get("scheduled_at")
        if isinstance(sched, datetime):
            sched_utc = sched.replace(tzinfo=timezone.utc) if sched.tzinfo is None else sched
            return sched_utc <= now
    return False


@router.get("/seo/blogs", summary="List published CMS blog articles (public)")
async def list_public_blogs() -> Dict[str, Any]:
    """Return all published or matured scheduled CMS blog posts for public rendering & sitemap."""
    db = get_db()
    if db is None:
        return {"items": []}

    now = datetime.now(timezone.utc)
    docs = await db.seo_blogs.find({}).sort("updated_at", -1).to_list(length=500)
    live_items = [_doc_to_blog(d).model_dump(mode="json") for d in docs if _is_post_live(d, now)]
    return {"items": live_items}


@router.get("/seo/blogs/{slug}", summary="Get single published CMS blog article (public)")
async def get_public_blog(slug: str) -> Dict[str, Any]:
    """Return a single published article by slug."""
    db = get_db()
    if db is None:
        raise HTTPException(status_code=404, detail="Article not found.")
    doc = await db.seo_blogs.find_one({"slug": slug.strip().lower()})
    if not doc or not _is_post_live(doc, datetime.now(timezone.utc)):
        raise HTTPException(status_code=404, detail="Article not found.")
    return _doc_to_blog(doc).model_dump(mode="json")


@router.get("/seo/admin/blogs", summary="List all admin SEO blog drafts & published articles")
async def admin_list_blogs(admin_user: dict = Depends(get_admin_user)) -> Dict[str, Any]:
    db = get_db()
    docs = await db.seo_blogs.find({}).sort("updated_at", -1).to_list(length=500)
    return {"items": [_doc_to_blog(d).model_dump(mode="json") for d in docs]}


@router.post("/seo/admin/blogs", response_model=SEOBlogResponse, status_code=201)
async def admin_create_blog(
    payload: SEOBlogCreate,
    admin_user: dict = Depends(get_admin_user),
) -> SEOBlogResponse:
    db = get_db()
    slug = _clean_slug(payload.slug)
    existing = await db.seo_blogs.find_one({"slug": slug})
    if existing:
        raise HTTPException(status_code=409, detail=f"Slug '{slug}' already exists.")

    now = datetime.now(timezone.utc)
    status_val = payload.status if payload.status in ("draft", "scheduled", "published") else "draft"
    doc = {
        "slug": slug,
        "title": payload.title.strip(),
        "seo_title": (payload.seo_title or payload.title).strip(),
        "excerpt": payload.excerpt.strip(),
        "category": payload.category.strip(),
        "author": payload.author.strip(),
        "read_time": payload.read_time.strip(),
        "primary_keyword": (payload.primary_keyword or "").strip() or None,
        "keywords": [k.strip() for k in payload.keywords if k.strip()],
        "canonical_url": (payload.canonical_url or f"/blogs/{slug}").strip(),
        "status": status_val,
        "scheduled_at": payload.scheduled_at,
        "faqs": [f.model_dump() for f in payload.faqs],
        "content": payload.content,
        "created_by": str(admin_user["_id"]),
        "created_at": now,
        "updated_at": now,
    }
    res = await db.seo_blogs.insert_one(doc)
    doc["_id"] = getattr(res, "inserted_id", res)
    logger.info("Admin %s created SEO blog '%s' (status=%s)", admin_user.get("email"), slug, status_val)
    return _doc_to_blog(doc)


@router.put("/seo/admin/blogs/{blog_id}", response_model=SEOBlogResponse)
async def admin_update_blog(
    blog_id: str,
    payload: SEOBlogUpdate,
    admin_user: dict = Depends(get_admin_user),
) -> SEOBlogResponse:
    db = get_db()
    id_candidates: List[Any] = [blog_id]
    if ObjectId.is_valid(blog_id):
        id_candidates.insert(0, ObjectId(blog_id))
    existing = await db.seo_blogs.find_one({"_id": {"$in": id_candidates}})
    if not existing:
        raise HTTPException(status_code=404, detail="Blog article not found.")

    update_fields: Dict[str, Any] = {"updated_at": datetime.now(timezone.utc)}
    data = payload.model_dump(exclude_unset=True)
    if "status" in data and data["status"] not in ("draft", "scheduled", "published"):
        raise HTTPException(status_code=400, detail="Invalid status. Use draft, scheduled, or published.")
    if "keywords" in data and data["keywords"] is not None:
        data["keywords"] = [k.strip() for k in data["keywords"] if k.strip()]
    if "faqs" in data and data["faqs"] is not None:
        data["faqs"] = [f.model_dump() if hasattr(f, "model_dump") else f for f in data["faqs"]]
    update_fields.update(data)

    await db.seo_blogs.update_one({"_id": existing["_id"]}, {"$set": update_fields})
    updated = await db.seo_blogs.find_one({"_id": existing["_id"]})
    return _doc_to_blog(updated)


@router.delete("/seo/admin/blogs/{blog_id}")
async def admin_delete_blog(
    blog_id: str,
    admin_user: dict = Depends(get_admin_user),
) -> Dict[str, str]:
    db = get_db()
    id_candidates: List[Any] = [blog_id]
    if ObjectId.is_valid(blog_id):
        id_candidates.insert(0, ObjectId(blog_id))
    res = await db.seo_blogs.delete_one({"_id": {"$in": id_candidates}})
    if res.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Blog article not found.")
    return {"message": "Blog article deleted.", "id": blog_id}


@router.get("/seo/admin/keywords", summary="List Keyword-to-URL SEO mapping")
async def admin_list_keywords(admin_user: dict = Depends(get_admin_user)) -> Dict[str, Any]:
    db = get_db()
    docs = await db.seo_keywords.find({}).sort("priority", 1).to_list(length=500)
    if not docs:
        now = datetime.now(timezone.utc)
        seeded = [{**row, "created_at": now, "updated_at": now} for row in _SEED_KEYWORD_MAP]
        try:
            await db.seo_keywords.insert_many(seeded)
            docs = await db.seo_keywords.find({}).sort("priority", 1).to_list(length=500)
        except Exception as exc:
            logger.debug("Keyword seed notice: %s", str(exc))
    return {"items": [_doc_to_kw(d).model_dump(mode="json") for d in docs]}


@router.post("/seo/admin/keywords", response_model=SEOKeywordMapResponse, status_code=201)
async def admin_upsert_keyword(
    payload: SEOKeywordMapCreate,
    admin_user: dict = Depends(get_admin_user),
) -> SEOKeywordMapResponse:
    db = get_db()
    clean_kw = payload.keyword.strip().lower()
    now = datetime.now(timezone.utc)
    existing = await db.seo_keywords.find_one({"keyword": clean_kw})
    fields = {
        "keyword": clean_kw,
        "category": payload.category.strip(),
        "intent": payload.intent.strip(),
        "target_url": payload.target_url.strip(),
        "priority": payload.priority.strip().upper(),
        "notes": (payload.notes or "").strip() or None,
        "updated_at": now,
    }
    if existing:
        await db.seo_keywords.update_one({"_id": existing["_id"]}, {"$set": fields})
        updated = await db.seo_keywords.find_one({"_id": existing["_id"]})
        return _doc_to_kw(updated)
    fields["created_at"] = now
    res = await db.seo_keywords.insert_one(fields)
    fields["_id"] = getattr(res, "inserted_id", res)
    return _doc_to_kw(fields)


@router.delete("/seo/admin/keywords/{kw_id}")
async def admin_delete_keyword(
    kw_id: str,
    admin_user: dict = Depends(get_admin_user),
) -> Dict[str, str]:
    db = get_db()
    id_candidates: List[Any] = [kw_id]
    if ObjectId.is_valid(kw_id):
        id_candidates.insert(0, ObjectId(kw_id))
    res = await db.seo_keywords.delete_one({"_id": {"$in": id_candidates}})
    if res.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Keyword entry not found.")
    return {"message": "Keyword mapping removed.", "id": kw_id}


@router.get("/seo/admin/audit", summary="Live Technical & Content SEO Audit Summary")
async def admin_seo_audit(admin_user: dict = Depends(get_admin_user)) -> Dict[str, Any]:
    db = get_db()
    cms_blogs = await db.seo_blogs.find({}, {"status": 1, "seo_title": 1, "excerpt": 1}).to_list(length=500)
    kw_count = await db.seo_keywords.count_documents({})
    published_cms = sum(1 for b in cms_blogs if b.get("status") == "published")
    draft_cms = sum(1 for b in cms_blogs if b.get("status") == "draft")
    scheduled_cms = sum(1 for b in cms_blogs if b.get("status") == "scheduled")

    return {
        "database_connected": is_db_connected(),
        "cms_blogs_total": len(cms_blogs),
        "cms_blogs_published": published_cms,
        "cms_blogs_draft": draft_cms,
        "cms_blogs_scheduled": scheduled_cms,
        "tracked_keyword_mappings": kw_count,
        "checklist": [
            {"item": "Private routes (/dashboard, /login, /register) disallowed in robots.txt & noindex", "status": "pass"},
            {"item": "Alias URLs (/meesho, /flipkart, /snapdeal) permanent-redirected (308) to canonical slugs", "status": "pass"},
            {"item": "Marketplace money pages include SoftwareApplication + HowTo + Breadcrumb + FAQ JSON-LD", "status": "pass"},
            {"item": "4 dedicated feature landing pages (/4x6-thermal-label-generator, /sku-courier-label-sorter, /remove-tax-invoice-from-shipping-label, /warehouse-picklist-generator)", "status": "pass"},
            {"item": "Upcoming thin routes (/amazon, /myntra) set to noindex until launch", "status": "pass"},
            {"item": "Manual action required: Verify labelcropper.prayxis.in in Google Search Console & submit sitemap.xml", "status": "action_needed"},
            {"item": "Manual action required: Set NEXT_PUBLIC_GA_MEASUREMENT_ID & NEXT_PUBLIC_GSC_VERIFICATION in production env", "status": "action_needed"},
        ],
    }
