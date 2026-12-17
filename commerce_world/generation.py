"""Create a market that can trade, then let every actor schedule its own routine."""

from . import inventory, procurement  # noqa: F401
from . import aftersales, customers, logistics, orders, payments, support  # noqa: F401  (register handlers)
from .config import Config
from .core import DAY, HOUR, World, on
from .state import (Carrier, Customer, Listing, Merchant, Policy, Sku, Supplier, Warehouse, WorkQueue,
                    WorldState)

# family: (category, variants, base price in yuan, size class, repairable)
FAMILIES = [
    ("耳机", "electronics", ["黑色", "白色", "降噪版", "运动版"], 299, "small", True),
    ("键盘", "electronics", ["红轴", "茶轴", "静音版", "无线版"], 399, "small", True),
    ("鼠标", "electronics", ["黑色", "白色", "无线版", "人体工学版"], 159, "small", True),
    ("T恤", "apparel", ["M白", "L白", "M黑", "L黑"], 79, "small", False),
    ("卫衣", "apparel", ["M灰", "L灰", "M藏青", "L藏青"], 199, "small", False),
    ("外套", "apparel", ["M卡其", "L卡其", "M黑", "L黑"], 369, "medium", False),
    ("台灯", "home", ["暖白", "可调色温", "夹持款", "无线充电款"], 149, "medium", True),
    ("办公椅", "home", ["基础款", "网布款", "头枕款", "可躺款"], 699, "large", False),
    ("置物架", "home", ["三层", "四层", "五层", "转角款"], 129, "large", False),
]
MERCHANTS = [("声动数码", ["electronics"]), ("键客商行", ["electronics"]), ("衣橱日记", ["apparel"]),
             ("素色服饰", ["apparel", "home"]), ("好居家", ["home"]), ("百物集", ["electronics", "home"])]
SURNAMES = "王李张刘陈杨黄赵周吴徐孙马朱胡郭何林高罗"
GIVEN = "伟芳娜敏静丽强磊军洋勇艳杰娟涛明超兰霞平"


def _catalog(world: World, config: Config) -> None:
    number = 0
    per_family = [config.sku_count // len(FAMILIES) + (i < config.sku_count % len(FAMILIES))
                  for i in range(len(FAMILIES))]
    for (family, category, variants, price, size, repairable), count in zip(FAMILIES, per_family):
        for index in range(count):
            number += 1
            variant = variants[index % len(variants)] + ("" if index < len(variants) else f"-{index // len(variants)}")
            sku_id = f"SKU-{number:02d}"
            rng = world.rng("catalog", sku_id)
            base = int(price * rng.uniform(0.9, 1.15)) * 100
            world.s.skus[sku_id] = Sku(id=sku_id, name=f"{family} {variant}", category=category, family=family,
                                       variant=variant, cost=int(base * rng.uniform(0.55, 0.65)), base_price=base,
                                       size_class=size, repairable=repairable)


