"""Pydantic schemas for SKU Stock Management, Inventory Alerts, and Ledger."""

from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field


class InventoryItemCreate(BaseModel):
    """Create or initialize stock for a SKU/product."""

    sku_code: str = Field(..., min_length=1, max_length=100, description="Unique SKU code")
    product_name: Optional[str] = Field(default=None, max_length=200, description="Descriptive product title")
    keywords: List[str] = Field(default_factory=list, description="Label matching keywords")
    stock_qty: int = Field(default=0, ge=0, le=10000000, description="Initial stock quantity")
    low_stock_threshold: int = Field(default=10, ge=0, le=100000, description="Low stock warning threshold")
    unit: str = Field(default="pcs", max_length=30, description="Inventory unit label (e.g. pcs, box, bottle)")
    notes: Optional[str] = Field(default=None, max_length=300, description="Optional warehouse note")


class InventoryItemUpdate(BaseModel):
    """Update product stock quantity, restock delta, threshold, or metadata."""

    product_name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    keywords: Optional[List[str]] = None
    stock_qty: Optional[int] = Field(default=None, ge=0, le=10000000, description="Set exact stock count")
    restock_delta: Optional[int] = Field(default=None, ge=-1000000, le=1000000, description="Add or subtract stock delta")
    low_stock_threshold: Optional[int] = Field(default=None, ge=0, le=100000)
    track_stock: Optional[bool] = None
    unit: Optional[str] = Field(default=None, max_length=30)
    notes: Optional[str] = Field(default=None, max_length=300)


class InventoryItemResponse(BaseModel):
    """Serialized SKU inventory item with computed status."""

    id: str
    sku_code: str
    product_name: str
    keywords: List[str] = Field(default_factory=list)
    stock_qty: Optional[int] = None
    low_stock_threshold: int = 10
    track_stock: bool = False
    unit: str = "pcs"
    notes: Optional[str] = None
    total_deducted_units: int = 0
    total_deducted_orders: int = 0
    status: str = "untracked"  # 'healthy' | 'low_stock' | 'out_of_stock' | 'untracked'
    last_stock_update_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class InventorySummaryMetrics(BaseModel):
    """Aggregate KPI stats across user's warehouse stock."""

    total_skus: int = 0
    tracked_skus: int = 0
    total_units_in_stock: int = 0
    low_stock_count: int = 0
    out_of_stock_count: int = 0
    total_deducted_units: int = 0
    total_deducted_orders: int = 0


class InventoryListResponse(BaseModel):
    """Paginated/filtered inventory list plus warehouse KPI summary."""

    items: List[InventoryItemResponse] = Field(default_factory=list)
    total: int = 0
    summary: InventorySummaryMetrics = Field(default_factory=InventorySummaryMetrics)


class StockAlertItem(BaseModel):
    """Single SKU currently below low-stock threshold or out of stock."""

    id: str
    sku_code: str
    product_name: str
    stock_qty: int
    low_stock_threshold: int
    unit: str = "pcs"
    status: str  # 'low_stock' | 'out_of_stock'


class StockAlertsResponse(BaseModel):
    """Global low-stock alert payload for top-banner & notifications."""

    warning_enabled: bool = True
    notify_out_of_stock_only: bool = False
    low_stock_count: int = 0
    out_of_stock_count: int = 0
    total_alerts: int = 0
    alert_items: List[StockAlertItem] = Field(default_factory=list)


class StockTransactionItem(BaseModel):
    """Single stock adjustment or automatic order deduction entry."""

    id: str
    sku_code: str
    transaction_type: str  # 'order_deduction' | 'restock' | 'manual_set' | 'initial_stock'
    delta: int
    balance_after: int
    order_id: Optional[str] = None
    marketplace: Optional[str] = None
    job_id: Optional[str] = None
    note: Optional[str] = None
    created_at: datetime


class StockTransactionsResponse(BaseModel):
    """Paginated stock transaction history."""

    items: List[StockTransactionItem] = Field(default_factory=list)
    total: int = 0
    page: int = 1
    size: int = 30
