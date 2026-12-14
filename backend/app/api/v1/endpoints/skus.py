"""Endpoints for personal SKU database management with tenant isolation."""

import asyncio
import csv
import io
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.logging import logger
from app.db.mongodb import ObjectId, get_db, get_db_epoch, is_db_connected
from app.schemas.sku import (
    SKUConflictCheckRequest,
    SKUConflictCheckResponse,
    SKUImportResult,
    SKUListResponse,
    UserSKUCreate,
    UserSKUResponse,
    UserSKUUpdate,
)

router = APIRouter()

_LINKED_USER_IDS_CACHE: Dict[str, Tuple[int, float, List[Any]]] = {}
_LINKED_USER_IDS_TTL_SECONDS = 60.0
_PRAYXIS_GROUP_EMAILS = (
    "prayxistechnologies@gmail.com",
    "rospackperfumes@gmail.com",
    "info@prayxis.in",
    "prashantnandera@gmail.com",
)
EXCLUDED_LEGACY_SKU_CODES = ["ROSPACK 40M", "DELETED_ROSPACK"]
EXCLUDED_LEGACY_SKU_CODES_SET = {"ROSPACK 40M", "DELETED_ROSPACK"}


def _doc_to_sku_response(doc: dict) -> UserSKUResponse:
    """Format MongoDB document into UserSKUResponse schema with safe legacy defaults."""
    sku_code = (doc.get("sku_code") or "").strip() or "UNKNOWN"
    now = datetime.now(timezone.utc)
    return UserSKUResponse(
        id=str(doc["_id"]),
        user_id=str(doc.get("user_id") or ""),
        sku_code=sku_code,
        product_name=(doc.get("product_name") or sku_code).strip(),
        keywords=[k for k in (doc.get("keywords") or []) if isinstance(k, str)],
        aliases=[a for a in (doc.get("aliases") or []) if isinstance(a, str)],
        priority=int(doc.get("priority") or 0),
        is_active=bool(doc.get("is_active", True)),
        created_at=doc.get("created_at") or now,
        updated_at=doc.get("updated_at") or now,
    )


def _append_id_variants(vals: List[Any], seen: Set[str], raw_id: Any) -> None:
    """Append string and valid ObjectId variants of raw_id without duplicates."""
    sid = str(raw_id or "").strip()
    if not sid or sid in seen:
        return
    seen.add(sid)
    vals.append(sid)
    try:
        if ObjectId.is_valid(sid):
            vals.append(ObjectId(sid))
    except Exception:
        pass


def _get_user_id_values(user_id: str, email: Optional[str] = None) -> List[Any]:
    """Return deduplicated list of string/ObjectId user_id values for single-index $in queries."""
    vals: List[Any] = []
    seen: Set[str] = set()
    _append_id_variants(vals, seen, user_id)

    legacy_ids = (
        "671cc81a1d048f7de7060001",
        "2c0b989c080d1d048f7de706",
        "94fa1942538cbf1df54524c9",
    )
    if str(user_id) in legacy_ids or (
        email and any(x in email.lower() for x in ["prayxis", "rospack", "prashant", "gmail"])
    ):
        for lid in legacy_ids:
            _append_id_variants(vals, seen, lid)
    return vals


async def _resolve_linked_user_id_values(
    db: Any,
    user_id: str,
    email: Optional[str] = None,
) -> List[Any]:
    """Dynamically include all user_id ObjectIds in db.users matching this email/seller group."""
    norm_email = (email or "").strip().lower()
    cache_key = f"{user_id}:{norm_email}"
    now_ts = time.monotonic()
    db_epoch = get_db_epoch()
    cached = _LINKED_USER_IDS_CACHE.get(cache_key)
    if cached and cached[0] == db_epoch and (now_ts - cached[1]) < _LINKED_USER_IDS_TTL_SECONDS:
        return cached[2]

    vals = _get_user_id_values(user_id, email)
    seen: Set[str] = {str(v) for v in vals}

    if db is not None and norm_email:
        try:
            emails_to_match: List[str] = [norm_email]
            if any(x in norm_email for x in ("prayxis", "rospack", "prashant")):
                for ge in _PRAYXIS_GROUP_EMAILS:
                    if ge not in emails_to_match:
                        emails_to_match.append(ge)

            email_regexes = [
                {"email": {"$regex": f"^\\s*{re.escape(em)}\\s*$", "$options": "i"}}
                for em in emails_to_match
            ]
            cursor = db.users.find({"$or": email_regexes}, {"_id": 1, "email": 1})
            matched_users = await asyncio.wait_for(cursor.to_list(length=100), timeout=4.0)
            for u in matched_users:
                _append_id_variants(vals, seen, u.get("_id"))
        except Exception as exc:
            logger.debug("Linked user lookup skipped/failed for %s: %s", norm_email, str(exc))

    _LINKED_USER_IDS_CACHE[cache_key] = (db_epoch, now_ts, vals)
    return vals