def create_world(config: Config, seed: int | None = None) -> World:
    seed = config.seed if seed is None else seed
    config = config.model_copy(update={"seed": seed})
    world = World(WorldState(config=config, seed=seed, now=8 * HOUR))
    s, ops, market = world.s, config.operations, config.market
    _catalog(world, config)

    for i in range(1, config.warehouse_count + 1):
        warehouse = Warehouse(id=f"WH-{i}", region=market.regions[(i - 1) % len(market.regions)])
        s.warehouses[warehouse.id] = warehouse
        s.work_queues[f"wh:{warehouse.id}"] = WorkQueue(per_day=ops.warehouse_jobs_per_day)
    for i in range(1, config.carrier_count + 1):
        carrier = Carrier(id=f"CR-{i}", name=["迅达快运", "远通物流", "安捷速递"][(i - 1) % 3])
        s.carriers[carrier.id] = carrier
        for node in (*market.regions, "claims"):
            s.work_queues[f"cr:{carrier.id}:{node}"] = WorkQueue(
                per_day=ops.carrier_jobs_per_day if node != "claims" else 12)
    for i in range(1, config.supplier_count + 1):
        s.suppliers[f"SUP-{i}"] = Supplier(id=f"SUP-{i}", name=["华源供应", "联创制造", "同安贸易"][(i - 1) % 3])
    supplier_ids = list(s.suppliers)
    for index, sku in enumerate(s.skus.values()):
        chosen = {supplier_ids[index % len(supplier_ids)]}
        if world.chance(0.35, "second_supplier", sku.id):
            chosen.add(supplier_ids[(index + 1) % len(supplier_ids)])
        sku.supplier_ids = sorted(chosen)
        for supplier_id in sku.supplier_ids:
            s.suppliers[supplier_id].sku_ids.append(sku.id)

    for i in range(1, config.merchant_count + 1):
        name, categories = MERCHANTS[(i - 1) % len(MERCHANTS)]
        rng = world.rng("merchant", i)
        warehouses = list(s.warehouses)
        merchant = Merchant(
            id=f"M-{i}", name=name, categories=categories, cash=market.merchant_initial_cash_cents,
            available=market.merchant_initial_payment_balance_cents,
            warehouse_ids=sorted(rng.sample(warehouses, min(len(warehouses), rng.choice([1, 2, 2])))),
            carrier_id=f"CR-{(i - 1) % config.carrier_count + 1}",
            policy=Policy(return_days=ops.return_window_days, advance_replacement=rng.random() < 0.34,
                          waive_return_below=rng.choice([0, 5000, 10000])))
        pool = [sku for sku in s.skus.values() if sku.category in categories]
        for sku in sorted(rng.sample(pool, min(len(pool), 14)), key=lambda x: x.id):
            price = int(sku.base_price * rng.uniform(0.94, 1.08)) // 100 * 100
            merchant.listings[sku.id] = Listing(price=price, base_price=price)
        s.merchants[merchant.id] = merchant

    for merchant in s.merchants.values():
        for sku_id in merchant.listings:
            for n in range(market.initial_stock_per_offered_sku):
                warehouse = merchant.warehouse_ids[n % len(merchant.warehouse_ids)]
                inventory.create_unit(world, sku_id, "merchant", merchant.id, warehouse)
    for supplier in s.suppliers.values():
        for sku_id in supplier.sku_ids:
            for _ in range(market.initial_supplier_stock_per_sku):
                inventory.create_unit(world, sku_id, "supplier", supplier.id, supplier.id)

    profiles = config.customers.profiles
    for i in range(1, config.customer_count + 1):
        customer_id = f"C-{i:04d}"
        rng = world.rng("customer", customer_id)
        region = rng.choice(market.regions)
        budget = rng.randint(config.customers.initial_budget_min_cents, config.customers.initial_budget_max_cents)
        s.customers[customer_id] = Customer(
            id=customer_id, name=rng.choice(SURNAMES) + rng.choice(GIVEN), region=region,
            address=f"{region} 区 {rng.randint(1, 300)} 号",
            profile=rng.choices(profiles, config.customers.profile_weights)[0],
            balance=budget, monthly_income=max(20000, budget // 2))
    world.fact("world.created", "system", "generator", {},
               {"seed": seed, "merchants": len(s.merchants), "customers": len(s.customers), "units": len(s.units)})
    schedule_initial_activity(world)
    return world


def schedule_initial_activity(world: World) -> None:
    """Each actor starts at its own time of day; from then on it schedules its own next step."""
    for customer_id in world.s.customers:
        world.schedule("customer.day", delay=world.rng("wake_time", customer_id).randint(10, DAY - 1),
                       customer_id=customer_id)
    for merchant_id in world.s.merchants:
        world.schedule("merchant.daily", delay=world.rng("wake_time", merchant_id).randint(30, 10 * HOUR),
                       merchant_id=merchant_id)
    for supplier_id in world.s.suppliers:
        world.schedule("supplier.daily", delay=world.rng("wake_time", supplier_id).randint(30, 10 * HOUR),
                       supplier_id=supplier_id)
    world.schedule("market.promotion", delay=(world.cfg.operations.promotion_interval_days // 2) * DAY)
    world.schedule("system.daily", at=DAY - 1)


@on("system.daily")
def daily(world: World) -> None:
    world.schedule("system.daily", delay=DAY)
    orders.retry_on_hold(world)
    s = world.s
    since = world.now - DAY
    new_orders = [o for o in s.orders.values() if o.created_at > since]
    s.daily.append({
        "day": world.now // DAY,
        "orders": len(new_orders),
        "order_value": sum(o.total for o in new_orders if o.canceled_at is None),
        "delivered": sum(1 for p in s.parcels.values() if p.direction == "forward" and (p.delivered_at or 0) > since),
        "new_aftersales": sum(1 for a in s.aftersales.values() if a.opened_at > since),
        "open_aftersales": sum(1 for a in s.aftersales.values() if a.status == "open"),
        "refunded": sum(r.amount for r in s.refunds.values() if (r.completed_at or 0) > since),
        "queued_jobs": sum(len(q.jobs) for q in s.work_queues.values()),
        "available_units": sum(len(v) for v in world.available_index.values()),
    })
