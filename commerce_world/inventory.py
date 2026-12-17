"""Physical units: availability, reservation, release and movement."""

from .core import World
from .state import Unit


def distance(world: World, a: str, b: str) -> int:
    regions = world.cfg.market.regions
    return abs(regions.index(a) - regions.index(b))


def create_unit(world: World, sku_id: str, owner_type: str, owner_id: str, location: str) -> Unit:
    """A new physical item. A manufacturing defect is decided now and stays hidden until noticed."""
    unit_id = world.new_id("U")
    defect = world.chance(world.cfg.synthetic_anomalies.latent_defect_probability, "latent_defect", unit_id)
    unit = Unit(id=unit_id, sku_id=sku_id, owner_type=owner_type, owner_id=owner_id,
                location=location, latent_defect=defect)
    world.s.units[unit_id] = unit
    world.index_unit(unit)
    return unit


def available_ids(world: World, merchant_id: str, sku_id: str, warehouse_id: str) -> list[str]:
    return sorted(world.available_index.get((merchant_id, sku_id, warehouse_id), ()))


def available(world: World, merchant_id: str, sku_id: str, warehouse_id: str | None = None) -> int:
    warehouses = [warehouse_id] if warehouse_id else world.s.merchants[merchant_id].warehouse_ids
    return sum(len(world.available_index.get((merchant_id, sku_id, w), ())) for w in warehouses)


def reserved_count(world: World, merchant_id: str, sku_id: str) -> int:
    total = 0
    for ff in world.s.fulfillments.values():
        if ff.merchant_id == merchant_id and ff.status in ("reserved", "queued", "packed", "on_hold"):
            total += sum(len(item.unit_ids) for item in ff.items if item.sku_id == sku_id)
    return total


def inbound_open(world: World, merchant_id: str, sku_id: str) -> int:
    """Ordered from suppliers and not yet received."""
    total = 0
    for supplier in world.s.suppliers.values():
        for po_id in supplier.open_po_ids:
            po = world.s.purchase_orders[po_id]
            if po.merchant_id == merchant_id and po.sku_id == sku_id:
                total += po.quantity - po.received - po.canceled
    return total


def allocate(world: World, merchant_id: str, sku_id: str, quantity: int, region: str) -> list[tuple] | None:
    """Choose units: nearest warehouse that can cover the whole quantity, otherwise split."""
    merchant = world.s.merchants[merchant_id]
    order = sorted(merchant.warehouse_ids,
                   key=lambda w: (distance(world, world.s.warehouses[w].region, region),
                                  -available(world, merchant_id, sku_id, w), w))
    for warehouse_id in order:
        ids = available_ids(world, merchant_id, sku_id, warehouse_id)
        if len(ids) >= quantity:
            return [(warehouse_id, ids[:quantity])]
    plan, remaining = [], quantity
    for warehouse_id in order:
        ids = available_ids(world, merchant_id, sku_id, warehouse_id)[:remaining]
        if ids:
            plan.append((warehouse_id, ids))
            remaining -= len(ids)
        if not remaining:
            return plan
    return None


def reserve(world: World, unit_ids: list[str], holder: str, refs: dict) -> None:
    unit = world.s.units[unit_ids[0]]
    before = available(world, unit.owner_id, unit.sku_id)
    for unit_id in unit_ids:
        world.change_unit(unit_id, reserved_for=holder)
    world.fact("inventory.reserved", "system", "inventory",
               {"merchant_id": unit.owner_id, "sku_id": unit.sku_id, "unit_ids": list(unit_ids), **refs},
               {"available_quantity": {"before": before, "after": before - len(unit_ids)}})


def release(world: World, unit_ids: list[str], refs: dict, reason: str, actor=("warehouse", "system")) -> None:
    held = [u for u in unit_ids if world.s.units[u].reserved_for]
    if not held:
        return
    unit = world.s.units[held[0]]
    before = available(world, unit.owner_id, unit.sku_id)
    for unit_id in held:
        world.change_unit(unit_id, reserved_for=None)
    world.fact("inventory.reservation_released", actor[0], actor[1],
               {"merchant_id": unit.owner_id, "sku_id": unit.sku_id, "unit_ids": held, **refs},
               {"available_quantity": {"before": before, "after": available(world, unit.owner_id, unit.sku_id)},
                "reason": reason})