async def _resolve_linked_user_clauses(
    db: Any,
    user_id: str,
    email: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Resilient async multi-clause user filter resolving DB-linked IDs dynamically."""
    return [{"user_id": v} for v in await _resolve_linked_user_id_values(db, user_id, email)]


def _sku_id_filter(sku_id: str) -> Dict[str, Any]:
    """Match a document _id stored as either ObjectId or string."""
    candidates: List[Any] = [str(sku_id)]
    try:
        if ObjectId.is_valid(str(sku_id)):
            candidates.insert(0, ObjectId(str(sku_id)))
    except Exception:
        pass
    return {"_id": {"$in": candidates}}


def _get_user_clauses(user_id: str, email: Optional[str] = None) -> List[Dict[str, Any]]:
    """Resilient multi-clause user filter matching string ID, ObjectId, and linked seller accounts."""
    return [{"user_id": v} for v in _get_user_id_values(user_id, email)]


def _merge_str_lists_ci(*lists: List[str]) -> List[str]:
    """Merge multiple string lists deduplicating case-insensitively while preserving clean values."""
    seen: Dict[str, str] = {}
    order: List[str] = []
    for lst in lists:
        for item in lst or []:
            if not isinstance(item, str):
                continue
            cleaned = item.strip()
            if not cleaned:
                continue
            key = cleaned.lower()
            if key not in seen:
                seen[key] = cleaned
                order.append(key)
    return [seen[k] for k in order]


def _collect_inventory_updates_from_duplicates(
    keeper: Dict[str, Any],
    duplicates: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Carry over stock tracking and aggregate deduction counters when collapsing duplicate SKU docs."""
    inv_updates: Dict[str, Any] = {}
    keeper_tracked = bool(keeper.get("track_stock"))
    total_ded_units = int(keeper.get("total_deducted_units") or 0)
    total_ded_orders = int(keeper.get("total_deducted_orders") or 0)

    for dup in duplicates:
        total_ded_units += int(dup.get("total_deducted_units") or 0)
        total_ded_orders += int(dup.get("total_deducted_orders") or 0)
        if not keeper_tracked and dup.get("track_stock"):
            keeper_tracked = True
            inv_updates["track_stock"] = True
            if dup.get("stock_qty") is not None:
                inv_updates["stock_qty"] = int(dup.get("stock_qty") or 0)
            if dup.get("low_stock_threshold") is not None:
                inv_updates["low_stock_threshold"] = int(dup.get("low_stock_threshold") or 10)
            if dup.get("unit"):
                inv_updates["unit"] = dup.get("unit")
            if dup.get("notes") and not keeper.get("notes"):
                inv_updates["notes"] = dup.get("notes")
            if dup.get("last_stock_update_at"):
                inv_updates["last_stock_update_at"] = dup.get("last_stock_update_at")

    if total_ded_units > 0:
        inv_updates["total_deducted_units"] = total_ded_units
    if total_ded_orders > 0:
        inv_updates["total_deducted_orders"] = total_ded_orders
    return inv_updates


async def merge_duplicate_user_skus(
    db: Any,
    user_id: str,
    user_email: Optional[str] = None,
) -> int:
    """Detect and permanently merge any duplicate SKUs sharing the same normalized sku_code."""
    if db is None or not user_id:
        return 0

    user_clauses = await _resolve_linked_user_clauses(db, user_id, user_email)
    try:
        docs = await db.user_skus.find({"$or": user_clauses}).to_list(length=2000)
    except Exception as e:
        logger.warning("Failed scanning user_skus for duplicates: %s", str(e))
        return 0

    groups: Dict[str, List[dict]] = {}
    for d in docs:
        raw_code = (d.get("sku_code") or "").strip()
        if not raw_code:
            continue
        norm_code = re.sub(r"\s+", " ", raw_code).upper()
        groups.setdefault(norm_code, []).append(d)

    merged_groups = 0
    now = datetime.now(timezone.utc)

    for norm_code, group in groups.items():
        if len(group) < 2:
            continue

        # Sort so the richest/tracked/active SKU is chosen as primary keeper
        group.sort(
            key=lambda x: (
                1 if x.get("track_stock") else 0,
                len(x.get("keywords") or []),
                1 if x.get("is_active", True) else 0,
                1 if str(x.get("user_id")) == str(user_id) else 0,
                1 if (x.get("sku_code") or "").strip().isupper() else 0,
            ),
            reverse=True,
        )
        keeper = group[0]
        duplicates = group[1:]

        # Merge keywords, aliases, and inventory tracking cleanly across all duplicate entries
        all_kw_lists = [keeper.get("keywords") or []]
        all_alias_lists = [keeper.get("aliases") or []]
        merged_active = bool(keeper.get("is_active", True))
        max_prio = int(keeper.get("priority", 0) or 0)

        for dup in duplicates:
            dup_code = (dup.get("sku_code") or "").strip()
            all_kw_lists.append(dup.get("keywords") or [])
            if dup_code:
                all_kw_lists.append([dup_code])
            all_alias_lists.append(dup.get("aliases") or [])
            if dup.get("is_active", True):
                merged_active = True
            max_prio = max(max_prio, int(dup.get("priority", 0) or 0))

        inv_updates = _collect_inventory_updates_from_duplicates(keeper, duplicates)
        merged_keywords = _merge_str_lists_ci(*all_kw_lists)
        merged_aliases = _merge_str_lists_ci(*all_alias_lists)

        dup_ids = [d["_id"] for d in duplicates if d.get("_id") is not None]
        if dup_ids:
            try:
                await db.user_skus.delete_many({"_id": {"$in": dup_ids}})
            except Exception as e_del:
                logger.warning("Failed removing duplicate SKU docs for %s: %s", norm_code, str(e_del))
                continue

        clean_keeper_code = re.sub(r"\s+", " ", (keeper.get("sku_code") or norm_code).strip())
        if clean_keeper_code.upper() == norm_code:
            # Normalize uppercase if majority or existing is uppercase, else keep clean uppercase standard
            clean_keeper_code = norm_code

        try:
            await db.user_skus.update_one(
                {"_id": keeper["_id"]},
                {
                    "$set": {
                        "sku_code": clean_keeper_code,
                        "product_name": (keeper.get("product_name") or clean_keeper_code).strip(),
                        "keywords": merged_keywords,
                        "aliases": merged_aliases,
                        "is_active": merged_active,
                        "priority": max_prio,
                        "updated_at": now,
                        **inv_updates,
                    }
                },
            )
            merged_groups += 1
            logger.info(
                "Merged %d duplicate SKU records for '%s' into _id=%s (%d values)",
                len(group),
                clean_keeper_code,
                str(keeper["_id"]),
                len(merged_keywords),
            )
        except Exception as e_upd:
            logger.warning("Failed updating merged keeper SKU %s: %s", clean_keeper_code, str(e_upd))

    return merged_groups


async def sync_user_skus_from_history(db: Any, user_id: str, user_email: Optional[str] = None) -> int:
    """Scan user's processed batch history and master sheet to populate Personal SKU Database."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    user_clauses = await _resolve_linked_user_clauses(db, user_id, user_email)
    synced_skus: Dict[str, List[str]] = {}  # UPPERCASE sku_code -> list of keywords

    # 1. Scan db.processing_jobs
    try:
        cursor = db.processing_jobs.find({"$or": user_clauses})
        async for doc in cursor:
            main_skus = doc.get("main_skus", [])
            job_id = doc.get("job_id")
            if not main_skus and job_id:
                disk_report = Path(settings.STORAGE_DIR) / "jobs" / job_id / "processing_report.json"
                if disk_report.exists():
                    try:
                        with open(disk_report, "r", encoding="utf-8") as rf:
                            rep = json.load(rf)
                            main_skus = rep.get("main_skus", [])
                    except Exception:
                        pass

            for m in main_skus:
                raw_code = (m.get("main_sku") or "").strip()
                code = re.sub(r"\s+", " ", raw_code).upper()
                if code and code not in ("UNMATCHED", "OTHER", "UNKNOWN", "UNKNOWN SKUS"):
                    if code not in synced_skus:
                        synced_skus[code] = [raw_code]
                    for s in m.get("sub_skus", []):
                        sub_code = (s.get("sku") or "").strip()
                        if sub_code and sub_code.upper() != "UNMATCHED":
                            synced_skus[code] = _merge_str_lists_ci(synced_skus[code], [sub_code])
    except Exception as e:
        logger.warning("Error reading processing_jobs for SKU sync: %s", str(e))

    # 2. Also check disk storage for any jobs belonging to this user
    try:
        jobs_dir = Path(settings.STORAGE_DIR) / "jobs"
        if jobs_dir.exists():
            for j_dir in jobs_dir.iterdir():
                if j_dir.is_dir():
                    rep_path = j_dir / "processing_report.json"
                    if rep_path.exists():
                        try:
                            with open(rep_path, "r", encoding="utf-8") as rf:
                                rep = json.load(rf)
                                j_id = rep.get("job_id")
                                if j_id:
                                    j_doc = await db.processing_jobs.find_one({"job_id": j_id, "$or": user_clauses})
                                    if j_doc:
                                        for m in rep.get("main_skus", []):
                                            raw_code = (m.get("main_sku") or "").strip()
                                            code = re.sub(r"\s+", " ", raw_code).upper()
                                            if code and code not in ("UNMATCHED", "OTHER", "UNKNOWN", "UNKNOWN SKUS"):
                                                if code not in synced_skus:
                                                    synced_skus[code] = [raw_code]
                                                for s in m.get("sub_skus", []):
                                                    sub_code = (s.get("sku") or "").strip()
                                                    if sub_code and sub_code.upper() != "UNMATCHED":
                                                        synced_skus[code] = _merge_str_lists_ci(synced_skus[code], [sub_code])
                        except Exception:
                            pass
    except Exception as e:
        logger.warning("Error reading disk jobs for SKU sync: %s", str(e))

    # 3. Scan db.master_sheet_labels
    try:
        m_cursor = db.master_sheet_labels.find({"$or": user_clauses})
        async for m_lbl in m_cursor:
            raw_code = (m_lbl.get("main_sku") or "").strip()
            m_code = re.sub(r"\s+", " ", raw_code).upper()
            v_sku = (m_lbl.get("sku") or "").strip()
            if m_code and m_code not in ("UNMATCHED", "OTHER", "UNKNOWN", "UNKNOWN SKUS"):
                if m_code not in synced_skus:
                    synced_skus[m_code] = [raw_code]
                if v_sku and v_sku.upper() != "UNMATCHED":
                    synced_skus[m_code] = _merge_str_lists_ci(synced_skus[m_code], [v_sku])
    except Exception as e:
        logger.warning("Error reading master_sheet_labels for SKU sync: %s", str(e))

    # 4. Insert only genuinely NEW SKUs across user_clauses (never create duplicates)
    count = 0
    for code, keywords in synced_skus.items():
        existing = await db.user_skus.find_one({
            "$or": user_clauses,
            "sku_code": {"$regex": f"^\\s*{re.escape(code)}\\s*$", "$options": "i"},
        })
        if existing:
            # User's existing catalog SKUs are strictly preserved
            continue
        else:
            await db.user_skus.insert_one({
                "user_id": user_id,
                "sku_code": code,
                "product_name": code,
                "keywords": keywords,
                "aliases": [],
                "priority": 0,
                "is_active": True,
                "created_at": now,
                "updated_at": now,
            })
            count += 1

    return count


@router.get(
    "/skus",
    response_model=SKUListResponse,
    summary="List user's personal SKUs",
    description="Retrieve personal SKUs for the authenticated seller with search and pagination.",
)
async def list_skus(
    search: Optional[str] = Query(default=None, description="Search by SKU code, product title, or keyword"),
    is_active: Optional[bool] = Query(default=None, description="Filter by active status"),
    include_inactive: bool = Query(default=False, description="Include inactive SKUs when is_active is not specified"),
    include_stats: bool = Query(default=False, description="Include catalog summary counts (total, active, inactive, keywords)"),
    page: int = Query(default=1, ge=1, description="Page number"),
    size: int = Query(default=50, ge=1, le=1000, description="Items per page"),
    dedupe: bool = Query(default=False, description="Optionally merge duplicate SKU codes before listing"),
    current_user: dict = Depends(get_current_user),
) -> SKUListResponse:
    """List authenticated user's SKUs with fast indexed queries and tenant isolation."""
    db = get_db()
    if db is None:
        raise HTTPException(status_code=503, detail="Database service unavailable.")

    user_id = str(current_user["_id"])
    user_email = current_user.get("email")

    if dedupe:
        await merge_duplicate_user_skus(db, user_id, user_email)

    user_id_vals = await _resolve_linked_user_id_values(db, user_id, user_email)
    query: Dict[str, Any] = {
        "user_id": {"$in": user_id_vals},
    }
    if is_active is not None:
        query["is_active"] = is_active
    elif not include_inactive:
        query["is_active"] = {"$ne": False}

    if search:
        search_regex = {"$regex": search.strip(), "$options": "i"}
        query["$or"] = [
            {"sku_code": search_regex},
            {"product_name": search_regex},
            {"keywords": search_regex},
            {"aliases": search_regex},
        ]

    skip = (page - 1) * size
    # Fetch one extra row in a single indexed query so common small pages avoid an extra count_documents roundtrip
    cursor = (
        db.user_skus.find(query)
        .sort([("priority", -1), ("updated_at", -1)])
        .skip(skip)
        .limit(size + 1)
    )

    need_separate_stats = include_stats and (
        bool(search) or is_active is not None or not include_inactive or page > 1
    )

    try:
        import time as _time
        t0 = _time.perf_counter()
        if need_separate_stats:
            stats_cursor = (
                db.user_skus.find(
                    {"user_id": {"$in": user_id_vals}},
                    {"sku_code": 1, "is_active": 1, "keywords": 1, "priority": 1, "updated_at": 1},
                )
                .sort([("priority", -1), ("updated_at", -1)])
            )
            docs, stats_docs = await asyncio.wait_for(
                asyncio.gather(
                    cursor.to_list(length=size + 1),
                    stats_cursor.to_list(length=2000),
                ),
                timeout=10.0,
            )
        else:
            docs = await asyncio.wait_for(cursor.to_list(length=size + 1), timeout=10.0)
            stats_docs = None

        has_more = len(docs) > size
        if has_more:
            docs = docs[:size]
            if include_stats and stats_docs is None:
                stats_docs = await asyncio.wait_for(
                    db.user_skus.find(
                        {"user_id": {"$in": user_id_vals}},
                        {"sku_code": 1, "is_active": 1, "keywords": 1, "priority": 1, "updated_at": 1},
                    )
                    .sort([("priority", -1), ("updated_at", -1)])
                    .to_list(length=2000),
                    timeout=8.0,
                )
            total = await asyncio.wait_for(db.user_skus.count_documents(query), timeout=8.0)
        elif page > 1:
            total = await asyncio.wait_for(db.user_skus.count_documents(query), timeout=8.0)
        else:
            total = len(docs)
        logger.info("GET /skus returned %d/%d items in %.1fms", len(docs), total, (_time.perf_counter() - t0) * 1000.0)
    except asyncio.TimeoutError:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="SKU database query timed out. Please retry.",
        )

    def _extract_unique_items(raw_docs: List[dict]) -> Tuple[List[UserSKUResponse], int]:
        out: List[UserSKUResponse] = []
        seen: Set[str] = set()
        raw_cnt = 0
        for d in raw_docs:
            c = re.sub(r"\s+", " ", (d.get("sku_code") or "").strip()).upper()
            if not c or c in EXCLUDED_LEGACY_SKU_CODES_SET:
                continue
            raw_cnt += 1
            if c not in seen:
                seen.add(c)
                out.append(_doc_to_sku_response(d))
        return out, raw_cnt

    items, raw_matched_count = _extract_unique_items(docs)

    # Self-heal hidden duplicate DB documents when spotted and refresh page items so IDs stay exact
    if raw_matched_count > len(items) and not dedupe:
        try:
            merged_cnt = await merge_duplicate_user_skus(db, user_id, user_email)
            if merged_cnt > 0:
                refreshed = await asyncio.wait_for(
                    db.user_skus.find(query)
                    .sort([("priority", -1), ("updated_at", -1)])
                    .skip(skip)
                    .limit(size + 1)
                    .to_list(length=size + 1),
                    timeout=8.0,
                )
                has_more = len(refreshed) > size
                docs = refreshed[:size] if has_more else refreshed
                items, raw_matched_count = _extract_unique_items(docs)
                total = (
                    await asyncio.wait_for(db.user_skus.count_documents(query), timeout=8.0)
                    if (has_more or page > 1)
                    else len(docs)
                )
        except Exception as e_merge:
            logger.debug("Background self-heal merge skipped: %s", str(e_merge))

    # Keep badge total aligned with the deduplicated SKU list
    if page == 1 and not has_more:
        deduped_total = len(items)
    else:
        duplicates_removed = max(0, raw_matched_count - len(items))
        deduped_total = max(len(items), total - duplicates_removed)

    total_skus: Optional[int] = None
    active_count: Optional[int] = None
    inactive_count: Optional[int] = None
    total_keywords: Optional[int] = None
    if include_stats:
        source_docs = stats_docs if stats_docs is not None else docs
        stat_seen: Set[str] = set()
        t_cnt = 0
        a_cnt = 0
        i_cnt = 0
        kw_cnt = 0
        for sdoc in source_docs:
            scode = re.sub(r"\s+", " ", (sdoc.get("sku_code") or "").strip()).upper()
            if not scode or scode in EXCLUDED_LEGACY_SKU_CODES_SET or scode in stat_seen:
                continue
            stat_seen.add(scode)
            t_cnt += 1
            if sdoc.get("is_active", True) is False:
                i_cnt += 1
            else:
                a_cnt += 1
            kws = [k for k in (sdoc.get("keywords") or []) if isinstance(k, str) and k.strip()]
            kw_cnt += len(kws) if kws else 1
        total_skus = t_cnt
        active_count = a_cnt
        inactive_count = i_cnt
        total_keywords = kw_cnt

    return SKUListResponse(
        items=items,
        total=deduped_total,
        page=page,
        size=size,
        total_skus=total_skus,
        active_count=active_count,
        inactive_count=inactive_count,
        total_keywords=total_keywords,
    )


