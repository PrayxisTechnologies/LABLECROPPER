"""Endpoints for SKU Stock Management, Low-Stock Alerts, and Stock Movement Ledger."""

from datetime import datetime, timezone
import asyncio
import re
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import get_current_user
from app.core.logging import logger
from app.db.mongodb import ObjectId, get_db
from app.schemas.inventory import (
    InventoryItemCreate,
    InventoryItemResponse,
    InventoryItemUpdate,
    InventoryListResponse,
    InventorySummaryMetrics,
    StockAlertItem,
    StockAlertsResponse,
    StockTransactionItem,
    StockTransactionsResponse,
)
from app.services.inventory.service import (
    compute_stock_status,
    get_inventory_user_clauses,
    inventory_service,
)

router = APIRouter()


def _doc_to_inventory_item(doc: Dict[str, Any], default_threshold: int = 10) -> InventoryItemResponse:
    """Transform MongoDB SKU document into InventoryItemResponse."""
    track_stock = bool(doc.get("track_stock", False))
    stock_qty = doc.get("stock_qty")
    if stock_qty is not None:
        stock_qty = int(stock_qty)
    threshold = doc.get("low_stock_threshold")
    thresh_int = int(threshold) if threshold is not None else default_threshold

    return InventoryItemResponse(
        id=str(doc["_id"]),
        sku_code=doc.get("sku_code", ""),
        product_name=doc.get("product_name") or doc.get("sku_code", ""),
        keywords=doc.get("keywords", []),
        stock_qty=stock_qty,
        low_stock_threshold=thresh_int,
        track_stock=track_stock,
        unit=doc.get("unit") or "pcs",
        notes=doc.get("notes"),
        total_deducted_units=int(doc.get("total_deducted_units") or 0),
        total_deducted_orders=int(doc.get("total_deducted_orders") or 0),
        status=compute_stock_status(track_stock, stock_qty, thresh_int),
        last_stock_update_at=doc.get("last_stock_update_at"),
        updated_at=doc.get("updated_at"),
    )


@router.get(
    "/inventory",
    response_model=InventoryListResponse,
    summary="List SKU stock inventory and summary KPIs",
)
async def list_inventory(
    search: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, description="all | tracked | low_stock | out_of_stock | untracked"),
    current_user: dict = Depends(get_current_user),
) -> InventoryListResponse:
    """Return user's SKUs with stock quantities, alert status, and warehouse summary stats."""
    db = get_db()
    if db is None:
        return InventoryListResponse()

    user_id = str(current_user["_id"])
    from app.api.v1.endpoints.skus import (
        EXCLUDED_LEGACY_SKU_CODES,
        EXCLUDED_LEGACY_SKU_CODES_SET,
        _resolve_linked_user_id_values,
    )
    user_id_vals = await _resolve_linked_user_id_values(db, user_id, current_user.get("email"))
    u_settings = current_user.get("settings") or {}
    default_threshold = int(u_settings.get("default_low_stock_threshold", 10) or 10)

    cursor = db.user_skus.find({
        "user_id": {"$in": user_id_vals},
        "sku_code": {"$nin": EXCLUDED_LEGACY_SKU_CODES},
        "is_active": {"$ne": False},
    }).sort("sku_code", 1)

    all_items: List[InventoryItemResponse] = []
    summary = InventorySummaryMetrics()
    seen_codes: set[str] = set()

    try:
        docs = await asyncio.wait_for(cursor.to_list(length=2000), timeout=10.0)
    except asyncio.TimeoutError:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Inventory database query timed out. Please retry.",
        )

    # Prefer tracked / most recently updated document when duplicate SKU entries exist
    def _updated_ts(d: Dict[str, Any]) -> float:
        val = d.get("updated_at")
        if isinstance(val, datetime):
            if val.tzinfo is None:
                return val.replace(tzinfo=timezone.utc).timestamp()
            return val.timestamp()
        if isinstance(val, str):
            try:
                dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
                return dt.replace(tzinfo=timezone.utc).timestamp() if dt.tzinfo is None else dt.timestamp()
            except Exception:
                return 0.0
        return 0.0

    docs.sort(
        key=lambda d: (
            1 if d.get("track_stock") else 0,
            _updated_ts(d),
        ),
        reverse=True,
    )

    for doc in docs:
        code_upper = re.sub(r"\s+", " ", (doc.get("sku_code") or "").strip()).upper()
        if not code_upper or code_upper in EXCLUDED_LEGACY_SKU_CODES_SET or code_upper in seen_codes:
            continue
        seen_codes.add(code_upper)

        item = _doc_to_inventory_item(doc, default_threshold=default_threshold)
        all_items.append(item)

        summary.total_skus += 1
        summary.total_deducted_units += item.total_deducted_units
        summary.total_deducted_orders += item.total_deducted_orders
        if item.track_stock and item.stock_qty is not None:
            summary.tracked_skus += 1
            summary.total_units_in_stock += item.stock_qty
            if item.status == "out_of_stock":
                summary.out_of_stock_count += 1
            elif item.status == "low_stock":
                summary.low_stock_count += 1

    # Apply search and status filters cleanly
    filtered = all_items
    if search and search.strip():
        q = search.strip().lower()
        filtered = [
            it
            for it in filtered
            if q in it.sku_code.lower()
            or q in it.product_name.lower()
            or any(q in kw.lower() for kw in it.keywords)
        ]

    if status_filter and status_filter != "all":
        if status_filter == "tracked":
            filtered = [it for it in filtered if it.track_stock]
        elif status_filter == "alerts":
            filtered = [it for it in filtered if it.status in ("low_stock", "out_of_stock")]
        else:
            filtered = [it for it in filtered if it.status == status_filter]

    # Sort tracked low/out-of-stock first for actionable warehouse view
    rank_map = {"out_of_stock": 0, "low_stock": 1, "healthy": 2, "untracked": 3}
    filtered.sort(key=lambda x: (rank_map.get(x.status, 4), x.sku_code.lower()))

    return InventoryListResponse(
        items=filtered,
        total=len(filtered),
        summary=summary,
    )


