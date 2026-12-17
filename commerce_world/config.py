"""World parameters. Every number here is a synthetic, adjustable demo value."""

import tomllib
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Market(_Section):
    regions: list[str] = ["north", "central", "south"]
    initial_stock_per_offered_sku: int = 12
    initial_supplier_stock_per_sku: int = 80
    merchant_initial_cash_cents: int = 5_000_000
    merchant_initial_payment_balance_cents: int = 150_000
    reorder_check_hours: int = 24
    reorder_point: int = 5
    target_stock: int = 20
    # Payment-account balance a merchant keeps back when it withdraws to operating cash.
    payment_operating_reserve_cents: int = 50_000
    withdraw_interval_days: int = 7


class Customers(_Section):
    daily_shopping_probability: float = 0.08
    multi_item_order_probability: float = 0.25
    profiles: list[str] = ["normal", "time_sensitive", "cost_sensitive"]
    profile_weights: list[float] = [0.6, 0.2, 0.2]
    initial_budget_min_cents: int = 30_000
    initial_budget_max_cents: int = 500_000
    life_change_probability: float = 0.08  # per order: plans change before it arrives


class Operations(_Section):
    warehouse_jobs_per_day: int = 60
    carrier_jobs_per_day: int = 90
    supplier_units_per_day: int = 60
    supplier_lead_days_min: int = 2
    supplier_lead_days_max: int = 7
    shipping_days_min: int = 1
    shipping_days_max: int = 5
    payment_settlement_days: int = 3
    refund_processing_days_min: int = 1
    refund_processing_days_max: int = 3
    return_window_days: int = 30
    promotion_interval_days: int = 14
    promotion_duration_days: int = 2
    promotion_demand_multiplier: float = 2.5
    promotion_discount: float = 0.15
    investigation_days_min: int = 2
    investigation_days_max: int = 5


class Anomalies(_Section):
    payment_failure_probability: float = 0.02
    pick_error_probability: float = 0.015
    latent_defect_probability: float = 0.025
    parcel_damage_probability: float = 0.01
    parcel_loss_probability: float = 0.01
    misdelivery_probability: float = 0.01
    refund_failure_probability: float = 0.03
    unwanted_return_probability: float = 0.04
    storage_damage_probability: float = 0.004
    supplier_delay_probability: float = 0.12


class Config(_Section):
    seed: int = 42
    currency: str = "CNY"
    merchant_count: int = 6
    supplier_count: int = 3
    warehouse_count: int = 3
    carrier_count: int = 2
    customer_count: int = 600
    sku_count: int = 36
    market: Market = Field(default_factory=Market)
    customers: Customers = Field(default_factory=Customers)
    operations: Operations = Field(default_factory=Operations)
    synthetic_anomalies: Anomalies = Field(default_factory=Anomalies)


def load_config(path=None, **overrides) -> Config:
    data = tomllib.loads(Path(path).read_text(encoding="utf-8")) if path else {}
    data.update({key: value for key, value in overrides.items() if value is not None})
    return Config.model_validate(data)