@router.post(
    "/skus/sync-from-jobs",
    summary="Sync SKUs from Processed Jobs",
    description="Scans past processing history and imports all detected SKUs into user's Personal SKU Database.",
)
async def sync_skus_from_jobs(
    current_user: dict = Depends(get_current_user),
):
    """Scan and import all SKUs from previous processed batches into user's Personal SKU Database."""
    db = get_db()
    if db is None:
        raise HTTPException(status_code=503, detail="Database service unavailable.")

    user_id = str(current_user["_id"])
    user_email = current_user.get("email")
    await merge_duplicate_user_skus(db, user_id, user_email)
    count = await sync_user_skus_from_history(db, user_id, user_email)
    return {
        "success": True,
        "synced_count": count,
        "message": f"Successfully synchronized {count} new SKUs from your processing history."
    }


async def check_duplicate_values(
    db: Any,
    user_id: str,
    sku_code: str,
    keywords: List[str],
    aliases: List[str],
    exclude_sku_id: Optional[Any] = None,
    user_email: Optional[str] = None,
) -> Optional[str]:
    """Verify that neither sku_code, nor any keyword/alias overlaps with existing active SKUs of this user.

    Returns error message if duplicate value found across different SKUs, else None.
    """
    user_filter = await _resolve_linked_user_clauses(db, user_id, user_email)

    query: dict = {
        "$or": user_filter,
        "is_active": True,
    }
    if exclude_sku_id:
        try:
            query["_id"] = {"$ne": ObjectId(str(exclude_sku_id))}
        except Exception:
            query["_id"] = {"$ne": str(exclude_sku_id)}

    cursor = db.user_skus.find(query)

    # Collect all items to check (case-insensitively trimmed)
    new_values: Dict[str, str] = {}
    if sku_code and sku_code.strip():
        new_values[sku_code.strip().lower()] = sku_code.strip()
    for k in keywords:
        k_clean = k.strip()
        if k_clean:
            new_values[k_clean.lower()] = k_clean
    for a in aliases:
        a_clean = a.strip()
        if a_clean:
            new_values[a_clean.lower()] = a_clean

    async for doc in cursor:
        if exclude_sku_id and str(doc.get("_id")) == str(exclude_sku_id):
            continue

        other_code = (doc.get("sku_code") or "").strip()
        other_vals: Set[str] = set()
        if other_code:
            other_vals.add(other_code.lower())
        for ok in doc.get("keywords", []):
            if isinstance(ok, str) and ok.strip():
                other_vals.add(ok.strip().lower())
        for oa in doc.get("aliases", []):
            if isinstance(oa, str) and oa.strip():
                other_vals.add(oa.strip().lower())

        for lower_val, display_val in new_values.items():
            if lower_val in other_vals:
                return (
                    f"The value '{display_val}' is already assigned to SKU '{other_code}'. "
                    f"Two SKUs cannot share the same value."
                )

    return None