@router.post(
    "/inventory",
    response_model=InventoryItemResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add new product or initialize SKU stock",
)
async def create_or_init_inventory_item(
    payload: InventoryItemCreate,
    current_user: dict = Depends(get_current_user),
) -> InventoryItemResponse:
    """Create a new SKU product with initial stock or enable stock tracking on an existing SKU."""
    db = get_db()
    if db is None:
        raise HTTPException(status_code=503, detail="Database unavailable.")

    user_id = str(current_user["_id"])
    from app.api.v1.endpoints.skus import _resolve_linked_user_clauses
    user_clauses = await _resolve_linked_user_clauses(db, user_id, current_user.get("email"))
    clean_code = payload.sku_code.strip().upper()
    if not clean_code:
        raise HTTPException(status_code=400, detail="SKU code is required.")

    now = datetime.now(timezone.utc)
    clean_name = (payload.product_name or clean_code).strip()
    keywords = list(dict.fromkeys([k.strip() for k in (payload.keywords or []) if k.strip()] or [clean_code]))
    if clean_code.lower() not in [k.lower() for k in keywords]:
        keywords.insert(0, clean_code)

    existing = await db.user_skus.find_one({
        "$or": user_clauses,
        "sku_code": {"$regex": f"^{re.escape(clean_code)}$", "$options": "i"},
    })

    if existing:
        old_qty = int(existing.get("stock_qty") or 0)
        new_qty = max(0, payload.stock_qty)
        delta = new_qty - old_qty
        update_existing_fields: Dict[str, Any] = {
            "stock_qty": new_qty,
            "low_stock_threshold": payload.low_stock_threshold,
            "track_stock": True,
            "unit": payload.unit.strip() or "pcs",
            "notes": payload.notes,
            "is_active": True,
            "last_stock_update_at": now,
            "updated_at": now,
        }
        if payload.product_name and payload.product_name.strip():
            update_existing_fields["product_name"] = payload.product_name.strip()
        if payload.keywords:
            update_existing_fields["keywords"] = list(
                dict.fromkeys((existing.get("keywords") or []) + [k.strip() for k in payload.keywords if k.strip()])
            )
        await db.user_skus.update_one(
            {"_id": existing["_id"]},
            {"$set": update_existing_fields},
        )
        await db.stock_transactions.insert_one({
            "user_id": user_id,
            "sku_id": str(existing["_id"]),
            "sku_code": clean_code,
            "transaction_type": "initial_stock" if not existing.get("track_stock") else "manual_set",
            "delta": delta,
            "balance_after": new_qty,
            "note": payload.notes or f"Stock set to {new_qty} {payload.unit}",
            "created_at": now,
        })
        updated_doc = await db.user_skus.find_one({"_id": existing["_id"]})
        return _doc_to_inventory_item(updated_doc)

    new_doc = {
        "user_id": user_id,
        "sku_code": clean_code,
        "product_name": clean_name,
        "keywords": keywords,
        "aliases": [],
        "priority": 0,
        "is_active": True,
        "stock_qty": max(0, payload.stock_qty),
        "low_stock_threshold": payload.low_stock_threshold,
        "track_stock": True,
        "unit": payload.unit.strip() or "pcs",
        "notes": payload.notes,
        "total_deducted_units": 0,
        "total_deducted_orders": 0,
        "last_stock_update_at": now,
        "created_at": now,
        "updated_at": now,
    }
    res = await db.user_skus.insert_one(new_doc)
    new_doc["_id"] = getattr(res, "inserted_id", res)

    await db.stock_transactions.insert_one({
        "user_id": user_id,
        "sku_id": str(new_doc["_id"]),
        "sku_code": clean_code,
        "transaction_type": "initial_stock",
        "delta": new_doc["stock_qty"],
        "balance_after": new_doc["stock_qty"],
        "note": payload.notes or f"Added product with {new_doc['stock_qty']} {new_doc['unit']}",
        "created_at": now,
    })

    logger.info("User %s created inventory item %s (qty=%d)", user_id, clean_code, new_doc["stock_qty"])
    return _doc_to_inventory_item(new_doc)


