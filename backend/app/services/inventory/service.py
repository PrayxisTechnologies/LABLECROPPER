"""Inventory management and idempotent order-based stock deduction service."""

import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple

from app.core.logging import logger
from app.db.mongodb import ObjectId, get_db
from app.services.pdf.waybill_extractor import extract_waybill_id
from app.services.sku_intelligence.engine import SKUIntelligenceEngine


def get_inventory_user_clauses(user_id: str, email: Optional[str] = None) -> List[Dict[str, Any]]:
    """Reuse resilient user filter matching string ID, ObjectId, and linked legacy accounts."""
    from app.api.v1.endpoints.skus import _get_user_clauses

    return _get_user_clauses(str(user_id), email)


def compute_stock_status(
    track_stock: bool,
    stock_qty: Optional[int],
    low_stock_threshold: int = 10,
) -> str:
    """Compute human-readable inventory status for an SKU."""
    if not track_stock or stock_qty is None:
        return "untracked"
    if stock_qty <= 0:
        return "out_of_stock"
    if stock_qty <= max(0, low_stock_threshold):
        return "low_stock"
    return "healthy"


def _extract_unique_order_id(lbl: Dict[str, Any]) -> Optional[str]:
    """Extract normalized unique Order ID or AWB fallback from label metadata."""
    raw_text = lbl.get("raw_text") or ""
    order_id = (lbl.get("order_id") or "").strip()
    courier = lbl.get("courier_partner") or "Unassigned"
    wbl_id = (lbl.get("wbl_id") or extract_waybill_id(raw_text, courier) or "").strip()

    if wbl_id:
        wbl_id = re.sub(r"\s+", "", wbl_id).strip().upper()
    if order_id:
        order_id = re.sub(r"\s+", "", order_id).strip().upper()

    if not order_id or order_id == wbl_id or (order_id.startswith("13409") and len(order_id) <= 15 and "_" not in order_id):
        m_sub = re.search(r"\b(\d{14,22}_\d+)\b", raw_text)
        if m_sub:
            order_id = re.sub(r"\s+", "", m_sub.group(1)).strip().upper()
        else:
            m_fk = re.search(r"\b(OD\s*[\-_]?\s*\d{12,24})\b", raw_text, re.I)
            if m_fk:
                order_id = re.sub(r"[\s\-_]+", "", m_fk.group(1)).strip().upper()
            else:
                m_slp = re.search(r"\b(SLP\d{8,16})\b", raw_text, re.I)
                if m_slp:
                    order_id = m_slp.group(1).strip().upper()
                else:
                    m_col = re.search(
                        r"\bOrder\s*No\.?[\s\r\n]+(?:[^\n\r]*[\r\n]+){0,6}?(\d{15,22}(?:_\d+)?)\b",
                        raw_text,
                        re.I,
                    )
                    if m_col and m_col.group(1).strip().upper() != wbl_id:
                        order_id = m_col.group(1).strip().upper()
                    else:
                        m_order = re.search(
                            r"\b(?:Order\s*No\.?|Sub\s*Order\s*No\.?)\s*[:\-#]?\s*([A-Za-z0-9_\-]+)",
                            raw_text,
                            re.I,
                        )
                        if m_order and m_order.group(1).strip().upper() != wbl_id:
                            order_id = m_order.group(1).strip().upper()

    if not order_id:
        if wbl_id:
            order_id = f"AWB_{wbl_id}"
        else:
            return None

    return order_id