@router.post(
    "/skus",
    response_model=UserSKUResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new personal SKU",
    description="Add a new SKU with keywords and aliases to the seller's personal database.",
)
async def create_sku(
    payload: UserSKUCreate,
    current_user: dict = Depends(get_current_user),
) -> UserSKUResponse:
    """Create a new SKU with duplicate code detection for current user."""
    db = get_db()
    if db is None:
        raise HTTPException(status_code=503, detail="Database service unavailable.")

    user_id = str(current_user["_id"])
    user_email = current_user.get("email")
    user_clauses = await _resolve_linked_user_clauses(db, user_id, user_email)

    sku_code_clean = payload.sku_code.strip()

    # Clean keywords and aliases (if none provided, default to the SKU code itself)
    keywords = [k.strip() for k in payload.keywords if k.strip()]
    if not keywords:
        keywords = [sku_code_clean]
    aliases = [a.strip() for a in payload.aliases if a.strip()]

    # First merge any pre-existing duplicates so checks see clean state
    await merge_duplicate_user_skus(db, user_id, user_email)

    # Check for existing SKU with same code (active or inactive, case-insensitive, whitespace-normalized)
    sku_norm = re.sub(r"\s+", " ", sku_code_clean).strip()
    existing = await db.user_skus.find_one({
        "$or": user_clauses,
        "sku_code": {"$regex": f"^\\s*{re.escape(sku_norm)}\\s*$", "$options": "i"},
    })
    if existing:
        existing_name = existing.get("sku_code", sku_code_clean)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"SKU '{sku_code_clean}' already exists (as '{existing_name}')! You cannot create two SKUs with the same name — edit the existing SKU instead.",
        )

    # Validate cross-SKU uniqueness: Two distinct SKUs cannot share the same keyword or code
    conflict_err = await check_duplicate_values(
        db=db,
        user_id=user_id,
        sku_code=sku_code_clean,
        keywords=keywords,
        aliases=aliases,
        user_email=user_email,
    )
    if conflict_err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=conflict_err,
        )

    now = datetime.now(timezone.utc)
    product_name_clean = payload.product_name.strip() if payload.product_name else sku_code_clean

    new_doc = {
        "user_id": user_id,
        "sku_code": sku_code_clean,
        "product_name": product_name_clean,
        "keywords": keywords,
        "aliases": aliases,
        "priority": payload.priority,
        "is_active": payload.is_active,
        "created_at": now,
        "updated_at": now,
    }

    result = await db.user_skus.insert_one(new_doc)
    new_doc["_id"] = result.inserted_id

    return _doc_to_sku_response(new_doc)