@router.put(
    "/inventory/{sku_id}",
    response_model=InventoryItemResponse,
    summary="Update product stock quantity, restock, or threshold",
)
async def update_inventory_item(
    sku_id: str,
    payload: InventoryItemUpdate,
    current_user: dict = Depends(get_current_user),
) -> InventoryItemResponse:
    """Update exact stock, apply restock delta (+/-), or configure alert threshold for a SKU."""
    db = get_db()
    if db is None:
        raise HTTPException(status_code=503, detail="Database unavailable.")

    user_id = str(current_user["_id"])
    from app.api.v1.endpoints.skus import _resolve_linked_user_clauses, _sku_id_filter
    user_clauses = await _resolve_linked_user_clauses(db, user_id, current_user.get("email"))

    existing = await db.user_skus.find_one({
        **_sku_id_filter(sku_id),
        "$or": user_clauses,
    })
    if not existing:
        raise HTTPException(status_code=404, detail="SKU not found.")

    now = datetime.now(timezone.utc)
    update_fields: Dict[str, Any] = {"updated_at": now}

    old_qty = int(existing.get("stock_qty") or 0)
    new_qty = old_qty
    tx_type: Optional[str] = None
    tx_delta = 0

    if payload.restock_delta is not None and payload.restock_delta != 0:
        new_qty = max(0, old_qty + payload.restock_delta)
        tx_delta = new_qty - old_qty
        tx_type = "restock" if payload.restock_delta > 0 else "manual_set"
        update_fields["stock_qty"] = new_qty
        update_fields["track_stock"] = True
        update_fields["last_stock_update_at"] = now
    elif payload.stock_qty is not None:
        new_qty = max(0, payload.stock_qty)
        tx_delta = new_qty - old_qty
        tx_type = "initial_stock" if not existing.get("track_stock") else "manual_set"
        update_fields["stock_qty"] = new_qty
        update_fields["track_stock"] = True
        update_fields["last_stock_update_at"] = now

    if payload.track_stock is not None:
        update_fields["track_stock"] = payload.track_stock
        if payload.track_stock and existing.get("stock_qty") is None and "stock_qty" not in update_fields:
            update_fields["stock_qty"] = 0
            update_fields["last_stock_update_at"] = now

    if payload.low_stock_threshold is not None:
        update_fields["low_stock_threshold"] = payload.low_stock_threshold
    if payload.product_name is not None:
        update_fields["product_name"] = payload.product_name.strip()
    if payload.keywords is not None:
        update_fields["keywords"] = [k.strip() for k in payload.keywords if k.strip()]
    if payload.unit is not None:
        update_fields["unit"] = payload.unit.strip() or "pcs"
    if payload.notes is not None:
        update_fields["notes"] = payload.notes

    await db.user_skus.update_one({"_id": existing["_id"]}, {"$set": update_fields})

    if tx_type:
        unit_label = update_fields.get("unit") or existing.get("unit") or "pcs"
        await db.stock_transactions.insert_one({
            "user_id": user_id,
            "sku_id": str(existing["_id"]),
            "sku_code": existing.get("sku_code", ""),
            "transaction_type": tx_type,
            "delta": tx_delta,
            "balance_after": new_qty,
            "note": payload.notes or (
                f"Restocked +{tx_delta} {unit_label}" if tx_delta > 0 else f"Stock updated to {new_qty} {unit_label}"
            ),
            "created_at": now,
        })

    updated_doc = await db.user_skus.find_one({"_id": existing["_id"]})
    u_settings = current_user.get("settings") or {}
    default_threshold = int(u_settings.get("default_low_stock_threshold", 10) or 10)
    return _doc_to_inventory_item(updated_doc, default_threshold=default_threshold)