class InventoryService:
    """Service for SKU inventory management, alerts, and idempotent order-based deduction."""

    async def get_low_stock_alerts(
        self,
        user_doc: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Compute low-stock and out-of-stock alerts for the user respecting notification settings."""
        db = get_db()
        settings = user_doc.get("settings") or {}
        warning_enabled = settings.get("low_stock_warning_enabled", True)
        notify_out_only = settings.get("notify_out_of_stock_only", False)
        default_threshold = int(settings.get("default_low_stock_threshold", 10) or 10)

        if db is None:
            return {
                "warning_enabled": warning_enabled,
                "notify_out_of_stock_only": notify_out_only,
                "low_stock_count": 0,
                "out_of_stock_count": 0,
                "total_alerts": 0,
                "alert_items": [],
            }

        user_id = str(user_doc["_id"])
        from app.api.v1.endpoints.skus import EXCLUDED_LEGACY_SKU_CODES, _resolve_linked_user_clauses
        user_clauses = await _resolve_linked_user_clauses(db, user_id, user_doc.get("email"))

        cursor = db.user_skus.find({
            "$or": user_clauses,
            "sku_code": {"$nin": EXCLUDED_LEGACY_SKU_CODES},
            "track_stock": True,
            "is_active": {"$ne": False},
        }).sort("stock_qty", 1)

        alert_items: List[Dict[str, Any]] = []
        low_count = 0
        out_count = 0

        async for doc in cursor:
            qty = doc.get("stock_qty")
            if qty is None:
                continue
            qty_int = int(qty)
            threshold = doc.get("low_stock_threshold")
            thresh_int = int(threshold) if threshold is not None else default_threshold

            status = compute_stock_status(True, qty_int, thresh_int)
            if status == "out_of_stock":
                out_count += 1
                alert_items.append({
                    "id": str(doc["_id"]),
                    "sku_code": doc.get("sku_code", ""),
                    "product_name": doc.get("product_name") or doc.get("sku_code", ""),
                    "stock_qty": qty_int,
                    "low_stock_threshold": thresh_int,
                    "unit": doc.get("unit") or "pcs",
                    "status": "out_of_stock",
                })
            elif status == "low_stock" and not notify_out_only:
                low_count += 1
                alert_items.append({
                    "id": str(doc["_id"]),
                    "sku_code": doc.get("sku_code", ""),
                    "product_name": doc.get("product_name") or doc.get("sku_code", ""),
                    "stock_qty": qty_int,
                    "low_stock_threshold": thresh_int,
                    "unit": doc.get("unit") or "pcs",
                    "status": "low_stock",
                })

        return {
            "warning_enabled": bool(warning_enabled),
            "notify_out_of_stock_only": bool(notify_out_only),
            "low_stock_count": low_count,
            "out_of_stock_count": out_count,
            "total_alerts": len(alert_items),
            "alert_items": alert_items,
        }

    async def deduct_stock_for_batch(
        self,
        user_id: Optional[str],
        job_id: str,
        labels: List[Dict[str, Any]],
        marketplace: str = "Meesho",
        user_email: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Idempotently deduct inventory quantities for processed labels.

        Guarantees:
        1. Strictly ONE deduction per unique (order_id, sku_code) — even if the same
           shipping label PDF is uploaded and cropped multiple times.
        2. Multi-unit quantities on a single label (e.g. Flipkart Net Qty = 10)
           deduct the full quantity (10 units) once for that order.
        3. Only SKUs with `track_stock=True` are deducted.
        """
        summary: Dict[str, Any] = {
            "enabled": True,
            "deducted_orders": 0,
            "deducted_units": 0,
            "skipped_duplicate_orders": 0,
            "deducted_skus": {},
            "low_stock_alerts": [],
        }

        db = get_db()
        if db is None or not user_id or not labels:
            return summary

        # Check user settings (`auto_deduct_stock_on_crop`, `default_low_stock_threshold`)
        default_threshold = 10
        try:
            u_query: Dict[str, Any] = {"_id": ObjectId(user_id)} if ObjectId.is_valid(str(user_id)) else {"_id": user_id}
            user_doc = await db.users.find_one(u_query)
            if user_doc:
                u_settings = user_doc.get("settings") or {}
                if not u_settings.get("auto_deduct_stock_on_crop", True):
                    summary["enabled"] = False
                    return summary
                default_threshold = int(u_settings.get("default_low_stock_threshold", 10) or 10)
                if not user_email:
                    user_email = user_doc.get("email")
        except Exception as e_user:
            logger.warning("Failed checking user settings during stock deduction: %s", str(e_user))

        from app.api.v1.endpoints.skus import EXCLUDED_LEGACY_SKU_CODES, _resolve_linked_user_clauses
        user_clauses = await _resolve_linked_user_clauses(db, str(user_id), user_email)

        # Fetch all user SKUs that have stock tracking enabled
        tracked_skus: List[Dict[str, Any]] = await db.user_skus.find({
            "$or": user_clauses,
            "sku_code": {"$nin": EXCLUDED_LEGACY_SKU_CODES},
            "track_stock": True,
            "is_active": {"$ne": False},
        }).to_list(length=2000)

        if not tracked_skus:
            return summary

        tracked_by_code: Dict[str, Dict[str, Any]] = {}
        for doc in tracked_skus:
            code = (doc.get("sku_code") or "").strip().upper()
            if code:
                tracked_by_code[code] = doc

        # Fallback intelligence matcher using tracked SKUs in case label items haven't mapped description yet
        tracked_engine = SKUIntelligenceEngine(user_skus=tracked_skus)

        # Build candidate deductions deduplicated within this batch by (order_id, sku_code)
        batch_entries: Dict[Tuple[str, str], Dict[str, Any]] = {}
        all_order_ids: Set[str] = set()

        for lbl in labels:
            order_id = _extract_unique_order_id(lbl)
            if not order_id:
                continue

            lbl_mp = (lbl.get("marketplace") or marketplace or "Meesho").strip().capitalize()
            raw_text = lbl.get("raw_text") or ""
            sku_items = lbl.get("sku_items") or []

            if not sku_items:
                # Try matching raw text directly if sku_items was empty
                matched_code, _, _, _, _ = tracked_engine.match_label_text(raw_text, candidate_sku=None)
                if matched_code and matched_code.strip().upper() in tracked_by_code:
                    code_upper = matched_code.strip().upper()
                    key = (order_id, code_upper)
                    if key not in batch_entries:
                        batch_entries[key] = {
                            "order_id": order_id,
                            "sku_code": code_upper,
                            "qty": 1,
                            "marketplace": lbl_mp,
                        }
                        all_order_ids.add(order_id)
                continue

            for s_item in sku_items:
                item_qty_raw = getattr(s_item, "quantity", None) if not isinstance(s_item, dict) else s_item.get("quantity")
                try:
                    qty = max(1, int(item_qty_raw or 1))
                except (TypeError, ValueError):
                    qty = 1

                item_sku = (
                    getattr(s_item, "sku", None)
                    if not isinstance(s_item, dict)
                    else s_item.get("sku")
                ) or ""
                item_desc = (
                    getattr(s_item, "description", None)
                    if not isinstance(s_item, dict)
                    else s_item.get("description")
                ) or ""

                resolved_code: Optional[str] = None
                if item_desc and item_desc.strip().upper() in tracked_by_code:
                    resolved_code = item_desc.strip().upper()
                elif item_sku and item_sku.strip().upper() in tracked_by_code:
                    resolved_code = item_sku.strip().upper()
                else:
                    cand = item_sku.strip() if item_sku and item_sku.strip().upper() != "UNMATCHED" else None
                    m_code, _, _, _, _ = tracked_engine.match_label_text(raw_text, candidate_sku=cand)
                    if m_code and m_code.strip().upper() in tracked_by_code:
                        resolved_code = m_code.strip().upper()

                if not resolved_code:
                    continue

                key = (order_id, resolved_code)
                if key not in batch_entries:
                    batch_entries[key] = {
                        "order_id": order_id,
                        "sku_code": resolved_code,
                        "qty": qty,
                        "marketplace": lbl_mp,
                    }
                    all_order_ids.add(order_id)
                else:
                    # Same order + same SKU repeated in same PDF -> never double-count; keep max qty
                    batch_entries[key]["qty"] = max(batch_entries[key]["qty"], qty)

        if not batch_entries:
            return summary

        # Check existing deductions in DB in one fast batch query (Strict 1-Order = 1-Deduction guarantee)
        already_deducted_keys: Set[Tuple[str, str]] = set()
        try:
            existing_cursor = db.stock_deductions.find({
                "$or": user_clauses,
                "order_id": {"$in": list(all_order_ids)},
            })
            async for d_doc in existing_cursor:
                d_oid = (d_doc.get("order_id") or "").strip().upper()
                d_sku = (d_doc.get("sku_code") or "").strip().upper()
                if d_oid and d_sku:
                    already_deducted_keys.add((d_oid, d_sku))
        except Exception as e_lookup:
            logger.warning("Failed looking up stock_deductions: %s", str(e_lookup))

        now = datetime.now(timezone.utc)
        deduction_docs: List[Dict[str, Any]] = []
        transaction_docs: List[Dict[str, Any]] = []
        per_sku_deltas: Dict[str, Dict[str, int]] = {}  # code -> {"units": X, "orders": Y}

        for (order_id, sku_code), entry in batch_entries.items():
            if (order_id, sku_code) in already_deducted_keys:
                summary["skipped_duplicate_orders"] += 1
                continue

            sku_doc = tracked_by_code.get(sku_code)
            if not sku_doc:
                continue

            qty = entry["qty"]
            mp = entry["marketplace"]
            sku_id_str = str(sku_doc["_id"])

            current_qty = int(sku_doc.get("stock_qty") or 0)
            new_balance = max(0, current_qty - qty)
            sku_doc["stock_qty"] = new_balance  # Update local snapshot for sequential items in same batch

            deduction_docs.append({
                "user_id": str(user_id),
                "order_id": order_id,
                "sku_id": sku_id_str,
                "sku_code": sku_code,
                "quantity_deducted": qty,
                "marketplace": mp,
                "job_id": job_id,
                "created_at": now,
            })

            unit_label = sku_doc.get("unit") or "pcs"
            transaction_docs.append({
                "user_id": str(user_id),
                "sku_id": sku_id_str,
                "sku_code": sku_code,
                "transaction_type": "order_deduction",
                "delta": -qty,
                "balance_after": new_balance,
                "order_id": order_id,
                "marketplace": mp,
                "job_id": job_id,
                "note": f"Order {order_id} ({mp}) • -{qty} {unit_label}",
                "created_at": now,
            })

            if sku_code not in per_sku_deltas:
                per_sku_deltas[sku_code] = {"units": 0, "orders": 0}
            per_sku_deltas[sku_code]["units"] += qty
            per_sku_deltas[sku_code]["orders"] += 1

            summary["deducted_orders"] += 1
            summary["deducted_units"] += qty
            summary["deducted_skus"][sku_code] = summary["deducted_skus"].get(sku_code, 0) + qty

        if not deduction_docs:
            return summary

        # Persist deductions, audit transactions, and updated SKU balances
        try:
            await db.stock_deductions.insert_many(deduction_docs, ordered=False)
        except Exception as e_ins:
            logger.warning("Error inserting stock_deductions: %s", str(e_ins))

        try:
            await db.stock_transactions.insert_many(transaction_docs, ordered=False)
        except Exception as e_tx:
            logger.warning("Error inserting stock_transactions: %s", str(e_tx))

        low_alerts: List[Dict[str, Any]] = []
        for sku_code, agg in per_sku_deltas.items():
            sku_doc = tracked_by_code[sku_code]
            final_balance = int(sku_doc.get("stock_qty") or 0)
            threshold = sku_doc.get("low_stock_threshold")
            thresh_int = int(threshold) if threshold is not None else default_threshold

            try:
                await db.user_skus.update_one(
                    {"_id": sku_doc["_id"]},
                    {
                        "$set": {
                            "stock_qty": final_balance,
                            "last_stock_update_at": now,
                            "updated_at": now,
                        },
                        "$inc": {
                            "total_deducted_units": agg["units"],
                            "total_deducted_orders": agg["orders"],
                        },
                    },
                )
            except Exception as e_upd:
                logger.warning("Failed updating user_sku stock balance for %s: %s", sku_code, str(e_upd))

            status = compute_stock_status(True, final_balance, thresh_int)
            if status in ("low_stock", "out_of_stock"):
                low_alerts.append({
                    "sku_code": sku_code,
                    "product_name": sku_doc.get("product_name") or sku_code,
                    "stock_qty": final_balance,
                    "low_stock_threshold": thresh_int,
                    "status": status,
                })

        summary["low_stock_alerts"] = low_alerts
        logger.info(
            "Stock deducted for job %s: %d orders (%d units), %d duplicate orders skipped",
            job_id,
            summary["deducted_orders"],
            summary["deducted_units"],
            summary["skipped_duplicate_orders"],
        )
        return summary


inventory_service = InventoryService()