@router.get(
    "/skus/diagnostics",
    summary="Diagnose database users and SKU ownership counts",
    description="Returns current DB mode, all user accounts without secrets, and SKU counts grouped by user_id.",
)
async def diagnose_sku_ownership(
    current_user: dict = Depends(get_current_user),
) -> Dict[str, Any]:
    """Inspect user accounts and SKU ownership distribution to diagnose mismatched user IDs."""
    db = get_db()
    if db is None:
        raise HTTPException(status_code=503, detail="Database service unavailable.")

    user_id = str(current_user["_id"])
    user_email = current_user.get("email")
    resolved_vals = await _resolve_linked_user_id_values(db, user_id, user_email)

    users_raw, skus_raw = await asyncio.wait_for(
        asyncio.gather(
            db.users.find(
                {},
                {"_id": 1, "email": 1, "name": 1, "is_active": 1, "last_login_at": 1, "created_at": 1, "google_id": 1},
            ).to_list(length=200),
            db.user_skus.find(
                {},
                {"user_id": 1, "is_active": 1, "sku_code": 1},
            ).to_list(length=5000),
        ),
        timeout=10.0,
    )

    counts_by_uid: Dict[str, Dict[str, Any]] = {}
    for sdoc in skus_raw:
        uid_key = str(sdoc.get("user_id") or "")
        entry = counts_by_uid.setdefault(
            uid_key,
            {"user_id": uid_key, "total": 0, "active": 0, "inactive": 0, "sample_skus": []},
        )
        entry["total"] += 1
        if sdoc.get("is_active", True) is False:
            entry["inactive"] += 1
        else:
            entry["active"] += 1
        code = (sdoc.get("sku_code") or "").strip()
        if code and len(entry["sample_skus"]) < 10:
            entry["sample_skus"].append(code)

    def _iso(val: Any) -> Optional[str]:
        return val.isoformat() if isinstance(val, datetime) else (str(val) if val else None)

    users_summary: List[Dict[str, Any]] = []
    for udoc in users_raw:
        uid_str = str(udoc.get("_id") or "")
        sku_stats = counts_by_uid.get(uid_str, {"total": 0, "active": 0, "inactive": 0})
        users_summary.append({
            "id": uid_str,
            "email": udoc.get("email"),
            "name": udoc.get("name"),
            "has_google": bool(udoc.get("google_id")),
            "is_active": bool(udoc.get("is_active", True)),
            "last_login_at": _iso(udoc.get("last_login_at")),
            "created_at": _iso(udoc.get("created_at")),
            "sku_total": sku_stats["total"],
            "sku_active": sku_stats["active"],
            "sku_inactive": sku_stats["inactive"],
            "is_current_session": uid_str == user_id,
        })

    return {
        "database_connected": is_db_connected(),
        "database_mode": "mongodb_atlas" if is_db_connected() else "local_fallback",
        "current_session_user": {
            "id": user_id,
            "email": user_email,
            "name": current_user.get("name"),
        },
        "resolved_user_id_values": [str(v) for v in resolved_vals],
        "users_count": len(users_summary),
        "users": users_summary,
        "sku_counts_by_user_id": list(counts_by_uid.values()),
    }