@router.get(
    "/inventory/alerts",
    response_model=StockAlertsResponse,
    summary="Get global low-stock and out-of-stock warning alerts",
)
async def get_inventory_alerts(
    current_user: dict = Depends(get_current_user),
) -> StockAlertsResponse:
    """Retrieve active low-stock / out-of-stock warnings respecting user settings."""
    data = await inventory_service.get_low_stock_alerts(current_user)
    return StockAlertsResponse(
        warning_enabled=data["warning_enabled"],
        notify_out_of_stock_only=data["notify_out_of_stock_only"],
        low_stock_count=data["low_stock_count"],
        out_of_stock_count=data["out_of_stock_count"],
        total_alerts=data["total_alerts"],
        alert_items=[StockAlertItem(**a) for a in data["alert_items"]],
    )


@router.get(
    "/inventory/transactions",
    response_model=StockTransactionsResponse,
    summary="Get paginated stock movement and order deduction ledger",
)
async def get_stock_transactions(
    page: int = Query(default=1, ge=1),
    size: int = Query(default=30, ge=1, le=100),
    sku_code: Optional[str] = Query(default=None),
    current_user: dict = Depends(get_current_user),
) -> StockTransactionsResponse:
    """List recent automatic order deductions and manual restocks."""
    db = get_db()
    if db is None:
        return StockTransactionsResponse(page=page, size=size)

    user_id = str(current_user["_id"])
    from app.api.v1.endpoints.skus import _resolve_linked_user_clauses
    user_clauses = await _resolve_linked_user_clauses(db, user_id, current_user.get("email"))
    query: Dict[str, Any] = {"$or": user_clauses}
    if sku_code and sku_code.strip():
        query["sku_code"] = {"$regex": f"^{re.escape(sku_code.strip())}$", "$options": "i"}

    total = await db.stock_transactions.count_documents(query)
    skip = (page - 1) * size
    cursor = db.stock_transactions.find(query).sort("created_at", -1).skip(skip).limit(size)

    items: List[StockTransactionItem] = []
    async for doc in cursor:
        items.append(
            StockTransactionItem(
                id=str(doc["_id"]),
                sku_code=doc.get("sku_code", ""),
                transaction_type=doc.get("transaction_type", "manual_set"),
                delta=int(doc.get("delta") or 0),
                balance_after=int(doc.get("balance_after") or 0),
                order_id=doc.get("order_id"),
                marketplace=doc.get("marketplace"),
                job_id=doc.get("job_id"),
                note=doc.get("note"),
                created_at=doc.get("created_at", datetime.now(timezone.utc)),
            )
        )

    return StockTransactionsResponse(
        items=items,
        total=total,
        page=page,
        size=size,
    )