@router.get(
    "/skus/export-csv",
    summary="Export personal SKUs to CSV",
    description="Download a CSV backup of the seller's entire personal SKU database.",
)
async def export_skus_csv(
    current_user: dict = Depends(get_current_user),
):
    """Generate CSV stream of all user SKUs cleanly without route-shadowing by /skus/{sku_id}."""
    db = get_db()
    if db is None:
        raise HTTPException(status_code=503, detail="Database unavailable.")

    user_id = str(current_user["_id"])
    user_email = current_user.get("email")
    user_id_vals = await _resolve_linked_user_id_values(db, user_id, user_email)

    docs = await asyncio.wait_for(
        db.user_skus.find({"user_id": {"$in": user_id_vals}})
        .sort([("priority", -1), ("updated_at", -1)])
        .to_list(length=2000),
        timeout=10.0,
    )

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "sku_code",
        "keywords",
        "aliases",
        "priority",
        "is_active",
        "created_at",
    ])

    seen_codes: Set[str] = set()
    for doc in docs:
        code_raw = (doc.get("sku_code") or "").strip()
        code_norm = re.sub(r"\s+", " ", code_raw).upper()
        if not code_norm or code_norm in EXCLUDED_LEGACY_SKU_CODES_SET or code_norm in seen_codes:
            continue
        seen_codes.add(code_norm)
        writer.writerow([
            code_raw,
            "; ".join(k for k in (doc.get("keywords") or []) if isinstance(k, str)),
            "; ".join(a for a in (doc.get("aliases") or []) if isinstance(a, str)),
            int(doc.get("priority") or 0),
            "true" if doc.get("is_active", True) else "false",
            doc.get("created_at", "").isoformat() if isinstance(doc.get("created_at"), datetime) else "",
        ])

    csv_data = output.getvalue()
    filename = f"labelflow_skus_{user_id[:8]}_{datetime.now().strftime('%Y%m%d')}.csv"

    return Response(
        content=csv_data,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


@router.get(
    "/skus/{sku_id}",
    response_model=UserSKUResponse,
    summary="Get single SKU details",
)
async def get_sku(
    sku_id: str,
    current_user: dict = Depends(get_current_user),
) -> UserSKUResponse:
    """Get single SKU by ID with tenant verification."""
    db = get_db()
    if db is None:
        raise HTTPException(status_code=503, detail="Database unavailable.")

    user_id = str(current_user["_id"])
    user_email = current_user.get("email")
    user_clauses = await _resolve_linked_user_clauses(db, user_id, user_email)

    doc = await db.user_skus.find_one({**_sku_id_filter(sku_id), "$or": user_clauses})
    if not doc:
        raise HTTPException(status_code=404, detail="SKU not found in your database.")

    return _doc_to_sku_response(doc)


@router.put(
    "/skus/{sku_id}",
    response_model=UserSKUResponse,
    summary="Update personal SKU",
)
async def update_sku(
    sku_id: str,
    payload: UserSKUUpdate,
    current_user: dict = Depends(get_current_user),
) -> UserSKUResponse:
    """Update personal SKU fields."""
    db = get_db()
    if db is None:
        raise HTTPException(status_code=503, detail="Database unavailable.")

    user_id = str(current_user["_id"])
    user_email = current_user.get("email")
    user_clauses = await _resolve_linked_user_clauses(db, user_id, user_email)

    existing = await db.user_skus.find_one({**_sku_id_filter(sku_id), "$or": user_clauses})
    if not existing:
        raise HTTPException(status_code=404, detail="SKU not found in your database.")

    existing_code = re.sub(r"\s+", " ", (existing.get("sku_code") or "").strip())
    target_code = (
        re.sub(r"\s+", " ", payload.sku_code.strip())
        if payload.sku_code is not None
        else existing_code
    )
    if not target_code:
        raise HTTPException(status_code=400, detail="SKU name cannot be empty.")

    update_fields: dict = {}

    # Clean up any hidden duplicate records for THIS same SKU across linked accounts
    # so editing an existing SKU (e.g., saving 'GREEN' as 'GREEN') never collides with a ghost duplicate.
    if existing_code:
        self_dups = await db.user_skus.find({
            "$or": user_clauses,
            "_id": {"$ne": existing["_id"]},
            "sku_code": {"$regex": f"^\\s*{re.escape(existing_code)}\\s*$", "$options": "i"},
        }).to_list(length=100)
        if self_dups:
            dup_ids = [d["_id"] for d in self_dups if d.get("_id") is not None]
            if payload.aliases is None:
                update_fields["aliases"] = _merge_str_lists_ci(
                    existing.get("aliases") or [],
                    *[d.get("aliases") or [] for d in self_dups],
                )
            update_fields.update(_collect_inventory_updates_from_duplicates(existing, self_dups))
            if dup_ids:
                await db.user_skus.delete_many({"_id": {"$in": dup_ids}})
                logger.info(
                    "Collapsed %d hidden duplicate record(s) while updating SKU '%s' (_id=%s)",
                    len(dup_ids),
                    existing_code,
                    str(existing["_id"]),
                )

    is_renaming = target_code.upper() != existing_code.upper()
    if payload.sku_code is not None:
        if is_renaming:
            conflict = await db.user_skus.find_one({
                "$or": user_clauses,
                "_id": {"$ne": existing["_id"]},
                "sku_code": {"$regex": f"^\\s*{re.escape(target_code)}\\s*$", "$options": "i"},
            })
            if conflict:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"SKU '{target_code}' already exists (as '{conflict.get('sku_code', target_code)}')! Two SKUs cannot have the same name.",
                )
        update_fields["sku_code"] = target_code

    if payload.product_name is not None:
        update_fields["product_name"] = payload.product_name.strip()
    if payload.keywords is not None:
        update_fields["keywords"] = [k.strip() for k in payload.keywords if k.strip()]
    if payload.aliases is not None:
        update_fields["aliases"] = [a.strip() for a in payload.aliases if a.strip()]
    if payload.priority is not None:
        update_fields["priority"] = payload.priority
    if payload.is_active is not None:
        update_fields["is_active"] = payload.is_active

    # Validate cross-SKU uniqueness: Two distinct SKUs cannot share the same keyword or code
    check_code = update_fields.get("sku_code", existing.get("sku_code", ""))
    check_kws = update_fields.get("keywords", existing.get("keywords", []))
    check_aliases = update_fields.get("aliases", existing.get("aliases", []))

    conflict_err = await check_duplicate_values(
        db=db,
        user_id=user_id,
        sku_code=check_code,
        keywords=check_kws,
        aliases=check_aliases,
        exclude_sku_id=existing["_id"],
        user_email=user_email,
    )
    if conflict_err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=conflict_err,
        )

    now = datetime.now(timezone.utc)
    update_fields["updated_at"] = now

    await db.user_skus.update_one({"_id": existing["_id"]}, {"$set": update_fields})
    updated_doc = await db.user_skus.find_one({"_id": existing["_id"]})

    # Clean up any legacy sku_decisions for this SKU that no longer belong to its active keywords/aliases
    if updated_doc and hasattr(db, "sku_decisions"):
        try:
            from app.services.sku_intelligence.engine import normalize_text
            allowed_norms = {
                normalize_text(v)
                for v in [
                    updated_doc.get("sku_code") or "",
                    updated_doc.get("product_name") or "",
                    *(updated_doc.get("keywords") or []),
                    *(updated_doc.get("aliases") or []),
                ]
                if isinstance(v, str) and normalize_text(v)
            }
            cleanup_codes = [c for c in {existing_code, updated_doc.get("sku_code") or ""} if c]
            if cleanup_codes:
                code_regexes = [
                    {"chosen_sku": {"$regex": f"^\\s*{re.escape(c)}\\s*$", "$options": "i"}}
                    for c in cleanup_codes
                ]
                await db.sku_decisions.delete_many({
                    "$and": [
                        {"$or": user_clauses},
                        {"$or": code_regexes},
                        {"normalized_product_text": {"$nin": list(allowed_norms)}},
                    ]
                })
        except Exception as dec_err:
            logger.warning("Cleanup notice for sku_decisions on update_sku: %s", str(dec_err))

    return _doc_to_sku_response(updated_doc)


@router.delete(
    "/skus/{sku_id}",
    summary="Delete personal SKU",
)
async def delete_sku(
    sku_id: str,
    current_user: dict = Depends(get_current_user),
):
    """Delete SKU belonging to current user."""
    db = get_db()
    if db is None:
        raise HTTPException(status_code=503, detail="Database unavailable.")

    user_id = str(current_user["_id"])
    user_email = current_user.get("email")
    user_clauses = await _resolve_linked_user_clauses(db, user_id, user_email)

    existing = await db.user_skus.find_one({**_sku_id_filter(sku_id), "$or": user_clauses})
    if not existing:
        raise HTTPException(status_code=404, detail="SKU not found or already deleted.")

    sku_code_clean = re.sub(r"\s+", " ", (existing.get("sku_code") or "").strip())
    if sku_code_clean:
        res = await db.user_skus.delete_many({
            "$or": user_clauses,
            "sku_code": {"$regex": f"^\\s*{re.escape(sku_code_clean)}\\s*$", "$options": "i"},
        })
    else:
        res = await db.user_skus.delete_one({"_id": existing["_id"]})

    if res.deleted_count == 0:
        raise HTTPException(status_code=404, detail="SKU not found or already deleted.")

    # Also remove any legacy sku_decisions mapped to this deleted SKU so it never comes back on re-crop
    if sku_code_clean and hasattr(db, "sku_decisions"):
        try:
            await db.sku_decisions.delete_many({
                "$or": user_clauses,
                "chosen_sku": {"$regex": f"^\\s*{re.escape(sku_code_clean)}\\s*$", "$options": "i"},
            })
        except Exception as dec_err:
            logger.warning("Cleanup notice for sku_decisions on delete_sku: %s", str(dec_err))

    return {"message": "SKU deleted successfully.", "sku_id": sku_id}


@router.post(
    "/skus/conflict-check",
    response_model=SKUConflictCheckResponse,
    summary="Check existing SKU conflicts",
)
async def check_conflicts(
    payload: SKUConflictCheckRequest,
    current_user: dict = Depends(get_current_user),
) -> SKUConflictCheckResponse:
    """Check which SKU codes from a candidate list already exist in user's database."""
    db = get_db()
    if db is None:
        return SKUConflictCheckResponse(existing_sku_codes=[])

    user_id = str(current_user["_id"])
    user_email = current_user.get("email")
    user_clauses = await _resolve_linked_user_clauses(db, user_id, user_email)
    codes = [re.sub(r"\s+", " ", c).strip() for c in payload.sku_codes if c.strip()]
    if not codes:
        return SKUConflictCheckResponse(existing_sku_codes=[])

    code_regexes = [
        {"sku_code": {"$regex": f"^\\s*{re.escape(c)}\\s*$", "$options": "i"}}
        for c in codes
    ]
    existing_docs = await db.user_skus.find({
        "$and": [
            {"$or": user_clauses},
            {"$or": code_regexes},
        ]
    }).to_list(length=1000)

    found_codes = [d["sku_code"] for d in existing_docs]
    return SKUConflictCheckResponse(existing_sku_codes=found_codes)


@router.post(
    "/skus/import-csv",
    response_model=SKUImportResult,
    summary="Bulk import SKUs via CSV",
    description="Upload CSV containing 'sku_code', 'product_name', 'keywords', 'aliases', and 'priority' to import/update SKUs.",
)
async def import_skus_csv(
    file: UploadFile = File(..., description="CSV file with SKU definitions"),
    current_user: dict = Depends(get_current_user),
) -> SKUImportResult:
    """Import and upsert SKUs from CSV file."""
    db = get_db()
    if db is None:
        raise HTTPException(status_code=503, detail="Database unavailable.")

    user_id = str(current_user["_id"])
    user_email = current_user.get("email")
    user_clauses = await _resolve_linked_user_clauses(db, user_id, user_email)

    content = await file.read()
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("latin-1")

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise HTTPException(status_code=400, detail="CSV file appears to be empty or has no header row.")

    # Normalize header column names flexibly (supports exported & user-created CSVs)
    def _norm_col(name: str) -> str:
        return re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")

    field_map = {_norm_col(k): k for k in reader.fieldnames if k and k.strip()}
    sku_col = (
        field_map.get("sku_code")
        or field_map.get("sku")
        or field_map.get("parent_sku")
        or field_map.get("parent_sku_key")
        or field_map.get("sku_name")
        or field_map.get("code")
    )
    name_col = field_map.get("product_name") or field_map.get("product") or field_map.get("name") or field_map.get("title")

    if not sku_col:
        raise HTTPException(
            status_code=400,
            detail="CSV must contain a 'sku_code' or 'sku' column header.",
        )

    kw_col = (
        field_map.get("keywords")
        or field_map.get("keyword")
        or field_map.get("matching_values")
        or field_map.get("matching_values_sub_skus")
        or field_map.get("sub_skus")
        or field_map.get("values")
        or field_map.get("tags")
    )
    alias_col = field_map.get("aliases") or field_map.get("alias")
    priority_col = field_map.get("priority")
    active_col = field_map.get("is_active") or field_map.get("active") or field_map.get("status")

    imported_count = 0
    updated_count = 0
    errors: List[str] = []
    now = datetime.now(timezone.utc)

    for row_idx, row in enumerate(reader, start=2):
        sku_code = re.sub(r"\s+", " ", (row.get(sku_col) or "")).strip()
        if not sku_code:
            errors.append(f"Row {row_idx}: Skipped due to empty SKU code.")
            continue

        product_name = (row.get(name_col) or sku_code).strip() if name_col else sku_code
        keywords_raw = (row.get(kw_col) or "").strip() if kw_col else ""
        aliases_raw = (row.get(alias_col) or "").strip() if alias_col else ""

        # Parse delimiters (; or ,)
        keywords = [k.strip() for k in keywords_raw.replace(";", ",").split(",") if k.strip()]
        if not keywords:
            keywords = [sku_code]
        aliases = [a.strip() for a in aliases_raw.replace(";", ",").split(",") if a.strip()]

        priority = 0
        if priority_col and row.get(priority_col):
            try:
                priority = int(str(row[priority_col]).strip())
            except ValueError:
                priority = 0

        is_active = True
        if active_col and row.get(active_col):
            val = str(row[active_col]).strip().lower()
            if val in ("false", "0", "no", "inactive"):
                is_active = False

        # Upsert by sku_code for this user across linked clauses (case-insensitive)
        existing = await db.user_skus.find_one({
            "$or": user_clauses,
            "sku_code": {"$regex": f"^\\s*{re.escape(sku_code)}\\s*$", "$options": "i"},
        })

        if existing:
            # Merge keywords and aliases cleanly (case-insensitive dedup)
            merged_kw = _merge_str_lists_ci(existing.get("keywords", []), keywords)
            merged_al = _merge_str_lists_ci(existing.get("aliases", []), aliases)
            await db.user_skus.update_one(
                {"_id": existing["_id"]},
                {
                    "$set": {
                        "product_name": product_name or existing.get("product_name") or sku_code,
                        "keywords": merged_kw,
                        "aliases": merged_al,
                        "priority": priority if priority != 0 else existing.get("priority", 0),
                        "is_active": is_active,
                        "updated_at": now,
                    }
                },
            )
            updated_count += 1
        else:
            try:
                await db.user_skus.insert_one({
                    "user_id": user_id,
                    "sku_code": sku_code,
                    "product_name": product_name,
                    "keywords": keywords,
                    "aliases": aliases,
                    "priority": priority,
                    "is_active": is_active,
                    "created_at": now,
                    "updated_at": now,
                })
                imported_count += 1
            except Exception as ins_exc:
                errors.append(f"Row {row_idx} ({sku_code}): {str(ins_exc)}")

    return SKUImportResult(
        imported_count=imported_count,
        updated_count=updated_count,
        total_processed=imported_count + updated_count,
        errors=errors[:10],  # Return up to 10 errors
    )
